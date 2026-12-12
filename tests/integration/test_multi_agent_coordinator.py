"""Integration tests for multi-agent session locks, concurrent QA, human pause, and workflows."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ai_audiostudio.audiostudio.capabilities import CapabilityMatrix
from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.process_supervisor import AudioStudioSupervisor
from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.coordinator.jobs import JobManager
from ai_audiostudio.coordinator.locks import SessionLockManager
from ai_audiostudio.coordinator.scheduler import TaskCoordinator
from ai_audiostudio.coordinator.workflow import WorkflowEngine
from ai_audiostudio.security.audit import AuditLogger
from ai_audiostudio.security.permissions import PermissionEngine
from ai_audiostudio.settings import AppSettings
from ai_audiostudio.storage.database import Database
from ai_audiostudio.storage.models import SessionLockRecord


def _build_coordinator(tmp_path: Path) -> tuple[TaskCoordinator, WorkflowEngine, Database]:
    repo_root = Path(__file__).resolve().parents[2]
    settings = AppSettings(install_root=tmp_path / "MCP Space")
    settings.ensure_runtime_dirs()
    db = Database(settings.database_path)
    caps = CapabilityMatrix(repo_root / "config" / "audio_studio_capabilities.json")
    perms = PermissionEngine(repo_root / "config" / "client_profiles.example.yaml", db)
    locks = SessionLockManager(db, default_ttl_seconds=60)
    jobs = JobManager(db)
    audit = AuditLogger(db)
    supervisor = AudioStudioSupervisor(settings)
    browser = BrowserManager(settings, supervisor)
    coord = TaskCoordinator(
        capabilities=caps,
        permissions=perms,
        locks=locks,
        jobs=jobs,
        audit=audit,
        browser=browser,
    )
    wf = WorkflowEngine(db, jobs, perms)
    return coord, wf, db


@pytest.mark.integration
async def test_exclusive_write_lock_serializes_concurrent_agents_while_qa_runs_parallel(tmp_path: Path) -> None:
    coord, _, db = _build_coordinator(tmp_path)
    try:
        timeline: list[str] = []
        active_writers = 0
        max_concurrent_writers = 0

        async def slow_write(label: str) -> dict[str, Any]:
            nonlocal active_writers, max_concurrent_writers
            active_writers += 1
            max_concurrent_writers = max(max_concurrent_writers, active_writers)
            timeline.append(f"start:{label}")
            await asyncio.sleep(0.12)
            timeline.append(f"end:{label}")
            active_writers -= 1
            return {"label": label}

        async def fast_read() -> dict[str, Any]:
            await asyncio.sleep(0.02)
            timeline.append("read:qa")
            return {"outcome": "pass"}

        t1 = asyncio.create_task(
            coord.execute(
                operation="waveform_adjust_gain",
                client_profile="claude_desktop",
                required_scope="edit_copy",
                mutating_browser=True,
                handler=lambda: slow_write("agent_a"),
            )
        )
        t2 = asyncio.create_task(
            coord.execute(
                operation="waveform_fade_in",
                client_profile="cursor_vscode",
                required_scope="edit_copy",
                mutating_browser=True,
                handler=lambda: slow_write("agent_b"),
            )
        )
        t_read = asyncio.create_task(
            coord.execute(
                operation="qa_verify_file",
                client_profile="python_agent",
                required_scope="read",
                mutating_browser=False,
                handler=fast_read,
            )
        )

        r1, r2, r_read = await asyncio.gather(t1, t2, t_read)
        assert r1.status == "succeeded"
        assert r2.status == "succeeded"
        assert r_read.status == "succeeded"
        # Strictly one writer at a time!
        assert max_concurrent_writers == 1
        assert "read:qa" in timeline
    finally:
        db.close()


@pytest.mark.integration
async def test_human_pause_and_stale_lock_recovery(tmp_path: Path) -> None:
    coord, _, db = _build_coordinator(tmp_path)
    try:
        coord.locks.pause_for_user("default")
        resp = await coord.execute(
            operation="waveform_reverse",
            client_profile="claude_desktop",
            required_scope="edit_copy",
            mutating_browser=True,
            handler=lambda: {"ok": True},
        )
        assert resp.status == "waiting_for_user"
        assert resp.error is not None
        assert resp.error.code == ErrorCode.USER_INTERVENTION_DETECTED

        coord.locks.resume_after_user("default")
        resp2 = await coord.execute(
            operation="waveform_reverse",
            client_profile="claude_desktop",
            required_scope="edit_copy",
            mutating_browser=True,
            handler=lambda: {"ok": True},
        )
        assert resp2.status == "succeeded"

        # Insert an expired lock and verify stale recovery works
        past = (datetime.now(UTC) - timedelta(seconds=30)).isoformat()
        db.insert_lock(
            SessionLockRecord(
                session_id="default",
                owner_profile="crashed_agent",
                job_id="dead-job",
                acquired_at=past,
                heartbeat_at=past,
                expires_at=past,
            )
        )
        rec = coord.locks.recover_stale_lock("default", browser_healthy=True)
        assert rec["recovered"] is True
        assert rec["released_job_id"] == "dead-job"

        # Actively held healthy lock must NOT be forcibly broken
        coord.locks.acquire("default", owner_profile="live_agent", job_id="live-job")
        with pytest.raises(ToolError) as exc:
            coord.locks.recover_stale_lock("default", browser_healthy=True)
        assert exc.value.code == ErrorCode.SESSION_LOCKED
        coord.locks.release("default", "live-job")
    finally:
        db.close()


@pytest.mark.integration
async def test_workflow_handoffs_and_stage_approval(tmp_path: Path) -> None:
    coord, wf, db = _build_coordinator(tmp_path)
    try:
        executed: list[tuple[str, dict[str, Any]]] = []

        async def step_runner(tool: str, args: dict[str, Any]):
            executed.append((tool, args))
            return await coord.execute(
                operation=tool,
                client_profile="python_agent",
                required_scope="read" if tool.startswith("qa_") else "edit_copy",
                mutating_browser=not tool.startswith("qa_"),
                arguments=args,
                handler=lambda: {"tool": tool, "_output_hashes": {"stage": f"hash_{tool}"}},
            )

        res = await wf.run_workflow(
            client_profile="python_agent",
            session_id="default",
            step_runner=step_runner,
            steps=[
                {"stage": "editor", "tool": "waveform_adjust_gain", "arguments": {"gain_db": 3.0}},
                {"stage": "qa", "tool": "qa_verify_file", "arguments": {"path": "out.wav"}},
            ],
            require_stage_approval=True,
        )
        assert res["status"] == "waiting_for_user"
        assert len(res["handoffs"]) == 1
        assert res["handoffs"][0]["requested_next_step"] == "qa_verify_file"
        token = res["approval_token"]

        final = await wf.approve_workflow(
            workflow_id=res["workflow_id"],
            approval_token=token,
            client_profile="python_agent",
            step_runner=step_runner,
        )
        assert final["status"] == "succeeded"
        assert final["completed_stages"] == 2
        assert [t for t, _ in executed] == ["waveform_adjust_gain", "qa_verify_file"]
    finally:
        db.close()
