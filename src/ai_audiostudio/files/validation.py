"""Cross-platform path validation, workspace boundary enforcement, and filename sanitization."""

from __future__ import annotations

import re
from pathlib import Path

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError

AUDIO_EXTENSIONS = frozenset({
    ".wav", ".wave", ".bwf", ".rf64", ".aif", ".aiff", ".aifc",
    ".flac", ".mp3", ".ogg", ".opus", ".m4a", ".mp4", ".aac", ".webm",
})
PROJECT_EXTENSIONS = frozenset({".asesx", ".zip"})
MARKER_EXTENSIONS = frozenset({".csv", ".tsv", ".txt"})
ALLOWED_WORKSPACE_EXTENSIONS = AUDIO_EXTENSIONS | PROJECT_EXTENSIONS | MARKER_EXTENSIONS | {".json"}


def sanitize_filename(name: str, fallback: str = "untitled") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", name.strip())
    cleaned = cleaned.lstrip("._").strip()
    return (cleaned or fallback)[:180]


def resolve_within_roots(raw_path: str | Path, allowed_roots: list[Path], *, must_exist: bool = False) -> Path:
    """Resolve raw_path and guarantee it stays strictly inside one of allowed_roots (blocks traversal & symlink escapes)."""
    raw_str = str(raw_path).strip()
    if not raw_str or "\x00" in raw_str:
        raise ToolError(ErrorCode.INVALID_ARGUMENT, "Invalid empty or null-byte file path.")

    candidate = Path(raw_str).expanduser()
    if not candidate.is_absolute():
        candidate = allowed_roots[0] / candidate

    try:
        resolved = candidate.resolve(strict=must_exist)
    except FileNotFoundError as exc:
        raise ToolError(ErrorCode.INVALID_ARGUMENT, f"File not found: {candidate.name}") from exc

    resolved_roots = [r.expanduser().resolve() for r in allowed_roots]
    for root in resolved_roots:
        try:
            resolved.relative_to(root)
            return resolved
        except ValueError:
            continue

    raise ToolError(
        ErrorCode.PATH_OUTSIDE_WORKSPACE,
        f"Path '{candidate.name}' resolves outside the configured workspace roots.",
    )


def validate_extension(path: Path, allowed: frozenset[str] = ALLOWED_WORKSPACE_EXTENSIONS) -> None:
    if path.suffix.lower() not in allowed:
        raise ToolError(
            ErrorCode.INVALID_ARGUMENT,
            f"Unsupported file extension '{path.suffix}'. Allowed: {sorted(allowed)}",
        )
