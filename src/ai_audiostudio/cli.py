"""Cross-platform management CLI (`ai-audiostudio`) for discovery, install, start/stop, diagnostics, drift checks, client config, update, and uninstall."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from ai_audiostudio import __version__
from ai_audiostudio.audio.audition_export import convert_session_to_audition
from ai_audiostudio.audiostudio.capabilities import CapabilityMatrix
from ai_audiostudio.audiostudio.command_broker import StudioRuntime
from ai_audiostudio.audiostudio.discovery import (
    check_prerequisites,
    run_discovery,
    sparse_checkout_audio_studio,
)
from ai_audiostudio.audiostudio.drift_detector import check_upstream_drift
from ai_audiostudio.audiostudio.integrity import verify_upstream_integrity
from ai_audiostudio.platform_paths import (
    PlatformName,
    antigravity_plugin_source_dir,
    client_config_path,
    default_install_root,
    detect_host_platform,
    find_npm_binary,
    venv_executable,
)
from ai_audiostudio.settings import AppSettings, load_settings, write_local_settings


def _toml_quote(value: str) -> str:
    return json.dumps(value)


def _format_codex_toml(server_entry: dict[str, Any]) -> str:
    lines = [
        "[mcp_servers.audio-studio]",
        f"command = {_toml_quote(str(server_entry['command']))}",
        "args = [" + ", ".join(_toml_quote(str(a)) for a in server_entry.get("args", [])) + "]",
    ]
    env_block = server_entry.get("env") or {}
    if env_block:
        env_pairs = ", ".join(f"{k} = {_toml_quote(str(v))}" for k, v in env_block.items())
        lines.append(f"env = {{ {env_pairs} }}")
    return "\n".join(lines) + "\n"


def _upsert_codex_toml(existing_text: str, section_toml: str) -> str:
    pattern = re.compile(
        r"(?ms)^\[mcp_servers\.audio-studio\]\s*\n.*?(?=^\[|\Z)"
    )
    if pattern.search(existing_text):
        return pattern.sub(section_toml.rstrip() + "\n", existing_text, count=1)
    sep = "\n" if existing_text and not existing_text.endswith("\n") else ""
    gap = "\n" if existing_text.strip() else ""
    return f"{existing_text}{sep}{gap}{section_toml}"


def generate_client_config(
    client: str,
    *,
    install_root: Path,
    audio_studio_path: Path | None,
    os_name: PlatformName | None = None,
    http_port: int = 8765,
    use_uvx: bool = False,
) -> dict[str, Any]:
    """Generate OS-aware, paths-with-spaces-safe MCP client configuration snippet."""
    target_os = os_name or detect_host_platform().os_name
    mcp_exe = venv_executable(install_root, "ai-audiostudio-mcp", os_name=target_os)

    profile_map = {
        "claude_desktop": "claude_desktop",
        "claude_code": "claude_desktop",
        "codex": "cursor_vscode",
        "cursor": "cursor_vscode",
        "vscode": "cursor_vscode",
        "antigravity": "python_agent",
        "python_agent": "python_agent",
        "generic_mcp": "generic_mcp",
        "chatgpt_remote": "chatgpt_remote",
    }
    profile = profile_map.get(client, "generic_mcp")

    if client == "chatgpt_remote":
        return {
            "client": "chatgpt_remote",
            "transport": "streamable_http",
            "local_bind_url": f"http://127.0.0.1:{http_port}/mcp",
            "auth": "Bearer <stored-in-os-keyring: http_bearer_chatgpt_remote>",
            "profile": "chatgpt_remote",
            "notes": [
                "Streamable HTTP is disabled by default; start with: ai-audiostudio-mcp --transport streamable-http --enable-http --profile chatgpt_remote",
                "Terminate TLS via an authenticated tunnel (Cloudflare Tunnel or Tailscale Funnel); never expose raw HTTP or Chromium CDP.",
                "Requires a ChatGPT plan/workspace that supports Custom Remote MCP connectors.",
            ],
        }

    env_block: dict[str, str] = {}
    if not use_uvx:
        env_block["AI_AUDIOSTUDIO_HOME"] = str(install_root)
    if audio_studio_path:
        env_block["AUDIO_STUDIO_PATH"] = str(audio_studio_path)

    if use_uvx:
        command = "uvx"
        args = [
            "ai-audiostudio-mcp",
            "--transport",
            "stdio",
            "--profile",
            profile,
        ]
    else:
        command = str(mcp_exe)
        args = [
            "--transport",
            "stdio",
            "--profile",
            profile,
            "--install-root",
            str(install_root),
        ]

    server_entry: dict[str, Any] = {
        "command": command,
        "args": args,
    }
    if env_block:
        server_entry["env"] = env_block

    if client == "codex":
        return {
            "format": "toml",
            "mcp_servers": {
                "audio-studio": server_entry,
            },
            "toml": _format_codex_toml(server_entry),
        }

    if client == "vscode":
        return {
            "servers": {
                "audio-studio": {
                    "type": "stdio",
                    **server_entry,
                }
            }
        }

    return {
        "mcpServers": {
            "audio-studio": server_entry,
        }
    }


def _cmd_discover(args: argparse.Namespace) -> int:
    install_root = Path(args.install_root).expanduser().resolve() if args.install_root else default_install_root()
    settings = load_settings(install_root=install_root, audio_studio_path=args.audio_studio_path)
    if args.platform != "auto":
        settings.platform = args.platform
    if args.sparse_checkout:
        settings.audio_studio_path = sparse_checkout_audio_studio(settings.install_root)
    report = run_discovery(settings, write_local_report=True)
    print(json.dumps(report, indent=2))
    return 0 if report["upstream"].get("integrity", {}).get("source_tree_clean", False) else 1


def normalize_audio_studio_input(raw: str) -> Path:
    """Strip surrounding quotes and auto-resolve HeyPuter/everything root to src/audio-studio."""
    cleaned = raw.strip().strip('"').strip("'")
    candidate = Path(cleaned).expanduser().resolve()
    nested = candidate / "src" / "audio-studio"
    if not (candidate / "package.json").is_file() and (nested / "package.json").is_file():
        return nested
    return candidate


def _ensure_npm_deps_and_chromium(as_path: Path, *, install_chromium: bool = False) -> None:
    if not (as_path / "node_modules").is_dir():
        npm_bin = find_npm_binary()
        if not npm_bin:
            raise RuntimeError("npm binary not found to install Audio Studio dependencies.")
        print("Installing Audio Studio npm dependencies (node_modules missing)...")
        proc = subprocess.run([str(npm_bin), "ci"], cwd=str(as_path), stdin=subprocess.DEVNULL, check=False)
        if proc.returncode != 0:
            subprocess.run([str(npm_bin), "install", "--no-save"], cwd=str(as_path), stdin=subprocess.DEVNULL, check=True)
    if install_chromium:
        print("Installing Playwright Chromium runtime...")
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], stdin=subprocess.DEVNULL, check=True)


def _cmd_install(args: argparse.Namespace) -> int:
    detected = detect_host_platform(args.platform)
    install_root_default = Path(args.install_root).expanduser().resolve() if args.install_root else default_install_root()

    if not args.non_interactive:
        print(f"Detected platform: {detected.os_name} ({detected.architecture}), display_available={detected.display_available}")
        entered_root = input(f"Install root [<INSTALL_ROOT>] ({install_root_default}): ").strip().strip('"').strip("'")
        install_root = Path(entered_root).expanduser().resolve() if entered_root else install_root_default
    else:
        install_root = install_root_default

    normalized_arg = normalize_audio_studio_input(args.audio_studio_path) if args.audio_studio_path else None
    existing = load_settings(install_root=install_root, audio_studio_path=normalized_arg)
    as_path = existing.audio_studio_path
    if args.sparse_checkout:
        as_path = sparse_checkout_audio_studio(install_root)
    elif not as_path and not args.non_interactive:
        entered_as = input("Path to existing local HeyPuter/everything/src/audio-studio (leave blank to sparse-clone): ").strip()
        if entered_as:
            as_path = normalize_audio_studio_input(entered_as)
        else:
            as_path = sparse_checkout_audio_studio(install_root)

    if not as_path or not (as_path / "package.json").is_file():
        print("ERROR: Valid <AUDIO_STUDIO_PATH> containing package.json is required.", file=sys.stderr)
        return 2

    # Verify prerequisites
    prereqs = check_prerequisites()
    if not prereqs["node"]["ok"]:
        print(f"ERROR: Node.js >= 22.12 is required (found: {prereqs['node']['version']}).", file=sys.stderr)
        return 2
    if not prereqs["python"]["ok"]:
        print(f"ERROR: Python >= 3.12 is required (found: {prereqs['python']['version']}).", file=sys.stderr)
        return 2

    try:
        _ensure_npm_deps_and_chromium(as_path, install_chromium=bool(getattr(args, "install_chromium", False)))
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    settings = AppSettings(
        platform=detected.os_name,
        install_root=install_root,
        audio_studio_path=as_path,
        local_only=True,
        browser_mode="headless" if args.headless else "headed",
        block_external_egress=True,
    )
    settings.ensure_runtime_dirs()
    cfg_file = write_local_settings(settings, also_update_user_default=True)

    # Ensure local auth token exists in OS keyring / restricted fallback
    runtime = StudioRuntime(settings)
    try:
        _, backend = runtime.secrets.ensure_token("http_bearer_chatgpt_remote")
        integrity = verify_upstream_integrity(settings.audio_studio_path, settings.upstream_manifest_path)
    finally:
        runtime.db.close()

    print(
        json.dumps(
            {
                "installed": True,
                "version": __version__,
                "platform": detected.os_name,
                "browser_mode": settings.browser_mode,
                "local_only": settings.local_only,
                "settings_file": cfg_file.name,
                "secret_backend": backend,
                "upstream_source_tree_clean": integrity.source_tree_clean,
                "upstream_commit": integrity.repo_head_sha,
            },
            indent=2,
        )
    )
    return 0 if integrity.source_tree_clean else 1


def _cmd_configure_client(args: argparse.Namespace) -> int:
    normalized_as = normalize_audio_studio_input(args.audio_studio_path) if args.audio_studio_path else None
    settings = load_settings(install_root=args.install_root, audio_studio_path=normalized_as)
    target_os: PlatformName | None = None if args.platform == "auto" else args.platform

    has_valid_as = bool(settings.audio_studio_path and (settings.audio_studio_path / "package.json").is_file())
    if args.write and not has_valid_as:
        non_interactive = bool(getattr(args, "non_interactive", False))
        if not non_interactive and sys.stdin.isatty():
            print("Local HeyPuter Audio Studio (<AUDIO_STUDIO_PATH>) is not configured yet.")
            entered_as = input(
                "Path to existing local HeyPuter/everything/src/audio-studio (press Enter to sparse-clone automatically): "
            ).strip()
            if entered_as:
                as_path = normalize_audio_studio_input(entered_as)
            else:
                as_path = sparse_checkout_audio_studio(settings.install_root)
            if not (as_path / "package.json").is_file():
                print(
                    f"ERROR: Valid <AUDIO_STUDIO_PATH> containing package.json not found at '{as_path}'.",
                    file=sys.stderr,
                )
                return 2
            try:
                _ensure_npm_deps_and_chromium(as_path, install_chromium=True)
            except RuntimeError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 2
            settings.audio_studio_path = as_path
            settings.ensure_runtime_dirs()
            write_local_settings(settings, also_update_user_default=True)
        else:
            print(
                "WARNING: <AUDIO_STUDIO_PATH> is not configured yet. Before launching Audio Studio from your MCP client, run:\n"
                "  uvx --from ai-audiostudio-mcp ai-audiostudio setup --sparse-checkout --install-chromium\n"
                "  (or pass --audio-studio-path <path-to-HeyPuter/everything/src/audio-studio>)",
                file=sys.stderr,
            )

    snippet = generate_client_config(
        args.client,
        install_root=settings.install_root,
        audio_studio_path=settings.audio_studio_path,
        os_name=target_os,
        http_port=settings.http_port,
        use_uvx=args.uvx,
    )
    if args.write:
        out_path = Path(args.output) if args.output else client_config_path(args.client, os_name=target_os, install_root=settings.install_root)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if args.client == "codex":
            existing_toml = out_path.read_text(encoding="utf-8") if out_path.is_file() else ""
            updated_toml = _upsert_codex_toml(existing_toml, str(snippet["toml"]))
            out_path.write_text(updated_toml, encoding="utf-8")
            print(f"Wrote MCP configuration for {args.client} to: {out_path}")
            return 0
        if args.client == "antigravity":
            template_dir = antigravity_plugin_source_dir()
            if template_dir.is_dir():
                for item in template_dir.iterdir():
                    if item.name == "mcp_config.json":
                        continue
                    dest = out_path.parent / item.name
                    if item.is_dir():
                        shutil.copytree(item, dest, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, dest)
        existing: dict[str, Any] = {}
        if out_path.is_file():
            try:
                existing = json.loads(out_path.read_text(encoding="utf-8"))
            except Exception:
                existing = {}
        if "mcpServers" in snippet:
            existing.setdefault("mcpServers", {}).update(snippet["mcpServers"])
        elif "servers" in snippet:
            existing.setdefault("servers", {}).update(snippet["servers"])
        else:
            existing = snippet
        out_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote MCP configuration for {args.client} to: {out_path}")
    else:
        if args.client == "codex":
            print(snippet["toml"], end="")
        else:
            print(json.dumps(snippet, indent=2))
    return 0


def _cmd_diagnose(args: argparse.Namespace) -> int:
    settings = load_settings(
        install_root=args.install_root,
        audio_studio_path=args.audio_studio_path,
        browser_mode="headless" if args.headless else None,
    )
    runtime = StudioRuntime(settings)

    async def _run() -> dict[str, Any]:
        try:
            if args.launch_browser:
                await runtime.browser.launch(headless=args.headless)
            return await runtime.session_ops.run_diagnostics(include_drift=args.launch_browser)
        finally:
            await runtime.shutdown(stop_server=args.stop_server)

    res = asyncio.run(_run())
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def _cmd_check_drift(args: argparse.Namespace) -> int:
    settings = load_settings(
        install_root=args.install_root,
        audio_studio_path=args.audio_studio_path,
        browser_mode="headless" if args.headless else "headed",
    )
    runtime = StudioRuntime(settings)

    async def _run() -> dict[str, Any]:
        try:
            await runtime.browser.launch(headless=args.headless)
            caps = CapabilityMatrix(settings.capabilities_path)
            return await check_upstream_drift(runtime.browser, caps, raise_on_drift=False)
        finally:
            await runtime.shutdown(stop_server=True)

    res = asyncio.run(_run())
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


def _cmd_start(args: argparse.Namespace) -> int:
    settings = load_settings(
        install_root=args.install_root,
        audio_studio_path=args.audio_studio_path,
        browser_mode="headless" if args.headless else "headed",
    )
    runtime = StudioRuntime(settings)
    srv = runtime.supervisor.ensure_running(verify_integrity=True)
    print(json.dumps({"started": True, "server": srv, "browser_mode": settings.browser_mode}, indent=2))
    if args.keep_alive:
        print("Local Audio Studio server running on 127.0.0.1. Press Ctrl+C to stop.")
        try:
            while True:
                asyncio.run(asyncio.sleep(1))
        except KeyboardInterrupt:
            runtime.supervisor.stop()
    return 0


def _cmd_stop(args: argparse.Namespace) -> int:
    settings = load_settings(install_root=args.install_root)
    print(json.dumps({"message": "No persistent daemon registered; stop any active ai-audiostudio-mcp process or Vite terminal cleanly.", "url": settings.audio_studio_url}, indent=2))
    return 0


def _cmd_update(args: argparse.Namespace) -> int:
    settings = load_settings(install_root=args.install_root, audio_studio_path=args.audio_studio_path)
    integrity = verify_upstream_integrity(settings.audio_studio_path, settings.upstream_manifest_path)
    managed_upstream = settings.install_root / "upstream" / "everything"
    is_managed = bool(
        settings.audio_studio_path
        and managed_upstream.is_dir()
        and str(settings.audio_studio_path.resolve()).startswith(str(managed_upstream.resolve()))
    )
    print(
        json.dumps(
            {
                "version": __version__,
                "managed_upstream_clone": is_managed,
                "upstream_commit": integrity.repo_head_sha,
                "pinned_commit": integrity.expected_commit_sha,
                "commit_matches_pin": integrity.commit_matches,
                "next_steps": [
                    "External Audio Studio checkouts are NEVER mutated automatically.",
                    "After pulling upstream changes yourself, run: ai-audiostudio check-drift",
                ],
            },
            indent=2,
        )
    )
    return 0


def _cmd_allow_dir(args: argparse.Namespace) -> int:
    """Add, remove, or list read-only external audio folders allowed for MCP input tools."""
    settings = load_settings(install_root=args.install_root)
    if args.list or not args.directory:
        print(json.dumps({"allowed_media_dirs": [str(p) for p in settings.allowed_media_dirs]}, indent=2))
        return 0

    target = Path(args.directory.strip().strip('"').strip("'")).expanduser().resolve()
    current = list(settings.allowed_media_dirs)
    if args.remove:
        updated = [p for p in current if p != target]
    else:
        if not target.is_dir():
            print(f"ERROR: Directory does not exist: {target}", file=sys.stderr)
            return 2
        updated = current if target in current else [*current, target]

    settings.allowed_media_dirs = updated
    write_local_settings(settings, also_update_user_default=True)
    print(
        json.dumps(
            {
                "action": "removed" if args.remove else "added",
                "directory": str(target),
                "allowed_media_dirs": [str(p) for p in settings.allowed_media_dirs],
                "note": "Reload/restart your MCP client if it is already running to pick up the updated media folder allowlist.",
            },
            indent=2,
        )
    )
    return 0


def _cmd_export_audition(args: argparse.Namespace) -> int:
    """Convert an Audio Studio multitrack session (.zip, .asesx, or folder) into an Adobe Audition .sesx package."""
    inp = Path(args.input_path.strip().strip('"').strip("'")).expanduser().resolve()
    out_dir = Path(args.output_dir.strip().strip('"').strip("'")).expanduser().resolve() if args.output_dir else None
    media_dir = Path(args.media_dir.strip().strip('"').strip("'")).expanduser().resolve() if args.media_dir else None
    res = convert_session_to_audition(
        inp,
        output_dir=out_dir,
        session_name=args.name,
        media_dir=media_dir,
        make_zip=not args.no_zip,
        make_fcp7=not args.no_fcp7,
        make_csv=not args.no_csv,
        overwrite=args.overwrite,
    )
    clean_res = {k: v for k, v in res.items() if not k.startswith("_")}
    print(json.dumps(clean_res, indent=2))
    return 0


def _cmd_uninstall(args: argparse.Namespace) -> int:
    """Remove local runtime caches/venv while strictly preserving user audio, projects, exports, backups, and external Audio Studio."""
    settings = load_settings(install_root=args.install_root)
    preserved = ["projects/", "exports/", "backups/", "external <AUDIO_STUDIO_PATH>"]
    removable = [settings.browser_profile_dir, settings.temp_dir, settings.logs_dir]
    if args.remove_venv:
        removable.append(settings.install_root / ".venv")

    removed: list[str] = []
    if args.yes:
        for target in removable:
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
                removed.append(target.name)
    print(
        json.dumps(
            {
                "dry_run": not args.yes,
                "removed": removed,
                "preserved_untouched": preserved,
                "note": "Pass --yes to remove browser-profile/temp/logs (and --remove-venv to remove .venv). User audio, projects, exports, backups, and external Audio Studio are NEVER deleted.",
            },
            indent=2,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-audiostudio", description="Manage HeyPuter Audio Studio Multi-Agent MCP.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_disc = sub.add_parser("discover", help="Inspect platform, prerequisites, and local Audio Studio checkout")
    p_disc.add_argument("--install-root", default=None)
    p_disc.add_argument("--audio-studio-path", default=None)
    p_disc.add_argument("--platform", choices=["auto", "windows", "macos", "linux"], default="auto")
    p_disc.add_argument("--sparse-checkout", action="store_true")
    p_disc.set_defaults(func=_cmd_discover)

    for cmd_name in ("install", "init", "setup"):
        p_inst = sub.add_parser(cmd_name, help="Configure local <INSTALL_ROOT>, <AUDIO_STUDIO_PATH>, and runtime dirs")
        p_inst.add_argument("--install-root", default=None)
        p_inst.add_argument("--audio-studio-path", default=None)
        p_inst.add_argument("--platform", choices=["auto", "windows", "macos", "linux"], default="auto")
        p_inst.add_argument("--sparse-checkout", action="store_true")
        p_inst.add_argument("--install-chromium", action="store_true", help="Install Playwright Chromium binary")
        p_inst.add_argument("--headless", action="store_true")
        p_inst.add_argument("--non-interactive", action="store_true")
        p_inst.set_defaults(func=_cmd_install)

    p_cfg = sub.add_parser("configure-client", help="Generate OS-aware MCP configuration for supported clients")
    p_cfg.add_argument(
        "client",
        choices=[
            "claude_desktop",
            "claude_code",
            "codex",
            "cursor",
            "vscode",
            "antigravity",
            "python_agent",
            "generic_mcp",
            "chatgpt_remote",
        ],
    )
    p_cfg.add_argument("--install-root", default=None)
    p_cfg.add_argument("--audio-studio-path", default=None)
    p_cfg.add_argument("--platform", choices=["auto", "windows", "macos", "linux"], default="auto")
    p_cfg.add_argument("--uvx", action="store_true", help="Emit portable uvx launch config (PyPI install, no git clone required)")
    p_cfg.add_argument("--write", action="store_true")
    p_cfg.add_argument("--output", default=None)
    p_cfg.add_argument("--non-interactive", action="store_true", help="Skip interactive setup prompt if AUDIO_STUDIO_PATH is unset")
    p_cfg.set_defaults(func=_cmd_configure_client)

    p_diag = sub.add_parser("diagnose", help="Run platform, upstream-integrity, server, and optional browser diagnostics")
    p_diag.add_argument("--install-root", default=None)
    p_diag.add_argument("--audio-studio-path", default=None)
    p_diag.add_argument("--launch-browser", action="store_true")
    p_diag.add_argument("--headless", action="store_true")
    p_diag.add_argument("--stop-server", action="store_true")
    p_diag.set_defaults(func=_cmd_diagnose)

    p_drift = sub.add_parser("check-drift", help="Verify live Audio Studio UI selectors and APIs match pinned commit")
    p_drift.add_argument("--install-root", default=None)
    p_drift.add_argument("--audio-studio-path", default=None)
    p_drift.add_argument("--headless", action="store_true")
    p_drift.set_defaults(func=_cmd_check_drift)

    p_start = sub.add_parser("start", help="Start unmodified local Audio Studio Vite server on 127.0.0.1")
    p_start.add_argument("--install-root", default=None)
    p_start.add_argument("--audio-studio-path", default=None)
    p_start.add_argument("--headless", action="store_true")
    p_start.add_argument("--keep-alive", action="store_true")
    p_start.set_defaults(func=_cmd_start)

    p_stop = sub.add_parser("stop", help="Stop managed local Audio Studio services")
    p_stop.add_argument("--install-root", default=None)
    p_stop.set_defaults(func=_cmd_stop)

    p_upd = sub.add_parser("update", help="Check upstream commit alignment and guided update workflow")
    p_upd.add_argument("--install-root", default=None)
    p_upd.add_argument("--audio-studio-path", default=None)
    p_upd.set_defaults(func=_cmd_update)

    p_allow = sub.add_parser("allow-dir", help="Add, remove, or list external read-only audio folders allowed by MCP")
    p_allow.add_argument("directory", nargs="?", default=None, help="Directory containing your audio files (e.g. podcast project folder)")
    p_allow.add_argument("--install-root", default=None)
    p_allow.add_argument("--remove", action="store_true", help="Remove the directory from allowed_media_dirs")
    p_allow.add_argument("--list", action="store_true", help="List currently allowed external media directories")
    p_allow.set_defaults(func=_cmd_allow_dir)

    p_aud = sub.add_parser(
        "export-audition",
        help="Convert an Audio Studio multitrack session (.zip/.asesx) to a portable Adobe Audition (.sesx v1.9) package",
    )
    p_aud.add_argument("input_path", help="Path to Audio Studio .zip archive, .asesx file, or extracted session folder")
    p_aud.add_argument("-o", "--output-dir", default=None, help="Output folder (defaults to <input>_Adobe_Audition)")
    p_aud.add_argument("--name", default=None, help="Custom base filename for .sesx, FCP7 XML, and Markers CSV")
    p_aud.add_argument("--media-dir", default=None, help="Optional audio media directory for standalone .asesx files")
    p_aud.add_argument("--no-zip", action="store_true", help="Skip creating the portable .zip archive")
    p_aud.add_argument("--no-fcp7", action="store_true", help="Skip generating the backup Final Cut Pro 7 XML")
    p_aud.add_argument("--no-csv", action="store_true", help="Skip generating the Adobe Audition Markers CSV")
    p_aud.add_argument("--overwrite", action="store_true", help="Allow overwriting an existing non-empty output folder")
    p_aud.set_defaults(func=_cmd_export_audition)

    p_un = sub.add_parser("uninstall", help="Clean browser-profile/temp/logs while preserving all user audio and projects")
    p_un.add_argument("--install-root", default=None)
    p_un.add_argument("--remove-venv", action="store_true")
    p_un.add_argument("--yes", action="store_true")
    p_un.set_defaults(func=_cmd_uninstall)

    parsed = parser.parse_args(argv)
    return int(parsed.func(parsed))


if __name__ == "__main__":
    raise SystemExit(main())
