"""Capability matrix loader and query interface pinned to the audited Audio Studio commit."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError


class CapabilityMatrix:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        self._by_tool: dict[str, dict[str, Any]] = {
            op["tool"]: op for op in self.raw.get("operations", [])
        }

    @property
    def upstream_commit_sha(self) -> str:
        return str(self.raw.get("upstream_commit_sha", "unknown"))

    @property
    def audio_studio_last_commit_sha(self) -> str:
        return str(self.raw.get("audio_studio_last_commit_sha", "unknown"))

    @property
    def application_version(self) -> str:
        return str(self.raw.get("application_version", "unknown"))

    @property
    def application_license(self) -> str:
        return str(self.raw.get("application_license", "AGPL-3.0-only"))

    def get(self, tool_name: str) -> dict[str, Any] | None:
        return self._by_tool.get(tool_name)

    def require_supported(self, tool_name: str) -> dict[str, Any]:
        cap = self.get(tool_name)
        if not cap:
            raise ToolError(
                ErrorCode.UNSUPPORTED_OPERATION,
                f"Operation '{tool_name}' is not present in the audited Audio Studio capability matrix.",
            )
        if not cap.get("supported", False):
            raise ToolError(
                ErrorCode.UNSUPPORTED_OPERATION,
                f"Operation '{tool_name}' is unsupported in unmodified HeyPuter Audio Studio ({cap.get('contract', '')}).",
                alternatives=[cap.get("verification", "Use a supported alternative tool.")],
            )
        return cap

    def summary(self) -> dict[str, Any]:
        ops = list(self._by_tool.values())
        by_route: dict[str, int] = {}
        for op in ops:
            r = str(op.get("execution_route", "unknown"))
            by_route[r] = by_route.get(r, 0) + 1
        return {
            "application": self.raw.get("application"),
            "application_version": self.application_version,
            "application_license": self.application_license,
            "upstream_commit_sha": self.upstream_commit_sha,
            "audio_studio_last_commit_sha": self.audio_studio_last_commit_sha,
            "total_operations": len(ops),
            "supported_count": sum(1 for o in ops if o.get("supported")),
            "unsupported_count": sum(1 for o in ops if not o.get("supported")),
            "by_execution_route": by_route,
            "export_formats": self.raw.get("export_formats_verified", []),
            "selector_contracts": self.raw.get("selector_contracts", {}),
        }

    def all_operations(self) -> list[dict[str, Any]]:
        return list(self._by_tool.values())
