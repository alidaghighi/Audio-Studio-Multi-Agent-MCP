"""MCP tools: Section 6.5 (Effects/Restoration), 6.6 (Mixing/Mastering), 6.7 (Transport/Markers), 6.8 (Export/QA), 6.9 (Workflows)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server.fastmcp import FastMCP

from ai_audiostudio.audio.analysis import (
    detect_silence_regions,
    measure_loudness_ebur128,
    measure_peak_and_clipping,
    measure_stereo_phase,
)
from ai_audiostudio.audio.external_engine import ExternalOperation, run_external_audio_process
from ai_audiostudio.audio.inspect import inspect_audio_file
from ai_audiostudio.audio.qa import generate_qa_report, validate_loudness_target
from ai_audiostudio.audiostudio.command_broker import StudioRuntime
from ai_audiostudio.bridge.protocol import BridgeResponse, ErrorCode, ToolError


def register_extended_tools(
    mcp: FastMCP,
    runtime: StudioRuntime,
    profile: str,
    dispatch: dict[str, Callable[..., Awaitable[BridgeResponse]]],
) -> None:
    async def _run(
        operation: str,
        scope: str,
        handler: Callable[[], Any],
        *,
        arguments: dict[str, Any] | None = None,
        mutating_browser: bool = False,
        destructive: bool = False,
        confirmation_token: str | None = None,
        route_override: Any = None,
    ) -> dict[str, Any]:
        resp = await runtime.coordinator.execute(
            operation=operation,
            client_profile=profile,
            required_scope=scope,
            handler=handler,
            arguments=arguments,
            mutating_browser=mutating_browser,
            destructive=destructive,
            confirmation_token=confirmation_token,
            route_override=route_override,
        )
        return resp.model_dump()

    def _bind(name: str, fn: Callable[..., Awaitable[dict[str, Any]]]) -> None:
        async def _wrap(**kwargs: Any) -> BridgeResponse:
            return BridgeResponse(**(await fn(**kwargs)))

        dispatch[name] = _wrap

    # ======================================== 6.5 Effects, Restoration, Presets

    @mcp.tool()
    async def effects_list_available() -> dict[str, Any]:
        """Dynamically list all available Audio Studio effects from the live command registry. [read, audio_studio_native_api]"""
        return await _run("effects_list_available", "read", runtime.fx_ops.effects_list_available)

    @mcp.tool()
    async def effects_get_parameters(effect_id: str) -> dict[str, Any]:
        """Check whether an effect ID is registered in Audio Studio and inspect parameter info. [read]"""
        return await _run(
            "effects_get_parameters",
            "read",
            lambda: runtime.fx_ops.effects_get_parameters(effect_id),
            arguments={"effect_id": effect_id},
        )

    @mcp.tool()
    async def effects_apply(effect_id: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Apply an allowlisted Audio Studio WASM/offline effect (e.g., amplify, parametricEq, singleBandCompressor, hardLimiter, reverb). [edit_copy, mutating]"""
        return await _run(
            "effects_apply",
            "edit_copy",
            lambda: runtime.fx_ops.effects_apply(effect_id, values),
            arguments={"effect_id": effect_id, "values": values or {}},
            mutating_browser=True,
        )

    @mcp.tool()
    async def effects_remove(slot_index: int) -> dict[str, Any]:
        """Remove an effect from the Effects Rack by 0-based slot index. [edit_copy, mutating]"""
        return await _run(
            "effects_remove",
            "edit_copy",
            lambda: runtime.fx_ops.effects_remove(slot_index),
            arguments={"slot_index": slot_index},
            mutating_browser=True,
        )

    @mcp.tool()
    async def effects_reorder(from_index: int, to_index: int) -> dict[str, Any]:
        """Reorder an effect slot in the Effects Rack. [edit_copy, mutating]"""
        return await _run(
            "effects_reorder",
            "edit_copy",
            lambda: runtime.fx_ops.effects_reorder(from_index, to_index),
            arguments={"from_index": from_index, "to_index": to_index},
            mutating_browser=True,
        )

    @mcp.tool()
    async def effects_set_parameter(slot_index: int, param_id: str, value: Any) -> dict[str, Any]:
        """Update a parameter on an Effects Rack slot. [edit_copy, mutating]"""
        return await _run(
            "effects_set_parameter",
            "edit_copy",
            lambda: runtime.fx_ops.effects_set_parameter(slot_index, param_id, value),
            arguments={"slot_index": slot_index, "param_id": param_id, "value": value},
            mutating_browser=True,
        )

    @mcp.tool()
    async def effects_load_preset(preset_name: str) -> dict[str, Any]:
        """Load a saved Effects Rack preset by name. [edit_copy, mutating, audio_studio_ui_automation]"""
        return await _run(
            "effects_load_preset",
            "edit_copy",
            lambda: runtime.fx_ops.effects_load_preset(preset_name),
            arguments={"preset_name": preset_name},
            mutating_browser=True,
        )

    @mcp.tool()
    async def effects_save_preset(preset_name: str) -> dict[str, Any]:
        """Save current Effects Rack chain as a named preset. [edit_copy, mutating]"""
        return await _run(
            "effects_save_preset",
            "edit_copy",
            lambda: runtime.fx_ops.effects_save_preset(preset_name),
            arguments={"preset_name": preset_name},
            mutating_browser=True,
        )

    @mcp.tool()
    async def effects_get_rack_state() -> dict[str, Any]:
        """Inspect current Effects Rack slots, power, gains, and mix state. [read]"""
        return await _run("effects_get_rack_state", "read", runtime.fx_ops.effects_get_rack_state)

    @mcp.tool()
    async def restoration_noise_reduction(method: str = "denoise", values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Apply Audio Studio noise reduction (denoise, adaptiveNoiseReduction, hissReduction, captureNoisePrint, or noiseReduction). [edit_copy, mutating]"""
        return await _run(
            "restoration_noise_reduction",
            "edit_copy",
            lambda: runtime.fx_ops.restoration_noise_reduction(method=method, values=values),
            arguments={"method": method, "values": values or {}},
            mutating_browser=True,
        )

    @mcp.tool()
    async def restoration_de_reverb(values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Apply Audio Studio DeReverb (fx.dereverb) to active waveform. [edit_copy, mutating]"""
        return await _run(
            "restoration_de_reverb",
            "edit_copy",
            lambda: runtime.fx_ops.restoration_de_reverb(values),
            arguments={"values": values or {}},
            mutating_browser=True,
        )

    @mcp.tool()
    async def restoration_de_click(method: str = "autoClickRemover", values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Apply Audio Studio click/pop removal (autoClickRemover, clickPopEliminator, or declicker). [edit_copy, mutating]"""
        return await _run(
            "restoration_de_click",
            "edit_copy",
            lambda: runtime.fx_ops.restoration_de_click(method=method, values=values),
            arguments={"method": method, "values": values or {}},
            mutating_browser=True,
        )

    @mcp.tool()
    async def restoration_de_ess(values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Apply Audio Studio DeEsser (fx.deesser) to active waveform. [edit_copy, mutating]"""
        return await _run(
            "restoration_de_ess",
            "edit_copy",
            lambda: runtime.fx_ops.restoration_de_ess(values),
            arguments={"values": values or {}},
            mutating_browser=True,
        )

    # ============================================= 6.6 Mixing & Mastering

    @mcp.tool()
    async def mix_analyze_levels(path: str) -> dict[str, Any]:
        """Analyze peak, RMS, clipping, and loudness of a workspace audio file independently. [read, external_audio_engine]"""
        return await _run(
            "mix_analyze_levels",
            "read",
            lambda: {
                "peak": measure_peak_and_clipping(runtime.resolve_workspace_audio(path)),
                "loudness": measure_loudness_ebur128(runtime.resolve_workspace_audio(path)),
            },
            arguments={"path": path},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def mix_set_track_levels(track_levels_db: dict[str, float]) -> dict[str, Any]:
        """Set volume (dB) across multiple multitrack tracks in one step ({track_id: volume_db}). [edit_copy, mutating, multitrack]"""
        async def _apply() -> dict[str, Any]:
            updated = []
            for tid, db in track_levels_db.items():
                updated.append(await runtime.multitrack_ops.set_track_volume(tid, db))
            return {"updated": updated}

        return await _run(
            "mix_set_track_levels",
            "edit_copy",
            _apply,
            arguments={"track_levels_db": track_levels_db},
            mutating_browser=True,
        )

    @mcp.tool()
    async def mix_set_pan(track_id: str, pan: float) -> dict[str, Any]:
        """Set stereo pan (-100..+100) on a multitrack track. [edit_copy, mutating, multitrack]"""
        return await _run(
            "mix_set_pan",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_track_pan(track_id, pan),
            arguments={"track_id": track_id, "pan": pan},
            mutating_browser=True,
        )

    @mcp.tool()
    async def mix_apply_bus_processing(track_id: str, effect_id: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Add an allowlisted effect to a multitrack bus or audio track chain. [edit_copy, mutating, multitrack]"""
        async def _apply() -> dict[str, Any]:
            res = await runtime.browser.eval_internal(
                """({ tid, fxId, vals }) => {
                    const d = window.as?.active;
                    if (!d || d.kind !== 'session') return { error: 'NO_SESSION' };
                    const t = d.state.tracks.find(x => x.id === tid);
                    if (!t) return { error: 'TRACK_NOT_FOUND' };
                    const slot = { id: 's' + Date.now().toString(36), effect: fxId, values: vals || {}, enabled: true };
                    const nextFx = [...(t.fx || []), slot];
                    const nextTracks = d.state.tracks.map(x => x.id === tid ? { ...x, fx: nextFx } : x);
                    d.apply('Track Effects', { ...d.state, tracks: nextTracks });
                    return { ok: true, track_id: tid, fx_count: nextFx.filter(Boolean).length };
                }""",
                {"tid": track_id, "fxId": effect_id, "vals": values or {}},
            )
            if res.get("error"):
                raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Bus processing failed: {res['error']}")
            return res

        return await _run(
            "mix_apply_bus_processing",
            "edit_copy",
            _apply,
            arguments={"track_id": track_id, "effect_id": effect_id, "values": values or {}},
            mutating_browser=True,
        )

    @mcp.tool()
    async def master_analyze_loudness(path: str) -> dict[str, Any]:
        """Measure ITU-R BS.1770-4 integrated LUFS, LRA, and true peak (dBTP) via FFmpeg ebur128. [read, external_audio_engine]"""
        return await _run(
            "master_analyze_loudness",
            "read",
            lambda: measure_loudness_ebur128(runtime.resolve_workspace_audio(path)),
            arguments={"path": path},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def master_measure_peak(path: str) -> dict[str, Any]:
        """Measure sample peak (dBFS), RMS (dBFS), and clipping count. [read, external_audio_engine]"""
        return await _run(
            "master_measure_peak",
            "read",
            lambda: measure_peak_and_clipping(runtime.resolve_workspace_audio(path)),
            arguments={"path": path},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def master_measure_true_peak(path: str) -> dict[str, Any]:
        """Measure oversampled true peak (dBTP) via FFmpeg ebur128. [read, external_audio_engine]"""
        return await _run(
            "master_measure_true_peak",
            "read",
            lambda: measure_loudness_ebur128(runtime.resolve_workspace_audio(path)),
            arguments={"path": path},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def master_apply_chain(
        ceiling_db: float = -1.0,
        input_boost_db: float = 0.0,
        true_peak: bool = True,
        maximize: bool = False,
        apply_mastering_eq: bool = False,
    ) -> dict[str, Any]:
        """Apply Audio Studio mastering chain (optional fx.mastering + fx.hardLimiter with explicit ceiling). [edit_copy, mutating, waveform]"""
        return await _run(
            "master_apply_chain",
            "edit_copy",
            lambda: runtime.fx_ops.master_apply_chain(
                ceiling_db=ceiling_db,
                input_boost_db=input_boost_db,
                true_peak=true_peak,
                maximize=maximize,
                apply_mastering_eq=apply_mastering_eq,
            ),
            arguments={"ceiling_db": ceiling_db, "input_boost_db": input_boost_db, "true_peak": true_peak, "maximize": maximize, "apply_mastering_eq": apply_mastering_eq},
            mutating_browser=True,
        )

    @mcp.tool()
    async def master_validate_target(
        path: str,
        target_lufs: float,
        tolerance_lu: float = 1.0,
        max_true_peak_dbtp: float = -1.0,
    ) -> dict[str, Any]:
        """Validate exported audio against an explicit user-supplied LUFS and true-peak target. [read, external_audio_engine]"""
        return await _run(
            "master_validate_target",
            "read",
            lambda: validate_loudness_target(
                runtime.resolve_workspace_audio(path),
                target_lufs=target_lufs,
                tolerance_lu=tolerance_lu,
                max_true_peak_dbtp=max_true_peak_dbtp,
            ),
            arguments={"path": path, "target_lufs": target_lufs, "tolerance_lu": tolerance_lu, "max_true_peak_dbtp": max_true_peak_dbtp},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def master_render(
        output_path: str | None = None,
        format_id: str = "wav",
        bit_depth: int = 24,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Export mastered audio from Audio Studio and run independent post-export QA validation. [export, mutating]"""
        return await _run(
            "master_render",
            "export",
            lambda: runtime.fx_ops.export_audio(
                format_id=format_id, output_path=output_path, bit_depth=bit_depth, overwrite=overwrite, run_qa=True
            ),
            arguments={"output_path": output_path, "format_id": format_id, "bit_depth": bit_depth},
            mutating_browser=True,
            destructive=overwrite,
        )

    # ============================================= 6.7 Transport & Markers

    @mcp.tool()
    async def transport_play() -> dict[str, Any]:
        """Start playback in live Audio Studio (transport.play). [browser_ui_automation, mutating]"""
        return await _run("transport_play", "browser_ui_automation", runtime.fx_ops.transport_play, mutating_browser=True)

    @mcp.tool()
    async def transport_stop() -> dict[str, Any]:
        """Stop playback in live Audio Studio (transport.stop). [browser_ui_automation, mutating]"""
        return await _run("transport_stop", "browser_ui_automation", runtime.fx_ops.transport_stop, mutating_browser=True)

    @mcp.tool()
    async def transport_pause() -> dict[str, Any]:
        """Pause playback at current frame (transport.pause). [browser_ui_automation, mutating]"""
        return await _run("transport_pause", "browser_ui_automation", runtime.fx_ops.transport_pause, mutating_browser=True)

    @mcp.tool()
    async def transport_seek(seconds: float) -> dict[str, Any]:
        """Move playhead to exact timestamp (seconds). [browser_ui_automation, mutating]"""
        return await _run(
            "transport_seek",
            "browser_ui_automation",
            lambda: runtime.fx_ops.transport_seek(seconds),
            arguments={"seconds": seconds},
            mutating_browser=True,
        )

    @mcp.tool()
    async def transport_get_position() -> dict[str, Any]:
        """Read current playhead position in frames and seconds. [read]"""
        return await _run("transport_get_position", "read", runtime.fx_ops.transport_get_position)

    @mcp.tool()
    async def markers_list() -> dict[str, Any]:
        """List all cue, range, subclip, and cart markers on active document. [read]"""
        return await _run("markers_list", "read", runtime.fx_ops.markers_list)

    @mcp.tool()
    async def markers_add(
        at_seconds: float,
        duration_seconds: float = 0.0,
        name: str | None = None,
        marker_type: str = "cue",
    ) -> dict[str, Any]:
        """Add a cue or range marker as one undoable step. [edit_copy, mutating]"""
        return await _run(
            "markers_add",
            "edit_copy",
            lambda: runtime.fx_ops.markers_add(
                at_seconds=at_seconds, duration_seconds=duration_seconds, name=name, marker_type=marker_type
            ),
            arguments={"at_seconds": at_seconds, "duration_seconds": duration_seconds, "name": name, "marker_type": marker_type},
            mutating_browser=True,
        )

    @mcp.tool()
    async def markers_update(
        marker_id: str,
        name: str | None = None,
        description: str | None = None,
        marker_type: str | None = None,
    ) -> dict[str, Any]:
        """Update an existing marker's name, type, or description. [edit_copy, mutating]"""
        return await _run(
            "markers_update",
            "edit_copy",
            lambda: runtime.fx_ops.markers_update(marker_id, name=name, description=description, marker_type=marker_type),
            arguments={"marker_id": marker_id, "name": name, "description": description, "marker_type": marker_type},
            mutating_browser=True,
        )

    @mcp.tool()
    async def markers_delete(marker_id: str | None = None, delete_all: bool = False) -> dict[str, Any]:
        """Delete a marker by ID or all markers on active document. [edit_copy, mutating]"""
        return await _run(
            "markers_delete",
            "edit_copy",
            lambda: runtime.fx_ops.markers_delete(marker_id, delete_all=delete_all),
            arguments={"marker_id": marker_id, "delete_all": delete_all},
            mutating_browser=True,
        )

    @mcp.tool()
    async def markers_export(output_path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        """Export document markers as CSV/TSV via Audio Studio's native marker exporter. [export, mutating]"""
        return await _run(
            "markers_export",
            "export",
            lambda: runtime.fx_ops.markers_export(output_path=output_path, overwrite=overwrite),
            arguments={"output_path": output_path, "overwrite": overwrite},
            mutating_browser=True,
            destructive=overwrite,
        )

    # ============================================= 6.8 Export & QA Tools

    @mcp.tool()
    async def export_audio(
        format_id: str = "wav",
        output_path: str | None = None,
        sample_rate: int | None = None,
        channels: int | None = None,
        bit_depth: int | None = None,
        bitrate: int | None = None,
        compression_level: int | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Export active waveform via Audio Studio export dialog, capture atomically, and validate with FFmpeg/Python. [export, mutating, audio_studio_ui_automation]"""
        return await _run(
            "export_audio",
            "export",
            lambda: runtime.fx_ops.export_audio(
                format_id=format_id,
                output_path=output_path,
                sample_rate=sample_rate,
                channels=channels,
                bit_depth=bit_depth,
                bitrate=bitrate,
                compression_level=compression_level,
                overwrite=overwrite,
            ),
            arguments={"format_id": format_id, "output_path": output_path, "sample_rate": sample_rate, "channels": channels, "bit_depth": bit_depth, "bitrate": bitrate},
            mutating_browser=True,
            destructive=overwrite,
        )

    @mcp.tool()
    async def export_wav(
        output_path: str | None = None,
        sample_rate: int | None = None,
        channels: int | None = None,
        bit_depth: int | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Export active waveform as lossless WAV PCM via Audio Studio and validate output. [export, mutating]"""
        return await _run(
            "export_wav",
            "export",
            lambda: runtime.fx_ops.export_audio(
                format_id="wav", output_path=output_path, sample_rate=sample_rate, channels=channels, bit_depth=bit_depth, overwrite=overwrite
            ),
            arguments={"output_path": output_path, "sample_rate": sample_rate, "channels": channels, "bit_depth": bit_depth},
            mutating_browser=True,
            destructive=overwrite,
        )

    @mcp.tool()
    async def export_mp3(output_path: str | None = None, bitrate: int = 192, overwrite: bool = False) -> dict[str, Any]:
        """Export active waveform as CBR MP3 via Audio Studio lamejs encoder and validate output. [export, mutating]"""
        return await _run(
            "export_mp3",
            "export",
            lambda: runtime.fx_ops.export_audio(format_id="mp3", output_path=output_path, bitrate=bitrate, overwrite=overwrite),
            arguments={"output_path": output_path, "bitrate": bitrate},
            mutating_browser=True,
            destructive=overwrite,
        )

    @mcp.tool()
    async def export_flac(
        output_path: str | None = None,
        bit_depth: int = 24,
        compression_level: int = 5,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Export active waveform as lossless FLAC via Audio Studio WASM encoder and validate output. [export, mutating]"""
        return await _run(
            "export_flac",
            "export",
            lambda: runtime.fx_ops.export_audio(
                format_id="flac", output_path=output_path, bit_depth=bit_depth, compression_level=compression_level, overwrite=overwrite
            ),
            arguments={"output_path": output_path, "bit_depth": bit_depth, "compression_level": compression_level},
            mutating_browser=True,
            destructive=overwrite,
        )

    @mcp.tool()
    async def export_ogg(output_path: str | None = None, bitrate: int = 128, overwrite: bool = False) -> dict[str, Any]:
        """Export active waveform as Ogg Opus (*.opus, 48 kHz, requires browser WebCodecs; Ogg Vorbis is unsupported). [export, mutating]"""
        return await _run(
            "export_ogg",
            "export",
            lambda: runtime.fx_ops.export_audio(format_id="opus", output_path=output_path, bitrate=bitrate, overwrite=overwrite),
            arguments={"output_path": output_path, "bitrate": bitrate},
            mutating_browser=True,
            destructive=overwrite,
        )

    @mcp.tool()
    async def export_audition_session(
        input_path: str | None = None,
        output_dir: str | None = None,
        session_name: str | None = None,
        media_dir: str | None = None,
        make_zip: bool = True,
        make_fcp7: bool = True,
        make_csv: bool = True,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Export an active Audio Studio multitrack session (or saved .zip/.asesx file) into a portable Adobe Audition (.sesx v1.9) package with Imported Files, backup FCP7 XML for Premiere Pro, Markers CSV, and .zip archive. [export, external_audio_engine]"""
        return await _run(
            "export_audition_session",
            "export",
            lambda: runtime.session_ops.export_audition_session(
                input_path=input_path,
                output_dir=output_dir,
                session_name=session_name,
                media_dir=media_dir,
                make_zip=make_zip,
                make_fcp7=make_fcp7,
                make_csv=make_csv,
                overwrite=overwrite,
            ),
            arguments={
                "input_path": input_path,
                "output_dir": output_dir,
                "session_name": session_name,
                "media_dir": media_dir,
                "make_zip": make_zip,
                "make_fcp7": make_fcp7,
                "make_csv": make_csv,
                "overwrite": overwrite,
            },
            mutating_browser=(input_path is None or not input_path.strip()),
            destructive=overwrite,
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def export_stems(
        include_master: bool = True,
        track_names: list[str] | None = None,
        format_id: str = "wav",
        base_name: str = "session_mixdown",
    ) -> dict[str, Any]:
        """Export multitrack stems (master and/or individual tracks/buses) via Audio Studio. [export, mutating, multitrack]"""
        return await _run(
            "export_stems",
            "export",
            lambda: runtime.multitrack_ops.export_stems(
                include_master=include_master, track_names=track_names, format_id=format_id, base_name=base_name
            ),
            arguments={"include_master": include_master, "track_names": track_names, "format_id": format_id, "base_name": base_name},
            mutating_browser=True,
        )

    @mcp.tool()
    async def export_get_presets() -> dict[str, Any]:
        """List verified Audio Studio export formats, bit depths, bitrates, and WebCodecs flags. [read]"""
        return await _run("export_get_presets", "read", runtime.fx_ops.export_get_presets)

    @mcp.tool()
    async def qa_check_clipping(path: str, clip_threshold: float = 0.999) -> dict[str, Any]:
        """Check workspace audio file for sample clipping and peak/RMS levels. [read, external_audio_engine]"""
        return await _run(
            "qa_check_clipping",
            "read",
            lambda: measure_peak_and_clipping(runtime.resolve_workspace_audio(path), clip_threshold=clip_threshold),
            arguments={"path": path, "clip_threshold": clip_threshold},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def qa_check_silence(path: str, noise_db: float = -50.0, min_duration_s: float = 0.5) -> dict[str, Any]:
        """Detect silence / near-silence regions using FFmpeg silencedetect. [read, external_audio_engine]"""
        return await _run(
            "qa_check_silence",
            "read",
            lambda: detect_silence_regions(runtime.resolve_workspace_audio(path), noise_db=noise_db, min_duration_s=min_duration_s),
            arguments={"path": path, "noise_db": noise_db, "min_duration_s": min_duration_s},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def qa_check_loudness(
        path: str,
        target_lufs: float | None = None,
        tolerance_lu: float = 1.0,
        max_true_peak_dbtp: float = -1.0,
    ) -> dict[str, Any]:
        """Measure ITU-R BS.1770-4 loudness (LUFS) and optionally validate against an explicit target. [read, external_audio_engine]"""
        def _do() -> dict[str, Any]:
            p = runtime.resolve_workspace_audio(path)
            if target_lufs is not None:
                return validate_loudness_target(p, target_lufs=target_lufs, tolerance_lu=tolerance_lu, max_true_peak_dbtp=max_true_peak_dbtp)
            return measure_loudness_ebur128(p)

        return await _run(
            "qa_check_loudness",
            "read",
            _do,
            arguments={"path": path, "target_lufs": target_lufs, "tolerance_lu": tolerance_lu},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def qa_check_channels(path: str) -> dict[str, Any]:
        """Check channel count, layout, and stereo/mono phase correlation. [read, external_audio_engine]"""
        return await _run(
            "qa_check_channels",
            "read",
            lambda: measure_stereo_phase(runtime.resolve_workspace_audio(path)),
            arguments={"path": path},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def qa_check_sample_rate(path: str, expected_sample_rate: int | None = None) -> dict[str, Any]:
        """Check file sample rate against optional expected rate. [read, external_audio_engine]"""
        def _do() -> dict[str, Any]:
            meta = inspect_audio_file(runtime.resolve_workspace_audio(path))
            matches = True if expected_sample_rate is None else meta["sample_rate"] == expected_sample_rate
            return {
                "execution_route": "external_audio_engine",
                "sample_rate": meta["sample_rate"],
                "expected_sample_rate": expected_sample_rate,
                "outcome": "pass" if matches else "fail",
            }

        return await _run(
            "qa_check_sample_rate",
            "read",
            _do,
            arguments={"path": path, "expected_sample_rate": expected_sample_rate},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def qa_verify_file(path: str) -> dict[str, Any]:
        """Verify audio file existence, non-zero size, container/stream decode integrity, and SHA-256. [read, external_audio_engine]"""
        return await _run(
            "qa_verify_file",
            "read",
            lambda: inspect_audio_file(runtime.resolve_workspace_audio(path)),
            arguments={"path": path},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def qa_generate_report(
        path: str,
        expected_duration_s: float | None = None,
        expected_sample_rate: int | None = None,
        expected_channels: int | None = None,
        target_lufs: float | None = None,
        max_true_peak_dbtp: float | None = None,
    ) -> dict[str, Any]:
        """Generate full independent audio QA report with explicit pass/warning/fail outcome. [read, external_audio_engine]"""
        return await _run(
            "qa_generate_report",
            "read",
            lambda: generate_qa_report(
                runtime.resolve_workspace_audio(path),
                expected_duration_s=expected_duration_s,
                expected_sample_rate=expected_sample_rate,
                expected_channels=expected_channels,
                target_lufs=target_lufs,
                max_true_peak_dbtp=max_true_peak_dbtp,
            ),
            arguments={"path": path, "target_lufs": target_lufs},
            route_override="external_audio_engine",
        )

    # ======================================== 6.9 Workflows & External Engine

    for name, fn in [
        ("effects_apply", effects_apply),
        ("restoration_noise_reduction", restoration_noise_reduction),
        ("restoration_de_reverb", restoration_de_reverb),
        ("restoration_de_click", restoration_de_click),
        ("restoration_de_ess", restoration_de_ess),
        ("master_apply_chain", master_apply_chain),
        ("master_validate_target", master_validate_target),
        ("export_wav", export_wav),
        ("export_audio", export_audio),
        ("qa_verify_file", qa_verify_file),
        ("qa_generate_report", qa_generate_report),
    ]:
        _bind(name, fn)

    async def _step_runner(tool_name: str, step_args: dict[str, Any]) -> BridgeResponse:
        fn = dispatch.get(tool_name)
        if fn is None:
            raise ToolError(ErrorCode.UNSUPPORTED_OPERATION, f"Workflow tool '{tool_name}' is not registered.")
        return await fn(**step_args)

    @mcp.tool()
    async def workflow_run(
        template_name: str | None = None,
        steps: list[dict[str, Any]] | None = None,
        variables: dict[str, Any] | None = None,
        require_stage_approval: bool = False,
        session_id: str = "default",
    ) -> dict[str, Any]:
        """Run a multi-stage agent workflow with stage handoff manifests and optional live user approval checkpoints. [edit_copy, mutating]"""
        return await _run(
            "workflow_run",
            "edit_copy",
            lambda: runtime.workflows.run_workflow(
                client_profile=profile,
                session_id=session_id,
                step_runner=_step_runner,
                template_name=template_name,
                steps=steps,
                variables=variables,
                require_stage_approval=require_stage_approval,
            ),
            arguments={"template_name": template_name, "require_stage_approval": require_stage_approval},
        )

    @mcp.tool()
    async def workflow_get_status(workflow_id: str) -> dict[str, Any]:
        """Get status and handoff manifests for a workflow or job ID. [read]"""
        return await _run(
            "workflow_get_status",
            "read",
            lambda: runtime.workflows.get_status(workflow_id),
            arguments={"workflow_id": workflow_id},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def workflow_cancel(workflow_id: str) -> dict[str, Any]:
        """Cancel a queued or waiting workflow/job. [edit_copy]"""
        return await _run(
            "workflow_cancel",
            "edit_copy",
            lambda: runtime.workflows.cancel(workflow_id),
            arguments={"workflow_id": workflow_id},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def workflow_approve(workflow_id: str, approval_token: str) -> dict[str, Any]:
        """Approve a paused workflow stage checkpoint and continue execution. [edit_copy]"""
        return await _run(
            "workflow_approve",
            "edit_copy",
            lambda: runtime.workflows.approve_workflow(
                workflow_id=workflow_id,
                approval_token=approval_token,
                client_profile=profile,
                step_runner=_step_runner,
            ),
            arguments={"workflow_id": workflow_id},
        )

    @mcp.tool()
    async def workflow_list_templates() -> dict[str, Any]:
        """List built-in and custom workflow templates. [read]"""
        return await _run(
            "workflow_list_templates",
            "read",
            lambda: {"templates": runtime.workflows.list_templates()},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def workflow_create_template(name: str, description: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        """Create or update a reusable workflow template referencing only allowlisted MCP tools. [write_project]"""
        return await _run(
            "workflow_create_template",
            "write_project",
            lambda: runtime.workflows.create_template(
                name=name, description=description, steps=steps, allowed_tools=set(dispatch.keys())
            ),
            arguments={"name": name, "step_count": len(steps)},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def external_audio_process(
        input_path: str,
        output_path: str,
        operation: ExternalOperation,
        params: dict[str, Any] | None = None,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Explicitly opt-in external FFmpeg audio processing (resample, convert_channels, trim, loudnorm, gain, convert_format). Strictly separate from Audio Studio. [external_processing, external_audio_engine]"""
        def _do() -> dict[str, Any]:
            inp = runtime.resolve_workspace_audio(input_path)
            out = runtime.workspace.resolve_output_path(
                output_path,
                default_dir=runtime.settings.exports_dir,
                default_name=f"{inp.stem}_{operation}{inp.suffix}",
                overwrite=overwrite,
            )
            res = run_external_audio_process(inp, out, operation=operation, params=params)
            res["_input_hashes"] = {inp.name: res["input_sha256"]}
            res["_output_hashes"] = {out.name: res["output_sha256"]}
            return res

        return await _run(
            "external_audio_process",
            "external_processing",
            _do,
            arguments={"input_path": input_path, "output_path": output_path, "operation": operation, "params": params or {}},
            destructive=overwrite,
            route_override="external_audio_engine",
        )
