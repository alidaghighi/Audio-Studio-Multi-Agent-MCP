"""Shared MCP Server factory supporting stdio (local clients) and opt-in secured Streamable HTTP."""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Any

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ai_audiostudio.audiostudio.command_broker import StudioRuntime
from ai_audiostudio.mcp.prompts import register_prompts
from ai_audiostudio.mcp.resources import register_resources
from ai_audiostudio.mcp.tools.effects_qa_workflows import register_extended_tools
from ai_audiostudio.mcp.tools.session_waveform_multitrack import register_core_tools
from ai_audiostudio.security.auth import (
    validate_host_header,
    validate_origin_header,
    verify_bearer_token,
)


def build_mcp_server(runtime: StudioRuntime, *, client_profile: str | None = None) -> FastMCP:
    profile = client_profile or runtime.settings.client_profile
    mcp = FastMCP(
        name="ai-audiostudio-mcp",
        instructions=(
            "Multi-agent MCP server controlling unmodified local HeyPuter Audio Studio in live headed Chromium "
            "(by default) on 127.0.0.1 with strict source-file protection, exclusive per-session write locks, "
            "and independent FFmpeg/Python QA validation. Never attempt arbitrary JS or shell execution."
        ),
    )
    dispatch = register_core_tools(mcp, runtime, profile)
    register_extended_tools(mcp, runtime, profile, dispatch)
    register_resources(mcp, runtime)
    register_prompts(mcp)
    return mcp


class LoopbackSecurityMiddleware(BaseHTTPMiddleware):
    """Enforces Host, Origin, Bearer auth, payload cap, and simple RPM rate limits on Streamable HTTP."""

    def __init__(
        self,
        app: Any,
        *,
        expected_token: str,
        allowed_ports: set[int],
        allowed_origins: list[str],
        max_payload_bytes: int,
        rate_limit_rpm: int,
    ) -> None:
        super().__init__(app)
        self.expected_token = expected_token
        self.allowed_ports = allowed_ports
        self.allowed_origins = allowed_origins
        self.max_payload_bytes = max_payload_bytes
        self.rate_limit_rpm = rate_limit_rpm
        self._hits: dict[str, list[float]] = defaultdict(list)

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        if not validate_host_header(request.headers.get("host"), self.allowed_ports):
            return JSONResponse({"error": "Invalid Host header (DNS rebinding protection)."}, status_code=403)

        if not validate_origin_header(request.headers.get("origin"), self.allowed_origins):
            return JSONResponse({"error": "Origin not allowed."}, status_code=403)

        # Allow unauthenticated local health check on loopback only
        if request.url.path == "/health" and request.method == "GET":
            return JSONResponse({"status": "ok", "service": "ai-audiostudio-mcp"})

        if not verify_bearer_token(request.headers.get("authorization"), self.expected_token):
            return JSONResponse({"error": "Unauthorized: valid Bearer token required."}, status_code=401)

        content_len = request.headers.get("content-length")
        if content_len and content_len.isdigit() and int(content_len) > self.max_payload_bytes:
            return JSONResponse({"error": "Payload exceeds client profile max_payload_bytes."}, status_code=413)

        client_key = request.client.host if request.client else "loopback"
        now = time.monotonic()
        window = [t for t in self._hits[client_key] if now - t < 60.0]
        if len(window) >= self.rate_limit_rpm:
            return JSONResponse({"error": "Rate limit exceeded."}, status_code=429)
        window.append(now)
        self._hits[client_key] = window

        return await call_next(request)


def build_secured_http_app(runtime: StudioRuntime, *, client_profile: str = "chatgpt_remote") -> Starlette:
    token, _ = runtime.secrets.ensure_token(f"http_bearer_{client_profile}")
    profile = runtime.permissions.get_profile(client_profile)
    mcp = build_mcp_server(runtime, client_profile=client_profile)
    inner_app = mcp.streamable_http_app()
    inner_app.add_middleware(
        LoopbackSecurityMiddleware,
        expected_token=token,
        allowed_ports={runtime.settings.http_port},
        allowed_origins=runtime.settings.allowed_origins,
        max_payload_bytes=profile.max_payload_bytes,
        rate_limit_rpm=profile.rate_limit_rpm,
    )
    return inner_app


def run_stdio_server(runtime: StudioRuntime, *, client_profile: str | None = None) -> None:
    mcp = build_mcp_server(runtime, client_profile=client_profile)
    mcp.run(transport="stdio")


def run_http_server(runtime: StudioRuntime, *, client_profile: str = "chatgpt_remote") -> None:
    if not runtime.settings.http_enabled:
        raise RuntimeError(
            "Streamable HTTP transport is disabled by default. Enable explicitly with --enable-http or http_enabled: true."
        )
    app = build_secured_http_app(runtime, client_profile=client_profile)
    uvicorn.run(
        app,
        host=runtime.settings.http_host,
        port=runtime.settings.http_port,
        log_level=runtime.settings.log_level.lower(),
    )
