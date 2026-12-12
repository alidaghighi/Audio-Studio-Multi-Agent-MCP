"""Read-only MCP resources exposing capabilities, session status, jobs, audit trail, and workflow templates."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from ai_audiostudio.audiostudio.command_broker import StudioRuntime


def register_resources(mcp: FastMCP, runtime: StudioRuntime) -> None:
    @mcp.resource("audiostudio://capabilities")
    def capabilities_resource() -> str:
        """Audited Audio Studio capability matrix pinned to the upstream Git commit SHA."""
        return json.dumps(runtime.session_ops.get_capabilities(), indent=2)

    @mcp.resource("audiostudio://version")
    def version_resource() -> str:
        """Server version, host platform, and pinned HeyPuter/everything commit metadata."""
        return json.dumps(runtime.session_ops.get_version_info(), indent=2)

    @mcp.resource("audiostudio://status")
    async def status_resource() -> str:
        """Live Audio Studio session status, local server health, and lock state."""
        return json.dumps(await runtime.session_ops.get_status(), indent=2)

    @mcp.resource("audiostudio://jobs")
    def jobs_resource() -> str:
        """Recent coordinator jobs persisted in SQLite."""
        return json.dumps([j.model_dump() for j in runtime.db.list_jobs(limit=50)], indent=2)

    @mcp.resource("audiostudio://audit-log")
    def audit_log_resource() -> str:
        """Recent structured operation audit log entries."""
        return json.dumps([a.model_dump() for a in runtime.db.list_audit_logs(limit=50)], indent=2)

    @mcp.resource("audiostudio://workflow-templates")
    def workflow_templates_resource() -> str:
        """Available multi-agent workflow templates."""
        return json.dumps(runtime.workflows.list_templates(), indent=2)
