"""Upstream Audio Studio zero-modification integrity verifier.

Verifies that <AUDIO_STUDIO_PATH> and its containing HeyPuter/everything checkout
have zero unauthorized source modifications via git status and SHA-256 manifest checks.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.hashing import sha256_git_normalized


class UpstreamIntegrityResult(BaseModel):
    ok: bool
    source_tree_clean: bool
    git_status_clean: bool
    repo_head_sha: str | None = None
    expected_commit_sha: str | None = None
    commit_matches: bool = False
    tracked_files_checked: int = 0
    modified_source_files: list[str] = Field(default_factory=list)
    missing_files: list[str] = Field(default_factory=list)
    untracked_files: list[str] = Field(default_factory=list)
    lockfile_only_drift: list[str] = Field(default_factory=list)
    git_status_porcelain: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _run_git(repo_dir: Path, *args: str) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
        return proc.returncode, proc.stdout.rstrip("\r\n"), proc.stderr.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 127, "", "git not found or timed out"


def verify_upstream_integrity(
    audio_studio_path: Path | None,
    manifest_path: Path | None = None,
    *,
    strict_lockfile: bool = False,
) -> UpstreamIntegrityResult:
    if not audio_studio_path or not audio_studio_path.is_dir():
        return UpstreamIntegrityResult(
            ok=False,
            source_tree_clean=False,
            git_status_clean=False,
            warnings=["Configured <AUDIO_STUDIO_PATH> does not exist."],
        )

    rc_top, top_out, _ = _run_git(audio_studio_path, "rev-parse", "--show-toplevel")
    repo_root = Path(top_out) if rc_top == 0 and top_out else None

    repo_sha: str | None = None
    status_lines: list[str] = []
    untracked: list[str] = []
    git_modified_source: list[str] = []
    lockfile_drift: list[str] = []

    if repo_root is not None:
        _, sha_out, _ = _run_git(repo_root, "rev-parse", "HEAD")
        repo_sha = sha_out.strip() or None
        _, st_out, _ = _run_git(repo_root, "status", "--porcelain", "--", "src/audio-studio", "dev/puter-localhost.mjs")
        status_lines = [line for line in st_out.splitlines() if line.strip()]
        for line in status_lines:
            code = line[:2]
            rel = line[3:].strip().replace("\\", "/") if len(line) > 3 and line[2] == " " else line.split(None, 1)[-1].strip().replace("\\", "/")
            if code == "??":
                untracked.append(rel)
            elif rel.endswith("package-lock.json"):
                lockfile_drift.append(rel)
            else:
                git_modified_source.append(rel)

    expected_sha: str | None = None
    checked = 0
    missing: list[str] = []
    hash_modified_source: list[str] = []

    if manifest_path and manifest_path.is_file() and repo_root is not None:
        manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected_sha = manifest.get("upstream_repo_commit_sha")
        files_map: dict[str, str] = manifest.get("files") or {}
        checked = len(files_map)
        for rel, expected_hash in files_map.items():
            target = repo_root / Path(rel)
            if not target.is_file():
                missing.append(rel)
                continue
            actual_hash = sha256_git_normalized(target)
            if actual_hash != expected_hash:
                if rel.endswith("package-lock.json"):
                    if rel not in lockfile_drift:
                        lockfile_drift.append(rel)
                else:
                    hash_modified_source.append(rel)

    modified_source = sorted(set(git_modified_source) | set(hash_modified_source))
    warnings: list[str] = []
    if lockfile_drift:
        warnings.append(
            f"Pre-existing npm lockfile diff observed ({', '.join(lockfile_drift)}); zero Audio Studio source files modified."
        )
    if expected_sha and repo_sha and repo_sha != expected_sha:
        warnings.append(
            f"Upstream commit SHA ({repo_sha[:12]}) differs from pinned manifest ({expected_sha[:12]}). Run 'ai-audiostudio check-drift'."
        )

    git_clean = len(status_lines) == 0
    source_clean = len(modified_source) == 0 and len(missing) == 0 and len(untracked) == 0
    if strict_lockfile and lockfile_drift:
        source_clean = False

    return UpstreamIntegrityResult(
        ok=source_clean,
        source_tree_clean=source_clean,
        git_status_clean=git_clean,
        repo_head_sha=repo_sha,
        expected_commit_sha=expected_sha,
        commit_matches=bool(expected_sha and repo_sha == expected_sha),
        tracked_files_checked=checked,
        modified_source_files=modified_source,
        missing_files=sorted(missing),
        untracked_files=sorted(untracked),
        lockfile_only_drift=sorted(set(lockfile_drift)),
        git_status_porcelain=status_lines,
        warnings=warnings,
    )


def assert_upstream_unmodified(
    audio_studio_path: Path | None,
    manifest_path: Path | None = None,
    *,
    strict_lockfile: bool = False,
) -> UpstreamIntegrityResult:
    if not audio_studio_path or not audio_studio_path.is_dir():
        raise ToolError(
            ErrorCode.CONFIGURATION_REQUIRED,
            "AUDIO_STUDIO_PATH is not configured or does not exist. Run: "
            "uvx --from ai-audiostudio-mcp ai-audiostudio setup --sparse-checkout --install-chromium "
            "(or pass --audio-studio-path <path-to-HeyPuter/everything/src/audio-studio>), then reload your MCP client.",
            details={"configured_audio_studio_path": str(audio_studio_path) if audio_studio_path else None},
        )
    res = verify_upstream_integrity(audio_studio_path, manifest_path, strict_lockfile=strict_lockfile)
    if not res.source_tree_clean:
        raise ToolError(
            ErrorCode.SOURCE_TREE_MODIFIED,
            "Upstream Audio Studio source tree has unexpected modifications or missing/untracked files. Refusing to proceed.",
            details={
                "modified_source_files": res.modified_source_files,
                "missing_files": res.missing_files,
                "untracked_files": res.untracked_files,
            },
        )
    return res
