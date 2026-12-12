"""Read-only browser telemetry observer capturing console messages, page errors, egress blocks, and crashes."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class StateObserver:
    max_entries: int = 200
    console_errors_all: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=200))
    console_errors_unexpected: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=200))
    console_warnings: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=200))
    page_errors: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=200))
    blocked_egress: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=200))
    dialogs_seen: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=50))
    crashed: bool = False

    def reset(self) -> None:
        self.console_errors_all.clear()
        self.console_errors_unexpected.clear()
        self.console_warnings.clear()
        self.page_errors.clear()
        self.blocked_egress.clear()
        self.dialogs_seen.clear()
        self.crashed = False

    def record_console(self, msg_type: str, text: str) -> None:
        entry = {"ts": datetime.now(UTC).isoformat(), "type": msg_type, "text": text}
        if msg_type == "error":
            self.console_errors_all.append(entry)
            if "ERR_BLOCKED_BY_CLIENT" not in text and "Failed to load resource" not in text:
                self.console_errors_unexpected.append(entry)
        elif msg_type == "warning":
            self.console_warnings.append(entry)

    def record_page_error(self, message: str) -> None:
        self.page_errors.append({"ts": datetime.now(UTC).isoformat(), "message": message})

    def record_blocked_egress(self, url: str) -> None:
        self.blocked_egress.append({"ts": datetime.now(UTC).isoformat(), "url": url})

    def record_dialog(self, dialog_type: str, message: str) -> None:
        self.dialogs_seen.append({"ts": datetime.now(UTC).isoformat(), "type": dialog_type, "message": message})

    def mark_crashed(self) -> None:
        self.crashed = True

    def snapshot(self) -> dict[str, Any]:
        return {
            "crashed": self.crashed,
            "unexpected_console_errors": list(self.console_errors_unexpected),
            "console_warnings": [e["text"] for e in self.console_warnings],
            "page_errors": list(self.page_errors),
            "blocked_external_requests": sorted({e["url"] for e in self.blocked_egress}),
            "dialogs_seen": list(self.dialogs_seen),
        }
