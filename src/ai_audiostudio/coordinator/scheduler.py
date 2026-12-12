"""Central multi-agent task coordinator: permissions, capability gates, locking, provenance, and audit."""

from __future__ import annotations

import inspect
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from ai_audiostudio.audiostudio.capabilities import CapabilityMatrix
from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.protocol import (
    BridgeError,
    BridgeResponse,
    ErrorCode,
    ExecutionProvenance,
    ExecutionRoute,
    ToolError,
)
from ai_audiostudio.coordinator.jobs import JobManager
from ai_audiostudio.coordinator.locks import SessionLockManager
from ai_audiostudio.security.audit import AuditLogger
from ai_audiostudio.security.permissions import PermissionEngine
from ai_audiostudio.storage.models import JobState

OperationHandler = Callable[[], dict[str, Any] | Awaitable[dict[str, Any]]]


class TaskCoordinator:
    def __init__(
        self,
        *,
        capabilities: CapabilityMatrix,
        permissions: PermissionEngine,
        locks: SessionLockManager,
        jobs: JobManager,
        audit: AuditLogger,
        browser: BrowserManager,
    ) -> None:
        self.capabilities = capabilities
        self.permissions = permissions
        self.locks = locks
        self.jobs = jobs
        self.audit = audit
        self.browser = browser

    async def execute(
        self,
        *,
        operation: str,
        client_profile: str,
        required_scope: str,
        handler: OperationHandler,
        arguments: dict[str, Any] | None = None,
        session_id: str = "default",
        mutating_browser: bool = False,
        destructive: bool = False,
        confirmation_token: str | None = None,
        confirmation_action: str | None = None,
        idempotency_key: str | None = None,
        lock_wait_s: float = 15.0,
        route_override: ExecutionRoute | None = None,
    ) -> BridgeResponse:
        request_id = str(uuid.uuid4())
        t0 = time.perf_counter()
        args = arguments or {}

        # Determine capability route (always honest, never fabricated)
        cap = self.capabilities.get(operation)
        route: ExecutionRoute = route_override or (
            cap["execution_route"] if cap else "external_audio_engine"
        )
        if route in ("audio_studio_native_api", "audio_studio_ui_automation") and self.browser.browser_mode == "headless":
            route = "audio_studio_headless_browser"

        job = self.jobs.create(
            operation=operation,
            client_profile=client_profile,
            session_id=session_id,
            arguments=args,
            idempotency_key=idempotency_key,
        )
        if idempotency_key and job.state == JobState.SUCCEEDED and job.result is not None:
            return BridgeResponse(
                request_id=request_id,
                job_id=job.job_id,
                session_id=session_id,
                status="succeeded",
                result=job.result,
                execution=ExecutionProvenance(
                    execution_route=route,
                    upstream_commit=self.capabilities.upstream_commit_sha,
                    browser_mode=self.browser.browser_mode,
                    browser_version=self.browser.browser_version,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    parameters_applied=args,
                    verification={"idempotent_replay": True},
                ),
            )

        lock_acquired = False
        try:
            # 1. Security & injection check
            self.permissions.reject_arbitrary_execution(operation, args)
            self.permissions.check_scope(
                profile_name=client_profile,
                required_scope=required_scope,
                operation=operation,
                destructive=destructive,
                confirmation_token=confirmation_token,
                confirmation_action=confirmation_action,
            )

            # 2. Capability gate (honest UNSUPPORTED_OPERATION for audited gaps)
            if cap is not None:
                self.capabilities.require_supported(operation)

            # 3. Exclusive write lock for browser-mutating actions; read-only QA runs concurrently!
            if mutating_browser:
                await self.locks.acquire_with_wait(
                    session_id,
                    owner_profile=client_profile,
                    job_id=job.job_id,
                    wait_timeout_s=lock_wait_s,
                )
                lock_acquired = True

            self.jobs.transition(job.job_id, JobState.RUNNING)

            raw = handler()
            result = await raw if inspect.isawaitable(raw) else raw

            if self.jobs.is_cancelled(job.job_id):
                self.jobs.transition(job.job_id, JobState.CANCELLED, error_message="Cancelled")
                status = "cancelled"
            else:
                self.jobs.transition(job.job_id, JobState.SUCCEEDED, result=result)
                status = "succeeded"

            telemetry = self.browser.observer.snapshot()
            input_hashes = result.pop("_input_hashes", {}) if isinstance(result, dict) else {}
            output_hashes = result.pop("_output_hashes", {}) if isinstance(result, dict) else {}
            verification = result.pop("_verification", {}) if isinstance(result, dict) else {}
            warnings = result.pop("_warnings", []) if isinstance(result, dict) else []

            provenance = ExecutionProvenance(
                execution_route=route,
                upstream_commit=self.capabilities.upstream_commit_sha,
                browser_mode=self.browser.browser_mode if route != "external_audio_engine" else "none",
                browser_version=self.browser.browser_version,
                duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                parameters_applied=args,
                input_hashes=input_hashes,
                output_hashes=output_hashes,
                warnings=warnings,
                console_warnings=telemetry["console_warnings"][-10:],
                verification=verification,
            )

            self.audit.log(
                request_id=request_id,
                job_id=job.job_id,
                session_id=session_id,
                client_profile=client_profile,
                operation=operation,
                execution_route=route,
                status=status,
                input_hashes=input_hashes,
                output_hashes=output_hashes,
            )

            return BridgeResponse(
                request_id=request_id,
                job_id=job.job_id,
                session_id=session_id,
                status=status,  # type: ignore[arg-type]
                result=result,
                execution=provenance,
            )

        except ToolError as err:
            target_state = (
                JobState.WAITING_FOR_USER
                if err.code in (ErrorCode.USER_CONFIRMATION_REQUIRED, ErrorCode.USER_INTERVENTION_DETECTED)
                else JobState.NEEDS_RECOVERY
                if err.code == ErrorCode.PAGE_CRASHED
                else JobState.FAILED
            )
            self.jobs.transition(
                job.job_id, target_state, error_code=err.code.value, error_message=err.message
            )
            self.audit.log(
                request_id=request_id,
                job_id=job.job_id,
                session_id=session_id,
                client_profile=client_profile,
                operation=operation,
                execution_route=route,
                status=target_state.value,
                error_code=err.code.value,
                details={"message": err.message},
            )
            return BridgeResponse(
                request_id=request_id,
                job_id=job.job_id,
                session_id=session_id,
                status=target_state.value,  # type: ignore[arg-type]
                error=err.to_bridge_error(),
                execution=ExecutionProvenance(
                    execution_route=route,
                    upstream_commit=self.capabilities.upstream_commit_sha,
                    browser_mode=self.browser.browser_mode if route != "external_audio_engine" else "none",
                    browser_version=self.browser.browser_version,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    parameters_applied=args,
                ),
            )
        except Exception as exc:
            # Never leak raw stack traces to MCP clients
            safe_msg = f"Unexpected internal error during '{operation}': {type(exc).__name__}"
            self.jobs.transition(
                job.job_id, JobState.FAILED, error_code=ErrorCode.OPERATION_FAILED.value, error_message=safe_msg
            )
            self.audit.log(
                request_id=request_id,
                job_id=job.job_id,
                session_id=session_id,
                client_profile=client_profile,
                operation=operation,
                execution_route=route,
                status="failed",
                error_code=ErrorCode.OPERATION_FAILED.value,
            )
            return BridgeResponse(
                request_id=request_id,
                job_id=job.job_id,
                session_id=session_id,
                status="failed",
                error=BridgeError(code=ErrorCode.OPERATION_FAILED, message=safe_msg),
                execution=ExecutionProvenance(
                    execution_route=route,
                    upstream_commit=self.capabilities.upstream_commit_sha,
                    browser_mode=self.browser.browser_mode if route != "external_audio_engine" else "none",
                    browser_version=self.browser.browser_version,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    parameters_applied=args,
                ),
            )
        finally:
            if lock_acquired:
                self.locks.release(session_id, job.job_id)
