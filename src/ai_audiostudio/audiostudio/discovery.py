"""Cross-platform environment discovery, prerequisite inspection, and optional sparse-checkout."""

from __future__ import annotations

import importlib.metadata
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_audiostudio.audiostudio.integrity import verify_upstream_integrity
from ai_audiostudio.platform_paths import (
    detect_host_platform,
    find_ffmpeg_binaries,
    find_node_binary,
    find_npm_binary,
)
from ai_audiostudio.settings import AppSettings

REQUIRED_NODE_MIN = (22, 12)
REQUIRED_PYTHON_MIN = (3, 12)


def _run_cmd(args: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=20)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 127, "", "not found"


def _parse_semver(text: str) -> tuple[int, int, int] | None:
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)


def check_prerequisites() -> dict[str, dict[str, Any]]:
    py = sys.version_info[:3]
    node_bin = find_node_binary()
    npm_bin = find_npm_binary(node_bin)
    ff_bin, fp_bin = find_ffmpeg_binaries()

    node_rc, node_out, _ = _run_cmd([str(node_bin), "--version"]) if node_bin else (127, "", "")
    node_ver = _parse_semver(node_out) if node_rc == 0 else None
    npm_rc, npm_out, _ = _run_cmd([str(npm_bin), "--version"]) if npm_bin else (127, "", "")
    git_rc, git_out, _ = _run_cmd(["git", "--version"])
    uv_rc, uv_out, _ = _run_cmd(["uv", "--version"])
    ff_rc, ff_out, _ = _run_cmd([str(ff_bin), "-version"]) if ff_bin else (127, "", "")
    fp_rc, fp_out, _ = _run_cmd([str(fp_bin), "-version"]) if fp_bin else (127, "", "")

    try:
        pw_ver: str | None = importlib.metadata.version("playwright")
    except Exception:
        pw_ver = None

    return {
        "python": {"version": f"{py[0]}.{py[1]}.{py[2]}", "ok": py[:2] >= REQUIRED_PYTHON_MIN},
        "node": {
            "version": node_out or None,
            "ok": bool(node_ver and node_ver[:2] >= REQUIRED_NODE_MIN),
        },
        "npm": {"version": npm_out or None, "ok": npm_rc == 0},
        "git": {"version": git_out or None, "ok": git_rc == 0},
        "uv": {"version": uv_out or None, "ok": uv_rc == 0},
        "playwright": {"version": pw_ver, "ok": bool(pw_ver)},
        "ffmpeg": {"version": ff_out.splitlines()[0] if ff_rc == 0 and ff_out else None, "ok": ff_rc == 0},
        "ffprobe": {"version": fp_out.splitlines()[0] if fp_rc == 0 and fp_out else None, "ok": fp_rc == 0},
    }


def sparse_checkout_audio_studio(install_root: Path) -> Path:
    """Clean read-only sparse checkout of HeyPuter/everything src/audio-studio + dev/puter-localhost.mjs."""
    target = install_root / "upstream" / "everything"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not (target / ".git").exists():
        rc, _, err = _run_cmd([
            "git",
            "clone",
            "--filter=blob:none",
            "--no-checkout",
            "https://github.com/HeyPuter/everything.git",
            str(target),
        ])
        if rc != 0:
            raise RuntimeError(f"Sparse clone of HeyPuter/everything failed: {err}")
        _run_cmd(["git", "-C", str(target), "sparse-checkout", "init", "--cone"])
        _run_cmd(["git", "-C", str(target), "sparse-checkout", "set", "src/audio-studio", "dev"])
        rc, _, err = _run_cmd(["git", "-C", str(target), "checkout"])
        if rc != 0:
            raise RuntimeError(f"Sparse checkout failed: {err}")
    return target / "src" / "audio-studio"


def run_discovery(settings: AppSettings, *, write_local_report: bool = True) -> dict[str, Any]:
    plat = detect_host_platform(settings.platform)
    prereqs = check_prerequisites()
    integrity = verify_upstream_integrity(
        settings.audio_studio_path, settings.upstream_manifest_path
    )

    pkg_meta: dict[str, Any] = {}
    if settings.audio_studio_path and (settings.audio_studio_path / "package.json").is_file():
        pkg = json.loads((settings.audio_studio_path / "package.json").read_text(encoding="utf-8"))
        pkg_meta = {
            "name": pkg.get("name"),
            "version": pkg.get("version"),
            "license": pkg.get("license"),
            "engines": pkg.get("engines"),
            "node_modules_present": (settings.audio_studio_path / "node_modules").is_dir(),
        }

    report = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "platform": {
            "os": plat.os_name,
            "os_version": plat.os_version,
            "architecture": plat.architecture,
            "display_available": plat.display_available,
        },
        "prerequisites": prereqs,
        "upstream": {
            **pkg_meta,
            "integrity": integrity.model_dump(),
        },
    }

    if write_local_report:
        local_payload = {
            **report,
            "note": "Local machine environment report (GITIGNORED - never commit)",
            "local_paths": {
                "install_root": str(settings.install_root),
                "audio_studio_path": str(settings.audio_studio_path) if settings.audio_studio_path else None,
            },
        }
        out_path = settings.install_root / "reports" / "audio_studio_environment.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(local_payload, indent=2) + "\n", encoding="utf-8")

    return report
