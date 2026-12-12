"""Exclusive per-session write lock manager with heartbeat, human-pause handoff, and stale-lock recovery."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.storage.database import Database, utc_now_iso
from ai_audiostudio.storage.models import SessionLockRecord


class SessionLockManager:
    """Enforces one write operation at a time per Audio Studio session across multiple agents."""

    def __init__(self, db: Database, *, default_ttl_seconds: int = 120) -> None:
        self.db = db
        self.default_ttl_seconds = default_ttl_seconds
        self._active_jobs: dict[str, str] = {}  # session_id -> actively executing job_id
        self._paused_sessions: set[str] = set()
        self._async_locks: dict[str, asyncio.Lock] = {}

    def _get_async_lock(self, session_id: str) -> asyncio.Lock:
        if session_id not in self._async_locks:
            self._async_locks[session_id] = asyncio.Lock()
        return self._async_locks[session_id]

    def is_paused_for_user(self, session_id: str = "default") -> bool:
        if session_id in self._paused_sessions:
            return True
        rec = self.db.get_lock(session_id)
        return bool(rec and rec.paused_for_user)

    def pause_for_user(self, session_id: str = "default") -> dict[str, Any]:
        self._paused_sessions.add(session_id)
        self.db.set_lock_paused(session_id, True)
        return {"session_id": session_id, "paused_for_user": True, "state": "waiting_for_user"}

    def resume_after_user(self, session_id: str = "default") -> dict[str, Any]:
        self._paused_sessions.discard(session_id)
        self.db.set_lock_paused(session_id, False)
        return {"session_id": session_id, "paused_for_user": False, "state": "active"}

    def acquire(
        self,
        session_id: str,
        *,
        owner_profile: str,
        job_id: str,
        ttl_seconds: int | None = None,
    ) -> SessionLockRecord:
        if self.is_paused_for_user(session_id):
            raise ToolError(
                ErrorCode.USER_INTERVENTION_DETECTED,
                f"Session '{session_id}' is currently paused for manual user control. Call audiostudio_resume_after_user when ready.",
            )

        now = datetime.now(UTC)
        ttl = ttl_seconds or self.default_ttl_seconds
        rec = SessionLockRecord(
            session_id=session_id,
            owner_profile=owner_profile,
            job_id=job_id,
            acquired_at=now.isoformat(),
            heartbeat_at=now.isoformat(),
            expires_at=(now + timedelta(seconds=ttl)).isoformat(),
            paused_for_user=False,
        )
        if self.db.insert_lock(rec):
            self._active_jobs[session_id] = job_id
            return rec

        existing = self.db.get_lock(session_id)
        raise ToolError(
            ErrorCode.SESSION_LOCKED,
            f"Session '{session_id}' write lock is held by profile '{existing.owner_profile if existing else 'unknown'}' (job {existing.job_id if existing else 'unknown'}).",
            details=existing.model_dump() if existing else {},
        )

    async def acquire_with_wait(
        self,
        session_id: str,
        *,
        owner_profile: str,
        job_id: str,
        wait_timeout_s: float = 15.0,
    ) -> SessionLockRecord:
        """Queue politely until the session lock is free or wait_timeout_s expires."""
        deadline = asyncio.get_running_loop().time() + wait_timeout_s
        while True:
            try:
                return self.acquire(session_id, owner_profile=owner_profile, job_id=job_id)
            except ToolError as err:
                if err.code != ErrorCode.SESSION_LOCKED:
                    raise
                if asyncio.get_running_loop().time() >= deadline:
                    raise
                await asyncio.sleep(0.05)

    def heartbeat(self, session_id: str, job_id: str, ttl_seconds: int | None = None) -> bool:
        now = datetime.now(UTC)
        ttl = ttl_seconds or self.default_ttl_seconds
        return self.db.update_lock_heartbeat(
            session_id, job_id, now.isoformat(), (now + timedelta(seconds=ttl)).isoformat()
        )

    def release(self, session_id: str, job_id: str) -> bool:
        if self._active_jobs.get(session_id) == job_id:
            self._active_jobs.pop(session_id, None)
        return self.db.delete_lock(session_id, job_id=job_id)

    def recover_stale_lock(self, session_id: str, *, browser_healthy: bool) -> dict[str, Any]:
        """Admin recovery: never expires an actively running operation; checks expiry and browser health first."""
        existing = self.db.get_lock(session_id)
        if not existing:
            return {"recovered": False, "reason": "no_lock_present", "session_id": session_id}

        if self._active_jobs.get(session_id) == existing.job_id and browser_healthy:
            raise ToolError(
                ErrorCode.SESSION_LOCKED,
                f"Cannot recover lock on '{session_id}': job {existing.job_id} is actively executing on a healthy browser.",
            )

        expired = datetime.fromisoformat(existing.expires_at) < datetime.now(UTC)
        if not expired and browser_healthy:
            raise ToolError(
                ErrorCode.SESSION_LOCKED,
                f"Lock on '{session_id}' has not expired yet (expires_at={existing.expires_at}).",
            )

        self._active_jobs.pop(session_id, None)
        self.db.delete_lock(session_id)
        return {
            "recovered": True,
            "session_id": session_id,
            "released_job_id": existing.job_id,
            "was_expired": expired,
            "browser_healthy": browser_healthy,
            "recovered_at": utc_now_iso(),
        }

    def status(self, session_id: str = "default") -> dict[str, Any]:
        rec = self.db.get_lock(session_id)
        return {
            "session_id": session_id,
            "locked": rec is not None,
            "paused_for_user": self.is_paused_for_user(session_id),
            "lock": rec.model_dump() if rec else None,
        }
