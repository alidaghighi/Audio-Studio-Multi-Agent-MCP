"""Least-privilege client profile enforcement, scope checks, confirmation tokens, and injection guard."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.storage.database import Database

PROHIBITED_OPERATIONS = frozenset({
    "execute_arbitrary_js",
    "eval_in_page",
    "arbitrary_shell_exec",
    "arbitrary_powershell_exec",
    "eval",
    "exec",
    "run_shell",
    "run_script_raw",
    "modify_upstream_source",
})

# Patterns that indicate an attempt to inject arbitrary JS/shell commands via tool parameters
INJECTION_KEY_NAMES = frozenset({"js", "javascript", "code", "script_source", "eval", "shell", "cmd", "command_line"})


class ClientProfile(BaseModel):
    name: str
    transport: str = "stdio"
    allowed_scopes: set[str] = Field(default_factory=lambda: {"read", "edit_copy", "export", "browser_ui_automation"})
    allow_destructive: bool = False
    require_confirmation_for_destructive: bool = True
    require_confirmation_for_mutating_writes: bool = False
    max_payload_bytes: int = 1_048_576
    rate_limit_rpm: int = 120


class PermissionEngine:
    def __init__(self, profiles_path: Path, db: Database) -> None:
        self.db = db
        self.profiles: dict[str, ClientProfile] = {}
        self._load_profiles(profiles_path)

    def _load_profiles(self, path: Path) -> None:
        if path.is_file():
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            for name, cfg in (raw.get("profiles") or {}).items():
                self.profiles[name] = ClientProfile(
                    name=name,
                    transport=cfg.get("transport", "stdio"),
                    allowed_scopes=set(cfg.get("allowed_scopes", ["read"])),
                    allow_destructive=bool(cfg.get("allow_destructive", False)),
                    require_confirmation_for_destructive=bool(
                        cfg.get("require_confirmation_for_destructive", True)
                    ),
                    require_confirmation_for_mutating_writes=bool(
                        cfg.get("require_confirmation_for_mutating_writes", False)
                    ),
                    max_payload_bytes=int(cfg.get("max_payload_bytes", 1_048_576)),
                    rate_limit_rpm=int(cfg.get("rate_limit_rpm", 120)),
                )
        if "generic_mcp" not in self.profiles:
            self.profiles["generic_mcp"] = ClientProfile(name="generic_mcp")

    def get_profile(self, name: str) -> ClientProfile:
        return self.profiles.get(name) or self.profiles["generic_mcp"]

    def reject_arbitrary_execution(self, operation: str, arguments: dict[str, Any] | None = None) -> None:
        op_lower = operation.strip().lower()
        if op_lower in PROHIBITED_OPERATIONS or any(
            bad in op_lower for bad in ("arbitrary_js", "eval_in_page", "shell_exec", "powershell")
        ):
            raise ToolError(
                ErrorCode.PERMISSION_DENIED,
                f"Operation '{operation}' is permanently prohibited. Only allowlisted Audio Studio adapter tools are permitted.",
            )
        if arguments:
            for k in arguments:
                if str(k).strip().lower() in INJECTION_KEY_NAMES:
                    raise ToolError(
                        ErrorCode.PERMISSION_DENIED,
                        f"Parameter '{k}' is rejected: arbitrary code or command strings are permanently prohibited.",
                    )

    def check_scope(
        self,
        *,
        profile_name: str,
        required_scope: str,
        operation: str,
        destructive: bool = False,
        confirmation_token: str | None = None,
        confirmation_action: str | None = None,
        confirmation_summary: str | None = None,
    ) -> None:
        self.reject_arbitrary_execution(operation)
        profile = self.get_profile(profile_name)

        if destructive:
            if not profile.allow_destructive and "destructive" not in profile.allowed_scopes:
                raise ToolError(
                    ErrorCode.PERMISSION_DENIED,
                    f"Destructive operation '{operation}' is disabled for profile '{profile.name}'.",
                )
            if profile.require_confirmation_for_destructive:
                action = confirmation_action or operation
                if not confirmation_token or not self.db.consume_confirmation_token(
                    confirmation_token, action, profile.name
                ):
                    token = self.issue_confirmation_token(
                        action=action,
                        profile_name=profile.name,
                        summary=confirmation_summary or f"Confirm destructive action: {operation}",
                    )
                    raise ToolError(
                        ErrorCode.USER_CONFIRMATION_REQUIRED,
                        f"Explicit user confirmation is required for '{operation}'. Re-run with confirmation_token after user approval.",
                        details={"confirmation_token": token, "action": action},
                    )
            return

        if required_scope not in profile.allowed_scopes:
            raise ToolError(
                ErrorCode.PERMISSION_DENIED,
                f"Scope '{required_scope}' required by '{operation}' is not granted to profile '{profile.name}'.",
            )

        if (
            profile.require_confirmation_for_mutating_writes
            and required_scope in ("write_project", "destructive")
        ):
            action = confirmation_action or operation
            if not confirmation_token or not self.db.consume_confirmation_token(
                confirmation_token, action, profile.name
            ):
                token = self.issue_confirmation_token(
                    action=action,
                    profile_name=profile.name,
                    summary=confirmation_summary or f"Confirm remote write action: {operation}",
                )
                raise ToolError(
                    ErrorCode.USER_CONFIRMATION_REQUIRED,
                    f"Remote profile '{profile.name}' requires local user confirmation for '{operation}'.",
                    details={"confirmation_token": token, "action": action},
                )

    def issue_confirmation_token(
        self, *, action: str, profile_name: str, summary: str, ttl_seconds: int = 300
    ) -> str:
        token = f"confirm_{secrets.token_urlsafe(18)}"
        expires = (datetime.now(UTC) + timedelta(seconds=ttl_seconds)).isoformat()
        self.db.save_confirmation_token(token, action, profile_name, summary, expires)
        return token
