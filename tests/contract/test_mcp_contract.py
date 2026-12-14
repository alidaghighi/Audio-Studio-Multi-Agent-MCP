"""Phase 3 MCP contract tests: tool schemas, capability consistency, resources, prompts, HTTP auth, and egress guard."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from ai_audiostudio.audiostudio.command_broker import StudioRuntime
from ai_audiostudio.bridge.browser_manager import is_allowed_local_url
from ai_audiostudio.cli import generate_client_config
from ai_audiostudio.mcp.server import build_mcp_server, build_secured_http_app
from ai_audiostudio.settings import AppSettings


@pytest.mark.contract
async def test_mcp_tool_registry_matches_capability_matrix_and_exposes_no_arbitrary_exec(tmp_path: Path) -> None:
    settings = AppSettings(install_root=tmp_path / "Contract Space")
    runtime = StudioRuntime(settings, stderr_only_logs=True)
    try:
        mcp = build_mcp_server(runtime, client_profile="claude_desktop")
        tools = await mcp.list_tools()
        tool_names = {t.name for t in tools}

        # Every operation in config/audio_studio_capabilities.json must be registered as an MCP tool!
        cap_names = {op["tool"] for op in runtime.capabilities.all_operations()}
        missing = cap_names - tool_names
        assert missing == set(), f"Capability tools missing from MCP server: {sorted(missing)}"

        # Permanently prohibited arbitrary JS/shell tools must NEVER be registered
        for forbidden in ("execute_arbitrary_js", "eval_in_page", "run_shell", "run_powershell", "run_script_raw"):
            assert forbidden not in tool_names

        # Verify resources and prompts are registered
        resources = await mcp.list_resources()
        res_uris = {str(r.uri) for r in resources}
        assert "audiostudio://capabilities" in res_uris
        assert "audiostudio://status" in res_uris
        assert "audiostudio://audit-log" in res_uris

        prompts = await mcp.list_prompts()
        prompt_names = {p.name for p in prompts}
        assert {"podcast_cleanup_workflow", "dialogue_edit_workflow", "multitrack_mixdown_workflow"}.issubset(
            prompt_names
        )
    finally:
        await runtime.shutdown()


@pytest.mark.contract
async def test_unsupported_operation_returns_clean_error_envelope(tmp_path: Path) -> None:
    settings = AppSettings(install_root=tmp_path / "Contract Space")
    runtime = StudioRuntime(settings, stderr_only_logs=True)
    try:
        mcp = build_mcp_server(runtime, client_profile="claude_desktop")
        result = await mcp.call_tool("waveform_split", {})
        # FastMCP returns list of content blocks or tuple depending on version; extract text
        raw_text = str(result)
        assert "UNSUPPORTED_OPERATION" in raw_text
    finally:
        await runtime.shutdown()


@pytest.mark.contract
def test_streamable_http_security_middleware_blocks_bad_host_origin_and_missing_auth(tmp_path: Path) -> None:
    settings = AppSettings(install_root=tmp_path / "HTTP Space", http_enabled=True, http_port=8765)
    runtime = StudioRuntime(settings, stderr_only_logs=True)
    try:
        app = build_secured_http_app(runtime, client_profile="chatgpt_remote")
        client = TestClient(app)

        # Bad Host header (DNS rebinding attempt) -> 403
        r_bad_host = client.get("/health", headers={"host": "evil.attacker.com:8765"})
        assert r_bad_host.status_code == 403

        # Bad Origin header -> 403
        r_bad_origin = client.get(
            "/health", headers={"host": "127.0.0.1:8765", "origin": "https://evil.attacker.com"}
        )
        assert r_bad_origin.status_code == 403

        # Valid loopback health check -> 200
        r_health = client.get("/health", headers={"host": "127.0.0.1:8765"})
        assert r_health.status_code == 200

        # Missing Bearer token on /mcp -> 401
        r_unauth = client.post("/mcp", headers={"host": "127.0.0.1:8765"}, json={})
        assert r_unauth.status_code == 401

        # Wrong Bearer token -> 401
        r_wrong = client.post(
            "/mcp",
            headers={"host": "127.0.0.1:8765", "authorization": "Bearer wrong-token"},
            json={},
        )
        assert r_wrong.status_code == 401
    finally:
        runtime.db.close()


@pytest.mark.contract
def test_local_only_egress_guard_blocks_external_urls() -> None:
    assert is_allowed_local_url("http://127.0.0.1:5621/") is True
    assert is_allowed_local_url("http://localhost:5621/src/main.js") is True
    assert is_allowed_local_url("http://audio-studio.puter.localhost:5621/") is True
    assert is_allowed_local_url("ws://127.0.0.1:5621/") is True
    assert is_allowed_local_url("blob:http://127.0.0.1:5621/abc") is True
    assert is_allowed_local_url("data:audio/wav;base64,AAAA") is True

    # Must block external cloud/analytics URLs
    assert is_allowed_local_url("https://js.puter.com/v2/") is False
    assert is_allowed_local_url("https://plausible.io/js/pa.js") is False
    assert is_allowed_local_url("https://api.puter.com/v2/") is False
    assert is_allowed_local_url("http://192.168.1.50:5621/") is False


@pytest.mark.contract
def test_client_config_generator_handles_spaces_and_all_targets(tmp_path: Path) -> None:
    root = tmp_path / "Audio Studio Multi Agent MCP"
    as_path = tmp_path / "Puter Checkout" / "src" / "audio-studio"
    for target in (
        "claude_desktop",
        "claude_code",
        "codex",
        "cursor",
        "vscode",
        "antigravity",
        "python_agent",
        "generic_mcp",
        "chatgpt_remote",
    ):
        cfg = generate_client_config(target, install_root=root, audio_studio_path=as_path, os_name="windows")
        assert isinstance(cfg, dict)
        if target == "vscode":
            assert "servers" in cfg
            assert str(root) in cfg["servers"]["audio-studio"]["args"]
        elif target == "codex":
            assert cfg["format"] == "toml"
            assert "[mcp_servers.audio-studio]" in cfg["toml"]
            assert str(root) in cfg["mcp_servers"]["audio-studio"]["args"]
        elif target == "chatgpt_remote":
            assert cfg["transport"] == "streamable_http"
        else:
            assert "mcpServers" in cfg
            assert str(root) in cfg["mcpServers"]["audio-studio"]["args"]

        # Portable uvx config should never embed local .venv paths
        uvx_cfg = generate_client_config(target, install_root=root, audio_studio_path=None, os_name="linux", use_uvx=True)
        if target == "vscode":
            assert uvx_cfg["servers"]["audio-studio"]["command"] == "uvx"
        elif target == "codex":
            assert uvx_cfg["mcp_servers"]["audio-studio"]["command"] == "uvx"
            assert 'command = "uvx"' in uvx_cfg["toml"]
        elif target != "chatgpt_remote":
            assert uvx_cfg["mcpServers"]["audio-studio"]["command"] == "uvx"


@pytest.mark.contract
def test_distribution_manifests_and_antigravity_plugin_install(tmp_path: Path) -> None:
    import json

    from ai_audiostudio.cli import main as cli_main

    repo_root = Path(__file__).resolve().parents[2]

    # 1. MCP Registry server.json
    server_json = json.loads((repo_root / "server.json").read_text(encoding="utf-8"))
    assert server_json["packages"][0]["registry_type"] == "pypi"
    assert server_json["packages"][0]["identifier"] == "ai-audiostudio-mcp"

    # 2. Claude Desktop .mcpb manifest
    mcpb = json.loads((repo_root / "integrations" / "claude-desktop-mcpb" / "manifest.json").read_text(encoding="utf-8"))
    assert mcpb["server"]["mcp_config"]["command"] == "uvx"

    # 3. Antigravity plugin install via CLI --write copies full bundle + mcp_config.json
    target_mcp = tmp_path / "antigravity-plugin-out" / "mcp_config.json"
    rc = cli_main(["configure-client", "antigravity", "--uvx", "--write", "--output", str(target_mcp)])
    assert rc == 0
    assert target_mcp.is_file()
    assert (target_mcp.parent / "plugin.json").is_file()
    assert (target_mcp.parent / "skills" / "audio-studio" / "SKILL.md").is_file()
    assert (target_mcp.parent / "assets" / "logo.svg").is_file()
    written = json.loads(target_mcp.read_text(encoding="utf-8"))
    assert written["mcpServers"]["audio-studio"]["command"] == "uvx"

    # 4. Claude Code .mcp.json write
    claude_code_out = tmp_path / ".mcp.json"
    assert cli_main(["configure-client", "claude_code", "--uvx", "--write", "--output", str(claude_code_out)]) == 0
    cc_data = json.loads(claude_code_out.read_text(encoding="utf-8"))
    assert cc_data["mcpServers"]["audio-studio"]["command"] == "uvx"

    # 5. Codex config.toml idempotent upsert (preserves existing keys)
    codex_out = tmp_path / "config.toml"
    codex_out.write_text('model = "gpt-5"\n', encoding="utf-8")
    assert cli_main(["configure-client", "codex", "--uvx", "--write", "--output", str(codex_out)]) == 0
    assert cli_main(["configure-client", "codex", "--uvx", "--write", "--output", str(codex_out)]) == 0
    codex_text = codex_out.read_text(encoding="utf-8")
    assert 'model = "gpt-5"' in codex_text
    assert codex_text.count("[mcp_servers.audio-studio]") == 1
    assert 'command = "uvx"' in codex_text


@pytest.mark.contract
def test_missing_audio_studio_path_returns_configuration_required_and_resolves_parent_dir(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from ai_audiostudio.audiostudio.integrity import assert_upstream_unmodified
    from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
    from ai_audiostudio.cli import main as cli_main
    from ai_audiostudio.cli import normalize_audio_studio_input

    # 1. Unset AUDIO_STUDIO_PATH raises CONFIGURATION_REQUIRED (not misleading SOURCE_TREE_MODIFIED)
    with pytest.raises(ToolError) as exc_info:
        assert_upstream_unmodified(None)
    assert exc_info.value.code == ErrorCode.CONFIGURATION_REQUIRED
    assert "ai-audiostudio setup" in exc_info.value.message

    # 2. normalize_audio_studio_input strips quotes and resolves parent HeyPuter/everything -> src/audio-studio
    fake_repo = tmp_path / "everything"
    fake_as = fake_repo / "src" / "audio-studio"
    fake_as.mkdir(parents=True)
    (fake_as / "package.json").write_text('{"name":"audio-studio"}', encoding="utf-8")
    assert normalize_audio_studio_input(f'"{fake_repo}"') == fake_as.resolve()

    # 3. Non-interactive configure-client --write warns clearly when AUDIO_STUDIO_PATH is missing
    empty_root = tmp_path / "empty-root"
    out_cfg = tmp_path / "out" / "mcp_config.json"
    rc = cli_main(
        [
            "configure-client",
            "antigravity",
            "--uvx",
            "--write",
            "--non-interactive",
            "--install-root",
            str(empty_root),
            "--output",
            str(out_cfg),
        ]
    )
    assert rc == 0
    captured = capsys.readouterr()
    assert "AUDIO_STUDIO_PATH" in captured.err

    # 4. ai-audiostudio allow-dir adds, lists, and removes external media directories cleanly
    ext_dir = tmp_path / "User Podcast Folder"
    ext_dir.mkdir()
    assert cli_main(["allow-dir", str(ext_dir), "--install-root", str(empty_root)]) == 0
    assert cli_main(["allow-dir", "--list", "--install-root", str(empty_root)]) == 0
    out_list = capsys.readouterr().out
    assert "User Podcast Folder" in out_list
    assert cli_main(["allow-dir", str(ext_dir), "--remove", "--install-root", str(empty_root)]) == 0


@pytest.mark.contract
async def test_document_listing_switching_and_doc_id_clip_schema(tmp_path: Path) -> None:
    settings = AppSettings(install_root=tmp_path / "Doc Tools Space")
    runtime = StudioRuntime(settings, stderr_only_logs=True)
    try:
        mcp = build_mcp_server(runtime, client_profile="python_agent")
        tools = {t.name: t for t in await mcp.list_tools()}
        assert "audiostudio_list_documents" in tools
        assert "audiostudio_switch_document" in tools
        assert "export_audition_session" in tools
        add_clip_props = tools["multitrack_add_clip"].inputSchema.get("properties", {})
        assert "audio_path" in add_clip_props
        assert "doc_id" in add_clip_props
        aud_props = tools["export_audition_session"].inputSchema.get("properties", {})
        assert {"input_path", "output_dir", "session_name", "make_zip", "make_fcp7", "make_csv"}.issubset(aud_props)
    finally:
        await runtime.shutdown()
