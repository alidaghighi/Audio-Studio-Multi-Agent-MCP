"""Workspace file management: working-copy isolation, atomic staging moves, and directory listings."""

from __future__ import annotations

import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.hashing import sha256_file
from ai_audiostudio.files.validation import (
    ALLOWED_WORKSPACE_EXTENSIONS,
    AUDIO_EXTENSIONS,
    PROJECT_EXTENSIONS,
    resolve_within_roots,
    sanitize_filename,
    validate_extension,
)
from ai_audiostudio.settings import AppSettings


class WorkspaceManager:
    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.settings.ensure_runtime_dirs()

    @property
    def readable_roots(self) -> list[Path]:
        return [
            self.settings.projects_dir,
            self.settings.exports_dir,
            self.settings.backups_dir,
            self.settings.temp_dir,
            self.settings.install_root,
        ]

    @property
    def writable_export_roots(self) -> list[Path]:
        return [self.settings.exports_dir, self.settings.projects_dir, self.settings.temp_dir]

    def resolve_input_file(self, raw_path: str | Path, *, allow_audio: bool = True, allow_project: bool = True) -> Path:
        allowed_exts: set[str] = set()
        if allow_audio:
            allowed_exts |= set(AUDIO_EXTENSIONS)
        if allow_project:
            allowed_exts |= set(PROJECT_EXTENSIONS)
        resolved = resolve_within_roots(raw_path, self.readable_roots, must_exist=True)
        if not resolved.is_file():
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Expected a file, got directory: {resolved.name}")
        validate_extension(resolved, frozenset(allowed_exts))
        return resolved

    def create_working_copy(self, source_path: Path, *, job_id: str | None = None) -> tuple[Path, str]:
        """Copy source audio/project to a job-scoped working file so original recordings are never modified."""
        source_hash = sha256_file(source_path)
        tag = (job_id or str(uuid.uuid4()))[:8]
        safe_name = sanitize_filename(source_path.stem)
        work_dir = self.settings.temp_dir / "working"
        work_dir.mkdir(parents=True, exist_ok=True)
        working_path = work_dir / f"{safe_name}_{tag}{source_path.suffix.lower()}"
        shutil.copy2(source_path, working_path)
        return working_path, source_hash

    def resolve_output_path(
        self,
        output_path: str | Path | None,
        *,
        default_dir: Path,
        default_name: str,
        overwrite: bool = False,
    ) -> Path:
        if output_path is None or str(output_path).strip() == "":
            safe = sanitize_filename(default_name)
            target = (default_dir / safe).resolve()
        else:
            raw = Path(output_path)
            if not raw.is_absolute():
                target = resolve_within_roots(default_dir / raw, self.writable_export_roots)
            else:
                target = resolve_within_roots(raw, self.writable_export_roots)

        validate_extension(target, ALLOWED_WORKSPACE_EXTENSIONS)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and not overwrite:
            raise ToolError(
                ErrorCode.USER_CONFIRMATION_REQUIRED,
                f"Output file '{target.name}' already exists. Pass a non-existing path or confirm overwrite explicitly.",
                details={"existing_path": str(target), "action": "overwrite_existing_file"},
            )
        return target

    def stage_path(self, filename: str) -> Path:
        staging_dir = self.settings.temp_dir / "staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
        safe = sanitize_filename(filename)
        return staging_dir / f"{uuid.uuid4().hex[:10]}_{safe}"

    def atomic_commit(self, staged: Path, destination: Path) -> str:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staged), str(destination))
        return sha256_file(destination)

    def list_files(self, subdir: str = "all") -> list[dict[str, Any]]:
        mapping = {
            "projects": [self.settings.projects_dir],
            "exports": [self.settings.exports_dir],
            "backups": [self.settings.backups_dir],
            "temp": [self.settings.temp_dir],
            "all": [
                self.settings.projects_dir,
                self.settings.exports_dir,
                self.settings.backups_dir,
            ],
        }
        dirs = mapping.get(subdir)
        if dirs is None:
            raise ToolError(
                ErrorCode.INVALID_ARGUMENT,
                f"Unknown workspace subdirectory '{subdir}'. Use: projects, exports, backups, temp, or all.",
            )
        entries: list[dict[str, Any]] = []
        for root in dirs:
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if not path.is_file():
                    continue
                stat = path.stat()
                entries.append({
                    "workspace": root.name,
                    "relative_path": path.relative_to(self.settings.install_root).as_posix(),
                    "name": path.name,
                    "extension": path.suffix.lower(),
                    "size_bytes": stat.st_size,
                    "modified_utc": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
                })
        return entries
