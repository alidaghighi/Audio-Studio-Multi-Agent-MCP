"""Versioned internal bridge protocol, structured error codes, and provenance envelopes."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

from ai_audiostudio import __version__

PROTOCOL_VERSION = "1.0"


class ErrorCode(StrEnum):
    APP_SERVER_NOT_RUNNING = "APP_SERVER_NOT_RUNNING"
    BROWSER_NOT_CONNECTED = "BROWSER_NOT_CONNECTED"
    DISPLAY_UNAVAILABLE = "DISPLAY_UNAVAILABLE"
    PAGE_CRASHED = "PAGE_CRASHED"
    AUDIO_CONTEXT_SUSPENDED = "AUDIO_CONTEXT_SUSPENDED"
    CONFIGURATION_REQUIRED = "CONFIGURATION_REQUIRED"
    SOURCE_TREE_MODIFIED = "SOURCE_TREE_MODIFIED"
    UPSTREAM_UI_DRIFT_DETECTED = "UPSTREAM_UI_DRIFT_DETECTED"
    UNSUPPORTED_OPERATION = "UNSUPPORTED_OPERATION"
    INVALID_SELECTION = "INVALID_SELECTION"
    SESSION_LOCKED = "SESSION_LOCKED"
    USER_CONFIRMATION_REQUIRED = "USER_CONFIRMATION_REQUIRED"
    USER_INTERVENTION_DETECTED = "USER_INTERVENTION_DETECTED"
    UNEXPECTED_MODAL_DIALOG = "UNEXPECTED_MODAL_DIALOG"
    DOWNLOAD_TIMEOUT = "DOWNLOAD_TIMEOUT"
    EXPORT_VALIDATION_FAILED = "EXPORT_VALIDATION_FAILED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    PATH_OUTSIDE_WORKSPACE = "PATH_OUTSIDE_WORKSPACE"
    OPERATION_FAILED = "OPERATION_FAILED"


ExecutionRoute = Literal[
    "audio_studio_native_api",
    "audio_studio_ui_automation",
    "audio_studio_headless_browser",
    "external_audio_engine",
    "unsupported",
]

BrowserMode = Literal["headed", "headless", "none"]


class BridgeError(BaseModel):
    code: ErrorCode
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    alternatives: list[str] = Field(default_factory=list)


class ExecutionProvenance(BaseModel):
    execution_route: ExecutionRoute
    upstream_commit: str
    browser_mode: BrowserMode = "headed"
    browser_version: str | None = None
    tool_version: str = __version__
    duration_ms: float = 0.0
    parameters_applied: dict[str, Any] = Field(default_factory=dict)
    input_hashes: dict[str, str] = Field(default_factory=dict)
    output_hashes: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    console_warnings: list[str] = Field(default_factory=list)
    verification: dict[str, Any] = Field(default_factory=dict)


class BridgeRequest(BaseModel):
    protocol_version: str = PROTOCOL_VERSION
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    idempotency_key: str | None = None
    session_id: str = "default"
    operation: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    deadline_ms: int = Field(default=60000, ge=1000, le=600000)


class BridgeResponse(BaseModel):
    protocol_version: str = PROTOCOL_VERSION
    request_id: str
    job_id: str
    session_id: str = "default"
    status: Literal["succeeded", "failed", "waiting_for_user", "cancelled", "needs_recovery"]
    result: dict[str, Any] | None = None
    error: BridgeError | None = None
    execution: ExecutionProvenance


class ToolError(Exception):
    """Structured domain exception translated cleanly into BridgeError without leaking stack traces."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        alternatives: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.alternatives = alternatives or []

    def to_bridge_error(self) -> BridgeError:
        return BridgeError(
            code=self.code,
            message=self.message,
            details=self.details,
            alternatives=self.alternatives,
        )
