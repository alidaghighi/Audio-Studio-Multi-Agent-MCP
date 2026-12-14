"""Live Audio Studio end-to-end acceptance tests (headed default + multitrack + crash recovery + MCP stdio client)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ai_audiostudio.audiostudio.command_broker import StudioRuntime
from ai_audiostudio.bridge.protocol import ErrorCode
from ai_audiostudio.files.hashing import sha256_file
from ai_audiostudio.platform_paths import venv_executable
from ai_audiostudio.settings import load_settings


def _generate_fixture_wav(path: Path, *, sr: int = 48000, duration_s: float = 2.0, peak_dbfs: float = -12.0) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(sr * duration_s)
    t = np.arange(n) / sr
    amp = 10 ** (peak_dbfs / 20.0)
    wave = amp * np.sin(2.0 * math.pi * 440.0 * t)
    stereo = np.column_stack([wave, wave])
    sf.write(str(path), stereo, sr, subtype="PCM_16")
    return sha256_file(path)


def _get_configured_audio_studio_path() -> Path:
    repo_root = Path(__file__).resolve().parents[2]
    local_cfg = load_settings(install_root=repo_root)
    if not local_cfg.audio_studio_path or not local_cfg.audio_studio_path.is_dir():
        pytest.skip("No local <AUDIO_STUDIO_PATH> configured in gitignored settings/env.")
    return local_cfg.audio_studio_path


@pytest.mark.e2e
async def test_live_headed_waveform_multitrack_and_crash_recovery_e2e(tmp_path: Path) -> None:
    audio_studio_path = _get_configured_audio_studio_path()
    headless = os.environ.get("AUDIO_STUDIO_TEST_HEADLESS", "0") == "1"

    install_root = tmp_path / "Live E2E Space"
    settings = load_settings(
        install_root=install_root,
        audio_studio_path=audio_studio_path,
        browser_mode="headless" if headless else "headed",
    )
    runtime = StudioRuntime(settings, stderr_only_logs=True)
    try:
        # 1. Verify upstream source tree is unmodified
        integrity = runtime.session_ops.verify_upstream_integrity()
        assert integrity["source_tree_clean"] is True
        assert integrity["modified_source_files"] == []

        # 2. Launch local unmodified Audio Studio + headed Chromium (default)
        launch_info = await runtime.session_ops.launch(headless=headless)
        assert launch_info["connected"] is True
        assert launch_info["browser_mode"] == ("headless" if headless else "headed")
        assert any("js.puter.com" in u for u in launch_info["blocked_external_requests"])

        # 3. Generate synthetic WAV fixture & open working copy (source protected)
        source_wav = settings.projects_dir / "source fixture.wav"
        source_sha = _generate_fixture_wav(source_wav, peak_dbfs=-12.0)

        opened = await runtime.session_ops.open_audio(str(source_wav), use_working_copy=True)
        assert opened["opened"] is True
        assert opened["source_protected"] is True
        assert opened["document"]["sampleRate"] == 48000
        assert opened["document"]["channelCount"] == 2

        # 4. Execute visible Waveform edits: +6 dB gain, add cue marker, fade-in first 0.2s
        gain_res = await runtime.waveform_ops.adjust_gain(6.0)
        assert gain_res["ok"] is True
        assert gain_res["active"]["undoLabel"] == "Amplify"

        marker_res = await runtime.fx_ops.markers_add(at_seconds=0.5, name="Intro")
        assert marker_res["ok"] is True

        # 5. Export edited WAV via download bridge + independent FFmpeg/Python QA validation
        export_wav = settings.exports_dir / "waveform_edited.wav"
        exp = await runtime.fx_ops.export_audio(format_id="wav", output_path=str(export_wav))
        assert exp["exported"] is True
        assert exp["inspection"]["decode_ok"] is True
        assert exp["inspection"]["sample_rate"] == 48000
        assert exp["inspection"]["channels"] == 2
        assert abs((exp["inspection"]["peak_dbfs"] or 0.0) - (-6.0)) < 0.15

        # Confirm source WAV SHA-256 is completely untouched
        assert sha256_file(source_wav) == source_sha

        # 6. Execute real Multitrack workflow visibly inside Audio Studio (including open-doc switching & doc_id clip insert)
        waveform_doc_id = opened["document"]["id"]
        proj = await runtime.session_ops.create_project(name="E2E Mix", template="podcast", sample_rate=48000)
        assert proj["created"] is True
        assert proj["project"]["kind"] == "session"
        session_doc_id = proj["project"]["id"]

        # List open tabs, switch back to waveform tab by doc_id, then switch back to session
        docs_info = await runtime.session_ops.list_documents()
        doc_ids = {d["id"] for d in docs_info["documents"]}
        assert {waveform_doc_id, session_doc_id}.issubset(doc_ids)

        switched_wf = await runtime.session_ops.switch_document(waveform_doc_id)
        assert switched_wf["id"] == waveform_doc_id
        assert switched_wf["editor_mode"] == "waveform"

        switched_mt = await runtime.session_ops.switch_document(session_doc_id)
        assert switched_mt["id"] == session_doc_id
        assert switched_mt["editor_mode"] == "multitrack"

        tracks = await runtime.multitrack_ops.get_tracks()
        assert len(tracks["tracks"]) >= 2
        first_track_id = tracks["tracks"][0]["id"]

        # Insert already-open waveform document directly by doc_id (no disk path needed!)
        added = await runtime.multitrack_ops.add_clip(doc_id=waveform_doc_id, track_id=first_track_id, start_seconds=0.0)
        assert added["added"] is True
        assert added["source_doc_id"] == waveform_doc_id
        assert len(added["clips"]) >= 1

        vol_res = await runtime.multitrack_ops.set_track_volume(first_track_id, -3.0)
        assert vol_res["ok"] is True
        assert abs(vol_res["volume"] - (-3.0)) < 0.01

        # Export the live multitrack session directly to a portable Adobe Audition (.sesx v1.9) + FCP7 XML + ZIP package
        aud_res = await runtime.session_ops.export_audition_session(session_name="E2E_Audition_Export")
        assert aud_res["exported_from_live_session"] is True
        assert aud_res["sesx_xml_valid"] is True
        assert aud_res["tracks"] >= 2
        assert aud_res["clips"] >= 1
        assert Path(aud_res["sesx_path"]).is_file()
        assert Path(aud_res["zip_path"]).is_file()

        mix_wav = settings.exports_dir / "multitrack_mixdown.wav"
        mix_res = await runtime.multitrack_ops.render_mix(scope="all", export_path=str(mix_wav), format_id="wav")
        assert mix_res["rendered_to_waveform"] is True
        assert mix_res["qa_inspection"]["decode_ok"] is True
        assert mix_res["qa_inspection"]["duration_s"] >= 1.9

        # 7. Simulate browser tab crash / forced close and confirm honest reporting + clean recovery
        assert runtime.browser._page is not None
        await runtime.browser._page.close()
        resp_after_close = await runtime.coordinator.execute(
            operation="audiostudio_get_active_document",
            client_profile="python_agent",
            required_scope="read",
            handler=runtime.session_ops.get_active_document,
        )
        assert resp_after_close.status in ("failed", "needs_recovery")
        assert resp_after_close.error is not None
        assert resp_after_close.error.code in (ErrorCode.BROWSER_NOT_CONNECTED, ErrorCode.PAGE_CRASHED)

        recovered = await runtime.browser.recover()
        assert recovered["recovered"] is True
        assert runtime.browser.connected is True

        # 8. Confirm zero unexpected page errors and source tree still unmodified
        telemetry = runtime.browser.observer.snapshot()
        assert telemetry["page_errors"] == []
        integrity_after = runtime.session_ops.verify_upstream_integrity()
        assert integrity_after["source_tree_clean"] is True
    finally:
        await runtime.shutdown(stop_server=True)


@pytest.mark.e2e
async def test_real_mcp_stdio_client_end_to_end(tmp_path: Path) -> None:
    """Connect a real official MCP Python client over stdio to ai-audiostudio-mcp and run live Audio Studio tools."""
    repo_root = Path(__file__).resolve().parents[2]
    audio_studio_path = _get_configured_audio_studio_path()
    install_root = tmp_path / "MCP Stdio Space"
    install_root.mkdir(parents=True)
    (install_root / "projects").mkdir()
    (install_root / "exports").mkdir()

    source_wav = install_root / "projects" / "mcp_source.wav"
    source_sha = _generate_fixture_wav(source_wav, peak_dbfs=-12.0)
    out_wav = install_root / "exports" / "mcp_exported.wav"

    mcp_exe = venv_executable(repo_root, "ai-audiostudio-mcp")
    headless_args = ["--headless"] if os.environ.get("AUDIO_STUDIO_TEST_HEADLESS", "0") == "1" else []

    server_params = StdioServerParameters(
        command=str(mcp_exe),
        args=[
            "--transport",
            "stdio",
            "--profile",
            "python_agent",
            "--install-root",
            str(install_root),
            "--audio-studio-path",
            str(audio_studio_path),
            *headless_args,
        ],
    )

    async with stdio_client(server_params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        tools_resp = await session.list_tools()
        names = {t.name for t in tools_resp.tools}
        assert "audiostudio_launch" in names
        assert "waveform_adjust_gain" in names
        assert "export_wav" in names
        assert "qa_generate_report" in names

        def _parse(call_res) -> dict:
            text = "".join(getattr(c, "text", "") for c in call_res.content)
            return json.loads(text)

        # 1. Verify upstream integrity over MCP
        integ = _parse(await session.call_tool("audiostudio_verify_upstream_integrity", {}))
        assert integ["status"] == "succeeded"
        assert integ["result"]["source_tree_clean"] is True

        # 2. Launch headed Audio Studio over MCP
        launched = _parse(await session.call_tool("audiostudio_launch", {}))
        assert launched["status"] == "succeeded"
        assert launched["result"]["connected"] is True

        try:
            # 3. Open working copy over MCP
            opened = _parse(await session.call_tool("audiostudio_open_audio", {"path": str(source_wav)}))
            assert opened["status"] == "succeeded"
            assert opened["result"]["source_protected"] is True

            # 4. Apply +6.0 dB gain inside live Audio Studio over MCP
            edited = _parse(await session.call_tool("waveform_adjust_gain", {"gain_db": 6.0}))
            assert edited["status"] == "succeeded"
            assert edited["execution"]["upstream_commit"]

            # 5. Export WAV over MCP
            exported = _parse(await session.call_tool("export_wav", {"output_path": str(out_wav)}))
            assert exported["status"] == "succeeded"
            assert out_wav.is_file()

            # 6. Independent QA report over MCP
            qa = _parse(
                await session.call_tool(
                    "qa_generate_report",
                    {"path": str(out_wav), "expected_sample_rate": 48000, "expected_channels": 2},
                )
            )
            assert qa["status"] == "succeeded"
            assert qa["execution"]["execution_route"] == "external_audio_engine"
            assert abs((qa["result"]["peak"]["peak_dbfs"] or 0.0) - (-6.0)) < 0.15

            # 7. Verify unsupported operation returns UNSUPPORTED_OPERATION over MCP
            split_res = _parse(await session.call_tool("waveform_split", {}))
            assert split_res["status"] == "failed"
            assert split_res["error"]["code"] == "UNSUPPORTED_OPERATION"

            # Source WAV untouched
            assert sha256_file(source_wav) == source_sha
        finally:
            await session.call_tool("audiostudio_disconnect", {"stop_server": True})
