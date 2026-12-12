#!/usr/bin/env python3
"""Cross-platform Phase 1 discovery and upstream-integrity verification CLI.

Zero hardcoded machine paths. Supports paths with spaces on Windows, macOS, and Linux.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REQUIRED_NODE_MIN = (22, 12)
REQUIRED_PYTHON_MIN = (3, 12)
BINARY_EXTENSIONS = {".png", ".ico", ".wasm", ".jpg", ".jpeg", ".gif", ".webp", ".woff", ".woff2", ".ttf", ".zip", ".wav", ".mp3", ".flac"}


def detect_platform() -> dict:
    sys_name = platform.system().lower()
    os_id = "windows" if sys_name == "windows" else "macos" if sys_name == "darwin" else "linux"
    arch = platform.machine().lower()
    if os_id == "windows" or os_id == "macos":
        display_ok = True
    else:
        display_ok = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return {
        "os": os_id,
        "os_version": platform.platform(),
        "architecture": arch,
        "display_available": display_ok,
    }


def run_cmd(args: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except FileNotFoundError:
        return 127, "", "not found"


def parse_semver(text: str) -> tuple[int, int, int] | None:
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)


def find_node_executable() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    # Check fnm default installation on Windows/macOS/Linux without hardcoding user paths
    fnm_candidates: list[Path] = []
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            fnm_candidates.append(Path(appdata) / "fnm" / "node-versions")
    else:
        home = Path.home()
        fnm_candidates.extend([
            home / ".local" / "share" / "fnm" / "node-versions",
            home / "Library" / "Application Support" / "fnm" / "node-versions",
        ])
    for root in fnm_candidates:
        if not root.is_dir():
            continue
        for version_dir in sorted(root.iterdir(), reverse=True):
            exe = version_dir / "installation" / ("node.exe" if os.name == "nt" else "bin/node")
            if exe.is_file():
                return str(exe)
    return None


def check_prerequisites() -> dict:
    py_ver = sys.version_info[:3]
    node_exe = find_node_executable()
    node_rc, node_out, _ = run_cmd([node_exe, "--version"]) if node_exe else (127, "", "")
    node_parsed = parse_semver(node_out) if node_rc == 0 else None

    npm_cmd = shutil.which("npm")
    if not npm_cmd and node_exe:
        sibling = Path(node_exe).parent / ("npm.cmd" if os.name == "nt" else "npm")
        if sibling.is_file():
            npm_cmd = str(sibling)
    npm_rc, npm_out, _ = run_cmd([npm_cmd, "--version"]) if npm_cmd else (127, "", "")

    git_rc, git_out, _ = run_cmd(["git", "--version"])
    uv_rc, uv_out, _ = run_cmd(["uv", "--version"])
    ff_rc, ff_out, _ = run_cmd(["ffmpeg", "-version"])
    fp_rc, fp_out, _ = run_cmd(["ffprobe", "-version"])

    pw_version = None
    try:
        import importlib.metadata
        pw_version = importlib.metadata.version("playwright")
    except Exception:
        pw_version = None

    return {
        "python": {
            "version": f"{py_ver[0]}.{py_ver[1]}.{py_ver[2]}",
            "ok": py_ver[:2] >= REQUIRED_PYTHON_MIN,
        },
        "node": {
            "version": node_out or None,
            "ok": bool(node_parsed and node_parsed[:2] >= REQUIRED_NODE_MIN),
        },
        "npm": {"version": npm_out or None, "ok": npm_rc == 0},
        "git": {"version": git_out or None, "ok": git_rc == 0},
        "uv": {"version": uv_out or None, "ok": uv_rc == 0},
        "playwright": {"version": pw_version, "ok": bool(pw_version)},
        "ffmpeg": {"version": ff_out.splitlines()[0] if ff_rc == 0 and ff_out else None, "ok": ff_rc == 0},
        "ffprobe": {"version": fp_out.splitlines()[0] if fp_rc == 0 and fp_out else None, "ok": fp_rc == 0},
    }


def sha256_normalized(path: Path) -> str:
    data = path.read_bytes()
    if path.suffix.lower() not in BINARY_EXTENSIONS and b"\x00" not in data[:8192]:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def inspect_upstream(audio_studio_path: Path, manifest_path: Path | None) -> dict:
    if not audio_studio_path.is_dir():
        return {"ok": False, "error": "Configured <AUDIO_STUDIO_PATH> directory does not exist."}
    pkg_file = audio_studio_path / "package.json"
    if not pkg_file.is_file():
        return {"ok": False, "error": "Missing package.json inside <AUDIO_STUDIO_PATH>."}

    pkg = json.loads(pkg_file.read_text(encoding="utf-8"))
    rc_top, top_out, _ = run_cmd(["git", "-C", str(audio_studio_path), "rev-parse", "--show-toplevel"])
    repo_root = Path(top_out) if rc_top == 0 and top_out else None

    git_info: dict = {"is_git_repo": repo_root is not None}
    if repo_root is not None:
        _, remote_out, _ = run_cmd(["git", "-C", str(repo_root), "remote", "get-url", "origin"])
        _, branch_out, _ = run_cmd(["git", "-C", str(repo_root), "rev-parse", "--abbrev-ref", "HEAD"])
        _, sha_out, _ = run_cmd(["git", "-C", str(repo_root), "rev-parse", "HEAD"])
        _, as_sha_out, _ = run_cmd(["git", "-C", str(repo_root), "log", "-1", "--format=%H", "--", "src/audio-studio"])
        _, status_out, _ = run_cmd(["git", "-C", str(repo_root), "status", "--porcelain"])
        status_lines = [line for line in status_out.splitlines() if line.strip()]
        git_info.update({
            "remote": remote_out,
            "branch": branch_out,
            "repo_head_sha": sha_out,
            "audio_studio_last_commit_sha": as_sha_out,
            "git_status_clean": len(status_lines) == 0,
            "git_status_porcelain": status_lines,
        })

    manifest_check: dict = {"checked": False}
    if manifest_path and manifest_path.is_file() and repo_root is not None:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        mismatches: list[str] = []
        missing: list[str] = []
        for rel, expected_hash in manifest.get("files", {}).items():
            target = repo_root / Path(rel)
            if not target.is_file():
                missing.append(rel)
                continue
            actual = sha256_normalized(target)
            if actual != expected_hash:
                mismatches.append(rel)
        manifest_check = {
            "checked": True,
            "expected_commit_sha": manifest.get("upstream_repo_commit_sha"),
            "commit_matches": git_info.get("repo_head_sha") == manifest.get("upstream_repo_commit_sha"),
            "tracked_files_checked": len(manifest.get("files", {})),
            "missing_files": missing,
            "mismatched_files": mismatches,
            "all_hashes_match": len(missing) == 0 and len(mismatches) == 0,
        }

    return {
        "ok": True,
        "package_name": pkg.get("name"),
        "package_version": pkg.get("version"),
        "license": pkg.get("license"),
        "engines": pkg.get("engines"),
        "node_modules_present": (audio_studio_path / "node_modules").is_dir(),
        "vite_config_present": (audio_studio_path / "vite.config.js").is_file(),
        "git": git_info,
        "manifest_verification": manifest_check,
    }


def sparse_checkout_upstream(install_root: Path) -> Path:
    """Optional read-only sparse checkout for users who do not already have HeyPuter/everything cloned."""
    target = install_root / "upstream" / "everything"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not (target / ".git").exists():
        rc, _, err = run_cmd([
            "git", "clone", "--filter=blob:none", "--no-checkout",
            "https://github.com/HeyPuter/everything.git", str(target),
        ])
        if rc != 0:
            raise RuntimeError(f"Sparse clone failed: {err}")
        run_cmd(["git", "-C", str(target), "sparse-checkout", "init", "--cone"])
        run_cmd(["git", "-C", str(target), "sparse-checkout", "set", "src/audio-studio", "dev"])
        rc, _, err = run_cmd(["git", "-C", str(target), "checkout"])
        if rc != 0:
            raise RuntimeError(f"Sparse checkout failed: {err}")
    return target / "src" / "audio-studio"


def load_local_settings_hint(install_root: Path) -> dict[str, str]:
    settings_file = install_root / "config" / "settings.yaml"
    hints: dict[str, str] = {}
    if not settings_file.is_file():
        return hints
    for line in settings_file.read_text(encoding="utf-8").splitlines():
        m = re.match(r'^\s*(install_root|audio_studio_path)\s*:\s*["\']?(.+?)["\']?\s*$', line)
        if m:
            hints[m.group(1)] = m.group(2).replace("\\\\", "\\")
    return hints


def main() -> int:
    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Discover host environment and audit local unmodified HeyPuter Audio Studio.")
    parser.add_argument("--install-root", default=os.environ.get("AI_AUDIOSTUDIO_HOME", ""))
    parser.add_argument("--audio-studio-path", default=os.environ.get("AUDIO_STUDIO_PATH", ""))
    parser.add_argument("--platform", choices=["auto", "windows", "macos", "linux"], default="auto")
    parser.add_argument("--sparse-checkout", action="store_true", help="Optionally sparse-clone src/audio-studio into <INSTALL_ROOT>/upstream/everything")
    parser.add_argument("--non-interactive", action="store_true")
    args = parser.parse_args()

    plat = detect_platform()
    if args.platform != "auto":
        plat["os"] = args.platform

    install_root_str = args.install_root or str(default_root)
    if not args.non_interactive and not args.install_root:
        entered = input(f"Install root [<INSTALL_ROOT>] ({install_root_str}): ").strip()
        if entered:
            install_root_str = entered
    install_root = Path(install_root_str).expanduser().resolve()

    hints = load_local_settings_hint(install_root)
    audio_studio_str = args.audio_studio_path or hints.get("audio_studio_path", "")
    if args.sparse_checkout:
        audio_studio_path = sparse_checkout_upstream(install_root)
    else:
        if not audio_studio_str and not args.non_interactive:
            audio_studio_str = input("Path to existing local HeyPuter/everything/src/audio-studio: ").strip()
        if not audio_studio_str:
            print("ERROR: --audio-studio-path (or AUDIO_STUDIO_PATH or --sparse-checkout) is required.", file=sys.stderr)
            return 2
        audio_studio_path = Path(audio_studio_str).expanduser().resolve()

    prereqs = check_prerequisites()
    manifest_path = install_root / "config" / "upstream_manifest.json"
    upstream = inspect_upstream(audio_studio_path, manifest_path if manifest_path.is_file() else None)

    env_report = {
        "schema_version": "1.0",
        "note": "Local machine environment report (GITIGNORED - never commit)",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "platform": plat,
        "local_paths": {
            "install_root": str(install_root),
            "audio_studio_path": str(audio_studio_path),
        },
        "prerequisites": prereqs,
        "upstream": upstream,
    }

    report_path = install_root / "reports" / "audio_studio_environment.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(env_report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "platform": plat,
        "prerequisites_ok": {k: v["ok"] for k, v in prereqs.items()},
        "upstream_ok": upstream.get("ok"),
        "upstream_version": upstream.get("package_version"),
        "upstream_license": upstream.get("license"),
        "upstream_commit": upstream.get("git", {}).get("repo_head_sha"),
        "git_status_clean": upstream.get("git", {}).get("git_status_clean"),
        "manifest_all_hashes_match": upstream.get("manifest_verification", {}).get("all_hashes_match"),
        "manifest_mismatched_files": upstream.get("manifest_verification", {}).get("mismatched_files"),
        "local_report_written": "reports/audio_studio_environment.json (gitignored)",
    }, indent=2))
    return 0 if upstream.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
