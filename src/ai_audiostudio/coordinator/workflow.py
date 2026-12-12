"""Multi-agent workflow orchestration engine with editable templates, handoff manifests, and approval gates."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, Field

from ai_audiostudio.bridge.protocol import BridgeResponse, ErrorCode, ToolError
from ai_audiostudio.coordinator.jobs import JobManager
from ai_audiostudio.security.permissions import PermissionEngine
from ai_audiostudio.storage.database import Database
from ai_audiostudio.storage.models import JobState

BUILTIN_TEMPLATES: dict[str, dict[str, Any]] = {
    "podcast_cleanup": {
        "name": "podcast_cleanup",
        "description": "Open working copy, apply DeNoise + DeEsser + Speech Volume Leveler in Audio Studio, export WAV, and run full QA.",
        "steps": [
            {"stage": "editor", "tool": "audiostudio_open_audio", "arguments": {"path": "$input_path"}},
            {"stage": "cleanup", "tool": "restoration_noise_reduction", "arguments": {"method": "denoise"}},
            {"stage": "cleanup", "tool": "restoration_de_ess", "arguments": {}},
            {"stage": "export", "tool": "export_wav", "arguments": {"output_path": "$output_path"}},
            {"stage": "qa", "tool": "qa_generate_report", "arguments": {"path": "$output_path"}},
        ],
    },
    "dialogue_edit": {
        "name": "dialogue_edit",
        "description": "Open working copy, apply gentle fade-in/fade-out and gain adjustment, export WAV, and validate with QA.",
        "steps": [
            {"stage": "editor", "tool": "audiostudio_open_audio", "arguments": {"path": "$input_path"}},
            {"stage": "editor", "tool": "waveform_adjust_gain", "arguments": {"gain_db": "$gain_db"}},
            {"stage": "editor", "tool": "waveform_fade_in", "arguments": {}},
            {"stage": "editor", "tool": "waveform_fade_out", "arguments": {}},
            {"stage": "export", "tool": "export_wav", "arguments": {"output_path": "$output_path"}},
            {"stage": "qa", "tool": "qa_verify_file", "arguments": {"path": "$output_path"}},
        ],
    },
    "mastering_and_qa": {
        "name": "mastering_and_qa",
        "description": "Open working copy, apply Mastering + Hard Limiter chain in Audio Studio, export WAV, and validate against explicit loudness target.",
        "steps": [
            {"stage": "editor", "tool": "audiostudio_open_audio", "arguments": {"path": "$input_path"}},
            {"stage": "mastering", "tool": "master_apply_chain", "arguments": {"ceiling_db": "$ceiling_db"}},
            {"stage": "export", "tool": "export_wav", "arguments": {"output_path": "$output_path"}},
            {
                "stage": "qa",
                "tool": "master_validate_target",
                "arguments": {
                    "path": "$output_path",
                    "target_lufs": "$target_lufs",
                    "max_true_peak_dbtp": "$ceiling_db",
                },
            },
        ],
    },
}


class HandoffManifest(BaseModel):
    workflow_id: str
    session_id: str
    stage_index: int
    stage_name: str
    tool: str
    status: str
    input_hashes: dict[str, str] = Field(default_factory=dict)
    output_hashes: dict[str, str] = Field(default_factory=dict)
    parameters_applied: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    requested_next_step: str | None = None


StepRunner = Callable[[str, dict[str, Any]], Awaitable[BridgeResponse]]


class WorkflowEngine:
    def __init__(self, db: Database, jobs: JobManager, permissions: PermissionEngine) -> None:
        self.db = db
        self.jobs = jobs
        self.permissions = permissions
        self._pending_runs: dict[str, dict[str, Any]] = {}

    def list_templates(self) -> list[dict[str, Any]]:
        custom = self.db.list_workflow_templates()
        custom_names = {t["name"] for t in custom}
        out = [v for k, v in BUILTIN_TEMPLATES.items() if k not in custom_names]
        out.extend(custom)
        return sorted(out, key=lambda x: x["name"])

    def create_template(
        self,
        *,
        name: str,
        description: str,
        steps: list[dict[str, Any]],
        allowed_tools: set[str],
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Template name cannot be empty.")
        if not steps:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Workflow template must contain at least one step.")
        for step in steps:
            tool = str(step.get("tool", "")).strip()
            self.permissions.reject_arbitrary_execution(tool, step.get("arguments"))
            if tool not in allowed_tools:
                raise ToolError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"Workflow step references unknown or disallowed tool '{tool}'.",
                )
        self.db.save_workflow_template(clean_name, description, steps)
        return {"saved": True, "name": clean_name, "step_count": len(steps)}

    def _resolve_template(self, template_name: str | None, steps: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        if steps:
            return steps
        if not template_name:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Provide either template_name or explicit steps.")
        tpl = self.db.get_workflow_template(template_name) or BUILTIN_TEMPLATES.get(template_name)
        if not tpl:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Unknown workflow template '{template_name}'.")
        return list(tpl["steps"])

    @staticmethod
    def _substitute_vars(args: dict[str, Any], variables: dict[str, Any]) -> dict[str, Any]:
        resolved: dict[str, Any] = {}
        for k, v in args.items():
            if isinstance(v, str) and v.startswith("$"):
                var_name = v[1:]
                if var_name in variables and variables[var_name] is not None:
                    resolved[k] = variables[var_name]
            else:
                resolved[k] = v
        return resolved

    async def run_workflow(
        self,
        *,
        client_profile: str,
        session_id: str,
        step_runner: StepRunner,
        template_name: str | None = None,
        steps: list[dict[str, Any]] | None = None,
        variables: dict[str, Any] | None = None,
        require_stage_approval: bool = False,
    ) -> dict[str, Any]:
        step_list = self._resolve_template(template_name, steps)
        vars_map = variables or {}
        job = self.jobs.create(
            operation=f"workflow:{template_name or 'custom'}",
            client_profile=client_profile,
            session_id=session_id,
            arguments={"template_name": template_name, "step_count": len(step_list)},
        )
        self.jobs.transition(job.job_id, JobState.RUNNING)

        run_state: dict[str, Any] = {
            "workflow_id": job.job_id,
            "session_id": session_id,
            "client_profile": client_profile,
            "steps": step_list,
            "variables": vars_map,
            "next_index": 0,
            "handoffs": [],
            "require_stage_approval": require_stage_approval,
            "approval_token": None,
        }
        self._pending_runs[job.job_id] = run_state
        return await self._advance_run(job.job_id, step_runner)

    async def approve_workflow(
        self,
        *,
        workflow_id: str,
        approval_token: str,
        client_profile: str,
        step_runner: StepRunner,
    ) -> dict[str, Any]:
        run_state = self._pending_runs.get(workflow_id)
        if not run_state:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"No pending workflow waiting for approval: {workflow_id}")
        if not self.db.consume_confirmation_token(approval_token, f"workflow_stage:{workflow_id}", client_profile):
            raise ToolError(ErrorCode.PERMISSION_DENIED, "Invalid or expired workflow approval token.")
        self.jobs.transition(workflow_id, JobState.RUNNING)
        run_state["approval_token"] = None
        return await self._advance_run(workflow_id, step_runner)

    async def _advance_run(self, workflow_id: str, step_runner: StepRunner) -> dict[str, Any]:
        state = self._pending_runs[workflow_id]
        steps: list[dict[str, Any]] = state["steps"]
        vars_map: dict[str, Any] = state["variables"]
        handoffs: list[dict[str, Any]] = state["handoffs"]

        while state["next_index"] < len(steps):
            if self.jobs.is_cancelled(workflow_id):
                self.jobs.transition(workflow_id, JobState.CANCELLED, error_message="Workflow cancelled")
                self._pending_runs.pop(workflow_id, None)
                return {"workflow_id": workflow_id, "status": "cancelled", "handoffs": handoffs}

            idx = state["next_index"]
            step = steps[idx]
            tool = str(step["tool"])
            step_args = self._substitute_vars(step.get("arguments", {}), vars_map)

            resp = await step_runner(tool, step_args)
            next_step_name = steps[idx + 1]["tool"] if idx + 1 < len(steps) else None
            handoff = HandoffManifest(
                workflow_id=workflow_id,
                session_id=state["session_id"],
                stage_index=idx,
                stage_name=str(step.get("stage", f"stage_{idx + 1}")),
                tool=tool,
                status=resp.status,
                input_hashes=resp.execution.input_hashes,
                output_hashes=resp.execution.output_hashes,
                parameters_applied=step_args,
                warnings=resp.execution.warnings,
                requested_next_step=next_step_name,
            )
            handoffs.append(handoff.model_dump())

            if resp.status != "succeeded":
                err_code = resp.error.code.value if resp.error else ErrorCode.OPERATION_FAILED.value
                err_msg = resp.error.message if resp.error else f"Workflow stage {idx} ({tool}) failed."
                self.jobs.transition(workflow_id, JobState.FAILED, result={"handoffs": handoffs}, error_code=err_code, error_message=err_msg)
                self._pending_runs.pop(workflow_id, None)
                return {
                    "workflow_id": workflow_id,
                    "status": "failed",
                    "failed_stage": idx,
                    "error": resp.error.model_dump() if resp.error else {"code": err_code, "message": err_msg},
                    "handoffs": handoffs,
                }

            state["next_index"] = idx + 1

            if state["require_stage_approval"] and state["next_index"] < len(steps):
                token = self.permissions.issue_confirmation_token(
                    action=f"workflow_stage:{workflow_id}",
                    profile_name=state["client_profile"],
                    summary=f"Approve next workflow stage {state['next_index']}: {steps[state['next_index']]['tool']}",
                )
                state["approval_token"] = token
                self.jobs.transition(
                    workflow_id,
                    JobState.WAITING_FOR_USER,
                    result={"handoffs": handoffs, "next_stage": state["next_index"], "approval_token": token},
                )
                return {
                    "workflow_id": workflow_id,
                    "status": "waiting_for_user",
                    "next_stage_index": state["next_index"],
                    "next_stage_tool": steps[state["next_index"]]["tool"],
                    "approval_token": token,
                    "handoffs": handoffs,
                }

        result_payload = {"workflow_id": workflow_id, "status": "succeeded", "handoffs": handoffs, "completed_stages": len(handoffs)}
        self.jobs.transition(workflow_id, JobState.SUCCEEDED, result=result_payload)
        self._pending_runs.pop(workflow_id, None)
        return result_payload

    def get_status(self, workflow_id: str) -> dict[str, Any]:
        rec = self.jobs.get(workflow_id)
        if not rec:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Unknown workflow/job id: {workflow_id}")
        return rec.model_dump()

    def cancel(self, workflow_id: str) -> dict[str, Any]:
        rec = self.jobs.request_cancel(workflow_id)
        if not rec:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Unknown workflow/job id: {workflow_id}")
        return rec.model_dump()
