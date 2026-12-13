"""Console entry point `ai-audiostudio-mcp` for stdio and opt-in Streamable HTTP MCP clients."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ai_audiostudio.audiostudio.command_broker import StudioRuntime
from ai_audiostudio.mcp.server import run_http_server, run_stdio_server
from ai_audiostudio.settings import load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ai-audiostudio-mcp",
        description="Run the HeyPuter Audio Studio Multi-Agent MCP Server.",
    )
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--profile", default="generic_mcp", help="Bound client permission profile")
    parser.add_argument("--install-root", default=None, help="Configured <INSTALL_ROOT> directory")
    parser.add_argument("--audio-studio-path", default=None, help="Configured <AUDIO_STUDIO_PATH> directory")
    parser.add_argument("--media-dir", action="append", default=[], help="Additional read-only audio folder to allow (repeatable)")
    parser.add_argument("--headless", action="store_true", help="Opt-in headless Chromium mode (default is headed)")
    parser.add_argument("--enable-http", action="store_true", help="Explicitly opt into Streamable HTTP gateway on 127.0.0.1")
    parser.add_argument("--http-port", type=int, default=None)
    args = parser.parse_args(argv)

    settings = load_settings(
        install_root=args.install_root,
        audio_studio_path=args.audio_studio_path,
        client_profile=args.profile,
        browser_mode="headless" if args.headless else None,
    )
    if args.media_dir:
        merged = list(settings.allowed_media_dirs)
        for m in args.media_dir:
            p = Path(m).expanduser().resolve()
            if p not in merged:
                merged.append(p)
        settings.allowed_media_dirs = merged
    if args.enable_http:
        settings.http_enabled = True
    if args.http_port is not None:
        settings.http_port = args.http_port

    runtime = StudioRuntime(settings, stderr_only_logs=(args.transport == "stdio"))
    try:
        if args.transport == "stdio":
            run_stdio_server(runtime, client_profile=args.profile)
        else:
            run_http_server(runtime, client_profile=args.profile)
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"ai-audiostudio-mcp error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
