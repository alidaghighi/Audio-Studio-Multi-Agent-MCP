"""MCP tools: Section 6.1 (Session), 6.2 (Files/Projects), 6.3 (Waveform), and 6.4 (Multitrack)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server.fastmcp import FastMCP

from ai_audiostudio.audio.inspect import inspect_audio_file
from ai_audiostudio.audiostudio.command_broker import StudioRuntime
from ai_audiostudio.bridge.protocol import BridgeResponse, BrowserMode

Runner = Callable[..., Awaitable[BridgeResponse]]


def register_core_tools(mcp: FastMCP, runtime: StudioRuntime, profile: str) -> dict[str, Callable[..., Awaitable[BridgeResponse]]]:
    """Register session, files/projects, waveform, and multitrack MCP tools."""
    dispatch: dict[str, Callable[..., Awaitable[BridgeResponse]]] = {}

    async def _run(
        operation: str,
        scope: str,
        handler: Callable[[], Any],
        *,
        arguments: dict[str, Any] | None = None,
        mutating_browser: bool = False,
        destructive: bool = False,
        confirmation_token: str | None = None,
        session_id: str = "default",
        route_override: Any = None,
    ) -> dict[str, Any]:
        resp = await runtime.coordinator.execute(
            operation=operation,
            client_profile=profile,
            required_scope=scope,
            handler=handler,
            arguments=arguments,
            session_id=session_id,
            mutating_browser=mutating_browser,
            destructive=destructive,
            confirmation_token=confirmation_token,
            route_override=route_override,
        )
        return resp.model_dump()

    def _bind(name: str, fn: Callable[..., Awaitable[dict[str, Any]]]) -> None:
        async def _wrap(**kwargs: Any) -> BridgeResponse:
            data = await fn(**kwargs)
            return BridgeResponse(**data)

        dispatch[name] = _wrap

    # ======================================================= 6.1 Session Tools

    @mcp.tool()
    async def audiostudio_get_status() -> dict[str, Any]:
        """Get live HeyPuter Audio Studio connection, browser mode, active doc, and lock status. [read, non-mutating, audio_studio_native_api]"""
        return await _run("audiostudio_get_status", "read", runtime.session_ops.get_status)

    @mcp.tool()
    async def audiostudio_get_version_info() -> dict[str, Any]:
        """Return MCP server version, host platform, pinned upstream commit SHA, and Chromium version. [read, non-mutating, audio_studio_native_api]"""
        return await _run("audiostudio_get_version_info", "read", runtime.session_ops.get_version_info)

    @mcp.tool()
    async def audiostudio_get_capabilities() -> dict[str, Any]:
        """Return the audited capability matrix pinned to the upstream Audio Studio commit. [read, non-mutating, audio_studio_native_api]"""
        return await _run("audiostudio_get_capabilities", "read", runtime.session_ops.get_capabilities)

    @mcp.tool()
    async def audiostudio_launch(headless: bool | None = None, session_id: str = "default") -> dict[str, Any]:
        """Start unmodified local Audio Studio on 127.0.0.1 and launch headed Chromium by default (headless is opt-in). [browser_ui_automation, mutating]"""
        return await _run(
            "audiostudio_launch",
            "browser_ui_automation",
            lambda: runtime.session_ops.launch(headless=headless, session_id=session_id),
            arguments={"headless": headless, "session_id": session_id},
            mutating_browser=True,
            session_id=session_id,
        )

    @mcp.tool()
    async def audiostudio_attach_browser(cdp_url: str) -> dict[str, Any]:
        """Attach to a dedicated local loopback (127.0.0.1) Chromium CDP endpoint. [browser_ui_automation, mutating]"""
        return await _run(
            "audiostudio_attach_browser",
            "browser_ui_automation",
            lambda: runtime.session_ops.attach_browser(cdp_url),
            arguments={"cdp_url": cdp_url},
            mutating_browser=True,
        )

    @mcp.tool()
    async def audiostudio_disconnect(stop_server: bool = False) -> dict[str, Any]:
        """Disconnect managed Playwright Chromium context and optionally stop managed Vite server. [browser_ui_automation, mutating]"""
        return await _run(
            "audiostudio_disconnect",
            "browser_ui_automation",
            lambda: runtime.session_ops.disconnect(stop_server=stop_server),
            arguments={"stop_server": stop_server},
            mutating_browser=True,
        )

    @mcp.tool()
    async def audiostudio_set_browser_mode(mode: BrowserMode) -> dict[str, Any]:
        """Switch browser mode between headed (default live editing) and headless (opt-in CI/tests) while idle. [browser_ui_automation, mutating]"""
        return await _run(
            "audiostudio_set_browser_mode",
            "browser_ui_automation",
            lambda: runtime.session_ops.set_browser_mode(mode),
            arguments={"mode": mode},
            mutating_browser=True,
        )

    @mcp.tool()
    async def audiostudio_set_live_pacing(pacing_ms: int) -> dict[str, Any]:
        """Set optional delay (0-5000 ms) between visible UI actions for comfortable live observation. [browser_ui_automation]"""
        return await _run(
            "audiostudio_set_live_pacing",
            "browser_ui_automation",
            lambda: runtime.session_ops.set_live_pacing(pacing_ms),
            arguments={"pacing_ms": pacing_ms},
        )

    @mcp.tool()
    async def audiostudio_pause_for_user(session_id: str = "default") -> dict[str, Any]:
        """Pause agent edits (waiting_for_user) so the human user can manually edit in live headed Chromium. [browser_ui_automation]"""
        return await _run(
            "audiostudio_pause_for_user",
            "browser_ui_automation",
            lambda: runtime.session_ops.pause_for_user(session_id),
            arguments={"session_id": session_id},
            session_id=session_id,
        )

    @mcp.tool()
    async def audiostudio_resume_after_user(session_id: str = "default") -> dict[str, Any]:
        """Resume agent control after manual user editing and re-sync active document state. [browser_ui_automation]"""
        return await _run(
            "audiostudio_resume_after_user",
            "browser_ui_automation",
            lambda: runtime.session_ops.resume_after_user(session_id),
            arguments={"session_id": session_id},
            session_id=session_id,
        )

    @mcp.tool()
    async def audiostudio_get_active_document() -> dict[str, Any]:
        """Read active AudioFile or Session metadata from unmodified Audio Studio. [read, non-mutating]"""
        return await _run("audiostudio_get_active_document", "read", runtime.session_ops.get_active_document)

    @mcp.tool()
    async def audiostudio_list_documents() -> dict[str, Any]:
        """List all open AudioFile and Multitrack Session tabs in Audio Studio with their doc IDs (e.g. f1..fN, s1). [read, non-mutating]"""
        return await _run("audiostudio_list_documents", "read", runtime.session_ops.list_documents)

    @mcp.tool()
    async def audiostudio_switch_document(doc_id: str) -> dict[str, Any]:
        """Switch the active Audio Studio tab to an already-open document by ID (e.g. 'f1', 's1') or unique open filename. [browser_ui_automation, mutating]"""
        return await _run(
            "audiostudio_switch_document",
            "browser_ui_automation",
            lambda: runtime.session_ops.switch_document(doc_id),
            arguments={"doc_id": doc_id},
            mutating_browser=True,
        )

    @mcp.tool()
    async def audiostudio_get_editor_mode() -> dict[str, Any]:
        """Return active editor mode (waveform, multitrack, or empty). [read, non-mutating]"""
        return await _run("audiostudio_get_editor_mode", "read", runtime.session_ops.get_editor_mode)

    @mcp.tool()
    async def audiostudio_get_playback_state() -> dict[str, Any]:
        """Return transport state, playhead position, loop flag, and AudioContext status. [read, non-mutating]"""
        return await _run("audiostudio_get_playback_state", "read", runtime.session_ops.get_playback_state)

    @mcp.tool()
    async def audiostudio_get_recent_errors() -> dict[str, Any]:
        """Return recent browser console errors/warnings, page errors, dialogs, and blocked external egress URLs. [read, non-mutating]"""
        return await _run("audiostudio_get_recent_errors", "read", runtime.session_ops.get_recent_errors)

    @mcp.tool()
    async def audiostudio_run_diagnostics(include_drift: bool = True) -> dict[str, Any]:
        """Run upstream-integrity, local server, browser WebGL2/AudioWorklet, and UI drift diagnostics. [read, non-mutating]"""
        return await _run(
            "audiostudio_run_diagnostics",
            "read",
            lambda: runtime.session_ops.run_diagnostics(include_drift=include_drift),
            arguments={"include_drift": include_drift},
        )

    @mcp.tool()
    async def audiostudio_verify_upstream_integrity() -> dict[str, Any]:
        """Verify zero modifications in upstream HeyPuter Audio Studio via git status and SHA-256 manifest. [read, external_audio_engine]"""
        return await _run(
            "audiostudio_verify_upstream_integrity",
            "read",
            runtime.session_ops.verify_upstream_integrity,
        )

    # ============================================= 6.2 Files & Project Tools

    @mcp.tool()
    async def audio_inspect_file(path: str) -> dict[str, Any]:
        """Inspect a workspace audio file read-only via ffprobe and Python (codec, rate, channels, duration, peak, RMS, SHA-256). [read, external_audio_engine]"""
        return await _run(
            "audio_inspect_file",
            "read",
            lambda: inspect_audio_file(runtime.resolve_workspace_audio(path)),
            arguments={"path": path},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def audio_list_workspace_files(subdir: str = "all") -> dict[str, Any]:
        """List files inside configured workspace roots (projects, exports, backups, temp, or all). [read, external_audio_engine]"""
        return await _run(
            "audio_list_workspace_files",
            "read",
            lambda: {"files": runtime.workspace.list_files(subdir)},
            arguments={"subdir": subdir},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def audiostudio_open_audio(path: str, use_working_copy: bool = True) -> dict[str, Any]:
        """Copy source audio to a working copy (protecting original) and open it inside Audio Studio via file bridge. [edit_copy, mutating, audio_studio_ui_automation]"""
        return await _run(
            "audiostudio_open_audio",
            "edit_copy",
            lambda: runtime.session_ops.open_audio(path, use_working_copy=use_working_copy),
            arguments={"path": path, "use_working_copy": use_working_copy},
            mutating_browser=True,
        )

    @mcp.tool()
    async def audiostudio_open_project(path: str) -> dict[str, Any]:
        """Open a local Audio Studio multitrack session archive (.zip or .asesx) via file bridge. [edit_copy, mutating, audio_studio_ui_automation]"""
        return await _run(
            "audiostudio_open_project",
            "edit_copy",
            lambda: runtime.session_ops.open_project(path),
            arguments={"path": path},
            mutating_browser=True,
        )

    @mcp.tool()
    async def audiostudio_create_project(
        name: str = "Untitled Session",
        template: str = "none",
        sample_rate: int = 48000,
        bit_depth: int = 32,
        master_channels: int = 2,
    ) -> dict[str, Any]:
        """Create a new Multitrack Session inside Audio Studio (templates: none, podcast, voiceover, music). [edit_copy, mutating, audio_studio_ui_automation]"""
        return await _run(
            "audiostudio_create_project",
            "edit_copy",
            lambda: runtime.session_ops.create_project(
                name=name,
                template=template,
                sample_rate=sample_rate,
                bit_depth=bit_depth,
                master_channels=master_channels,
            ),
            arguments={"name": name, "template": template, "sample_rate": sample_rate, "bit_depth": bit_depth, "master_channels": master_channels},
            mutating_browser=True,
        )

    @mcp.tool()
    async def audiostudio_save_project(
        output_path: str | None = None,
        overwrite: bool = False,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Save active Multitrack Session offline as a .zip project archive with automatic pre-save backup. [write_project, mutating]"""
        return await _run(
            "audiostudio_save_project",
            "write_project",
            lambda: runtime.session_ops.save_project(output_path=output_path, overwrite=overwrite),
            arguments={"output_path": output_path, "overwrite": overwrite},
            mutating_browser=True,
            destructive=overwrite,
            confirmation_token=confirmation_token,
        )

    @mcp.tool()
    async def audiostudio_save_project_as(
        output_path: str,
        overwrite: bool = False,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Save active Multitrack Session to a new workspace .zip path. [write_project, mutating]"""
        return await _run(
            "audiostudio_save_project_as",
            "write_project",
            lambda: runtime.session_ops.save_project_as(output_path, overwrite=overwrite),
            arguments={"output_path": output_path, "overwrite": overwrite},
            mutating_browser=True,
            destructive=overwrite,
            confirmation_token=confirmation_token,
        )

    @mcp.tool()
    async def audiostudio_close_document(force: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        """Close active document in Audio Studio (requires confirmation/force if dirty). [edit_copy, mutating]"""
        return await _run(
            "audiostudio_close_document",
            "edit_copy",
            lambda: runtime.session_ops.close_document(force=force),
            arguments={"force": force},
            mutating_browser=True,
            confirmation_token=confirmation_token,
        )

    @mcp.tool()
    async def audiostudio_get_project_info() -> dict[str, Any]:
        """List all open AudioFile and Session documents inside Audio Studio. [read, non-mutating]"""
        return await _run("audiostudio_get_project_info", "read", runtime.session_ops.get_project_info)

    @mcp.tool()
    async def audiostudio_create_backup(path: str, label: str = "checkpoint") -> dict[str, Any]:
        """Create a timestamped SHA-256 verified backup in <INSTALL_ROOT>/backups/. [write_project, external_audio_engine]"""
        return await _run(
            "audiostudio_create_backup",
            "write_project",
            lambda: runtime.session_ops.create_backup(path, label=label),
            arguments={"path": path, "label": label},
            route_override="external_audio_engine",
        )

    @mcp.tool()
    async def audiostudio_get_metadata() -> dict[str, Any]:
        """Read BWF/iXML/ID3/RIFF/Cart/XMP metadata tags from active audio file. [read, non-mutating]"""
        return await _run("audiostudio_get_metadata", "read", runtime.session_ops.get_metadata)

    @mcp.tool()
    async def audiostudio_set_metadata(fields: dict[str, str]) -> dict[str, Any]:
        """Set metadata tags (title, artist, album, comment, bextDescription, etc.) as an undoable edit. [edit_copy, mutating]"""
        return await _run(
            "audiostudio_set_metadata",
            "edit_copy",
            lambda: runtime.session_ops.set_metadata(fields),
            arguments={"fields": fields},
            mutating_browser=True,
        )

    # ============================================= 6.3 Waveform Editing Tools

    @mcp.tool()
    async def waveform_get_selection() -> dict[str, Any]:
        """Read current waveform time selection and cursor position. [read, waveform]"""
        return await _run("waveform_get_selection", "read", runtime.waveform_ops.get_selection)

    @mcp.tool()
    async def waveform_set_selection(
        start_seconds: float | None = None,
        end_seconds: float | None = None,
        start_frame: int | None = None,
        end_frame: int | None = None,
        channels: list[bool] | None = None,
    ) -> dict[str, Any]:
        """Set waveform time selection in seconds or frames. [edit_copy, mutating, waveform]"""
        return await _run(
            "waveform_set_selection",
            "edit_copy",
            lambda: runtime.waveform_ops.set_selection(
                start_seconds=start_seconds,
                end_seconds=end_seconds,
                start_frame=start_frame,
                end_frame=end_frame,
                channels=channels,
            ),
            arguments={"start_seconds": start_seconds, "end_seconds": end_seconds, "start_frame": start_frame, "end_frame": end_frame},
            mutating_browser=True,
        )

    @mcp.tool()
    async def waveform_select_all() -> dict[str, Any]:
        """Select entire active waveform document. [edit_copy, mutating, waveform]"""
        return await _run("waveform_select_all", "edit_copy", runtime.waveform_ops.select_all, mutating_browser=True)

    @mcp.tool()
    async def waveform_cut() -> dict[str, Any]:
        """Cut active waveform selection to clipboard. [edit_copy, mutating, waveform]"""
        return await _run("waveform_cut", "edit_copy", runtime.waveform_ops.cut, mutating_browser=True)

    @mcp.tool()
    async def waveform_copy() -> dict[str, Any]:
        """Copy active waveform selection to clipboard. [edit_copy, mutating, waveform]"""
        return await _run("waveform_copy", "edit_copy", runtime.waveform_ops.copy, mutating_browser=True)

    @mcp.tool()
    async def waveform_paste() -> dict[str, Any]:
        """Paste audio clipboard at cursor/selection in active waveform. [edit_copy, mutating, waveform]"""
        return await _run("waveform_paste", "edit_copy", runtime.waveform_ops.paste, mutating_browser=True)

    @mcp.tool()
    async def waveform_delete_selection() -> dict[str, Any]:
        """Delete selected range from active waveform. [edit_copy, mutating, waveform]"""
        return await _run("waveform_delete_selection", "edit_copy", runtime.waveform_ops.delete_selection, mutating_browser=True)

    @mcp.tool()
    async def waveform_trim() -> dict[str, Any]:
        """Crop active waveform to current selection (edit.crop). [edit_copy, mutating, waveform]"""
        return await _run("waveform_trim", "edit_copy", runtime.waveform_ops.trim, mutating_browser=True)

    @mcp.tool()
    async def waveform_split() -> dict[str, Any]:
        """Unsupported in Waveform mode: returns UNSUPPORTED_OPERATION with Multitrack/Marker alternatives. [unsupported]"""
        return await _run("waveform_split", "edit_copy", runtime.waveform_ops.split, mutating_browser=False)

    @mcp.tool()
    async def waveform_join(append_path: str, to_new: bool = False) -> dict[str, Any]:
        """Append another local audio file to the active waveform (File > Open Append). [edit_copy, mutating, waveform]"""
        return await _run(
            "waveform_join",
            "edit_copy",
            lambda: runtime.waveform_ops.join(append_path, to_new=to_new),
            arguments={"append_path": append_path, "to_new": to_new},
            mutating_browser=True,
        )

    @mcp.tool()
    async def waveform_insert_silence(seconds: float) -> dict[str, Any]:
        """Insert silence of exact duration (seconds) at cursor/selection. [edit_copy, mutating, waveform]"""
        return await _run(
            "waveform_insert_silence",
            "edit_copy",
            lambda: runtime.waveform_ops.insert_silence(seconds),
            arguments={"seconds": seconds},
            mutating_browser=True,
        )

    @mcp.tool()
    async def waveform_adjust_gain(gain_db: float, right_gain_db: float | None = None) -> dict[str, Any]:
        """Adjust gain (dB) on selection or whole waveform using Audio Studio's native Amplify DSP (fx.amplify). [edit_copy, mutating, waveform]"""
        return await _run(
            "waveform_adjust_gain",
            "edit_copy",
            lambda: runtime.waveform_ops.adjust_gain(gain_db, right_gain_db=right_gain_db),
            arguments={"gain_db": gain_db, "right_gain_db": right_gain_db},
            mutating_browser=True,
        )

    @mcp.tool()
    async def waveform_fade_in(curve: float = 0.0) -> dict[str, Any]:
        """Apply native Fade In (fx.fadeIn) to selection or whole waveform. [edit_copy, mutating, waveform]"""
        return await _run(
            "waveform_fade_in",
            "edit_copy",
            lambda: runtime.waveform_ops.fade_in(curve),
            arguments={"curve": curve},
            mutating_browser=True,
        )

    @mcp.tool()
    async def waveform_fade_out(curve: float = 0.0) -> dict[str, Any]:
        """Apply native Fade Out (fx.fadeOut) to selection or whole waveform. [edit_copy, mutating, waveform]"""
        return await _run(
            "waveform_fade_out",
            "edit_copy",
            lambda: runtime.waveform_ops.fade_out(curve),
            arguments={"curve": curve},
            mutating_browser=True,
        )

    @mcp.tool()
    async def waveform_reverse() -> dict[str, Any]:
        """Reverse audio in selection or whole waveform (fx.reverse). [edit_copy, mutating, waveform]"""
        return await _run("waveform_reverse", "edit_copy", runtime.waveform_ops.reverse, mutating_browser=True)

    @mcp.tool()
    async def waveform_change_tempo(ratio: float = 1.0, preserve_pitch: bool = True) -> dict[str, Any]:
        """Change playback tempo using Audio Studio Rust WASM Stretch and Pitch (fx.stretchPitch). [edit_copy, mutating, waveform]"""
        return await _run(
            "waveform_change_tempo",
            "edit_copy",
            lambda: runtime.waveform_ops.change_tempo(ratio=ratio, preserve_pitch=preserve_pitch),
            arguments={"ratio": ratio, "preserve_pitch": preserve_pitch},
            mutating_browser=True,
        )

    @mcp.tool()
    async def waveform_change_pitch(semitones: float = 0.0, cents: float = 0.0, preserve_formants: bool = False) -> dict[str, Any]:
        """Shift pitch in semitones/cents using Audio Studio Pitch Shifter (fx.pitchShifter). [edit_copy, mutating, waveform]"""
        return await _run(
            "waveform_change_pitch",
            "edit_copy",
            lambda: runtime.waveform_ops.change_pitch(semitones=semitones, cents=cents, preserve_formants=preserve_formants),
            arguments={"semitones": semitones, "cents": cents, "preserve_formants": preserve_formants},
            mutating_browser=True,
        )

    @mcp.tool()
    async def waveform_undo() -> dict[str, Any]:
        """Undo last edit step in active document (edit.undo). [edit_copy, mutating]"""
        return await _run("waveform_undo", "edit_copy", runtime.waveform_ops.undo, mutating_browser=True)

    @mcp.tool()
    async def waveform_redo() -> dict[str, Any]:
        """Redo last undone edit step in active document (edit.redo). [edit_copy, mutating]"""
        return await _run("waveform_redo", "edit_copy", runtime.waveform_ops.redo, mutating_browser=True)

    # ============================================= 6.4 Multitrack Tools

    @mcp.tool()
    async def multitrack_get_session() -> dict[str, Any]:
        """Get active Multitrack Session properties (rate, tempo, master, counts). [read, multitrack]"""
        return await _run("multitrack_get_session", "read", runtime.multitrack_ops.get_session)

    @mcp.tool()
    async def multitrack_get_tracks() -> dict[str, Any]:
        """List all tracks, buses, routing, and master strip in active Multitrack Session. [read, multitrack]"""
        return await _run("multitrack_get_tracks", "read", runtime.multitrack_ops.get_tracks)

    @mcp.tool()
    async def multitrack_get_clips() -> dict[str, Any]:
        """List all clips with timeline start, length, gain, and fades in active session. [read, multitrack]"""
        return await _run("multitrack_get_clips", "read", runtime.multitrack_ops.get_clips)

    @mcp.tool()
    async def multitrack_create_track(track_type: str = "audio", channels: int = 2, count: int = 1, name: str | None = None) -> dict[str, Any]:
        """Create audio or bus track(s) in active Multitrack Session (mt.addTracks). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_create_track",
            "edit_copy",
            lambda: runtime.multitrack_ops.create_track(track_type=track_type, channels=channels, count=count, name=name),
            arguments={"track_type": track_type, "channels": channels, "count": count, "name": name},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_delete_track(track_id: str) -> dict[str, Any]:
        """Delete a non-master track by ID (mt.deleteTrack). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_delete_track",
            "edit_copy",
            lambda: runtime.multitrack_ops.delete_track(track_id),
            arguments={"track_id": track_id},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_rename_track(track_id: str, name: str) -> dict[str, Any]:
        """Rename a track by ID (mt.renameTrack). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_rename_track",
            "edit_copy",
            lambda: runtime.multitrack_ops.rename_track(track_id, name),
            arguments={"track_id": track_id, "name": name},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_set_track_volume(track_id: str, volume_db: float) -> dict[str, Any]:
        """Set track or master volume in dB (-96..+15 dB) via TrackControls. [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_set_track_volume",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_track_volume(track_id, volume_db),
            arguments={"track_id": track_id, "volume_db": volume_db},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_set_track_pan(track_id: str, pan: float) -> dict[str, Any]:
        """Set track stereo pan (-100 left to +100 right). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_set_track_pan",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_track_pan(track_id, pan),
            arguments={"track_id": track_id, "pan": pan},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_set_track_mute(track_id: str, muted: bool) -> dict[str, Any]:
        """Mute or unmute a track in active session. [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_set_track_mute",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_track_mute(track_id, muted),
            arguments={"track_id": track_id, "muted": muted},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_set_track_solo(track_id: str, solo: bool) -> dict[str, Any]:
        """Solo or unsolo a track in active session. [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_set_track_solo",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_track_solo(track_id, solo),
            arguments={"track_id": track_id, "solo": solo},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_set_track_output(track_id: str, output: str) -> dict[str, Any]:
        """Route track output to 'master' or a bus track ID (cycle-checked). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_set_track_output",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_track_output(track_id, output),
            arguments={"track_id": track_id, "output": output},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_add_clip(
        audio_path: str | None = None,
        doc_id: str | None = None,
        track_id: str | None = None,
        start_seconds: float = 0.0,
    ) -> dict[str, Any]:
        """Insert a clip onto a multitrack track from either a local workspace/allowed-media file (audio_path) OR an already-open Audio Studio document ID/filename (doc_id, e.g. 'f1'). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_add_clip",
            "edit_copy",
            lambda: runtime.multitrack_ops.add_clip(
                audio_path, doc_id=doc_id, track_id=track_id, start_seconds=start_seconds
            ),
            arguments={"audio_path": audio_path, "doc_id": doc_id, "track_id": track_id, "start_seconds": start_seconds},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_move_clip(clip_id: str, start_seconds: float | None = None, track_id: str | None = None) -> dict[str, Any]:
        """Move clip to a new start time (seconds) and/or target track. [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_move_clip",
            "edit_copy",
            lambda: runtime.multitrack_ops.move_clip(clip_id, start_seconds=start_seconds, track_id=track_id),
            arguments={"clip_id": clip_id, "start_seconds": start_seconds, "track_id": track_id},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_trim_clip(clip_id: str, start_seconds: float, end_seconds: float) -> dict[str, Any]:
        """Trim clip to time range [start_seconds, end_seconds]. [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_trim_clip",
            "edit_copy",
            lambda: runtime.multitrack_ops.trim_clip(clip_id, start_seconds=start_seconds, end_seconds=end_seconds),
            arguments={"clip_id": clip_id, "start_seconds": start_seconds, "end_seconds": end_seconds},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_split_clip(clip_id: str, at_seconds: float) -> dict[str, Any]:
        """Split a multitrack clip at at_seconds (clip.split). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_split_clip",
            "edit_copy",
            lambda: runtime.multitrack_ops.split_clip(clip_id, at_seconds=at_seconds),
            arguments={"clip_id": clip_id, "at_seconds": at_seconds},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_delete_clip(clip_id: str) -> dict[str, Any]:
        """Delete a clip from active multitrack session. [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_delete_clip",
            "edit_copy",
            lambda: runtime.multitrack_ops.delete_clip(clip_id),
            arguments={"clip_id": clip_id},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_set_clip_gain(clip_id: str, gain_db: float) -> dict[str, Any]:
        """Set clip gain (-48..+24 dB) via Audio Studio Clip Gain dialog. [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_set_clip_gain",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_clip_gain(clip_id, gain_db),
            arguments={"clip_id": clip_id, "gain_db": gain_db},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_set_clip_fades(
        clip_id: str,
        fade_in_mode: str | None = None,
        fade_out_mode: str | None = None,
        curve: str | None = None,
    ) -> dict[str, Any]:
        """Configure clip fade-in/fade-out mode (none, fade, crossfade) and curve (linear, log, cosine). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_set_clip_fades",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_clip_fades(
                clip_id, fade_in_mode=fade_in_mode, fade_out_mode=fade_out_mode, curve=curve
            ),
            arguments={"clip_id": clip_id, "fade_in_mode": fade_in_mode, "fade_out_mode": fade_out_mode, "curve": curve},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_set_automation(
        track_id: str,
        param: str = "volume",
        mode: str = "read",
        points: list[dict[str, float]] | None = None,
        clear: bool = False,
    ) -> dict[str, Any]:
        """Set track automation mode and keyframes ([{seconds, value}]). [edit_copy, mutating, multitrack]"""
        return await _run(
            "multitrack_set_automation",
            "edit_copy",
            lambda: runtime.multitrack_ops.set_automation(
                track_id, param=param, mode=mode, points=points, clear=clear
            ),
            arguments={"track_id": track_id, "param": param, "mode": mode, "clear": clear},
            mutating_browser=True,
        )

    @mcp.tool()
    async def multitrack_get_timeline() -> dict[str, Any]:
        """Return full multitrack session timeline summary (session, tracks, clips). [read, multitrack]"""
        return await _run("multitrack_get_timeline", "read", runtime.multitrack_ops.get_timeline)

    @mcp.tool()
    async def multitrack_render_mix(
        scope: str = "all",
        export_path: str | None = None,
        format_id: str = "wav",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Mixdown multitrack session to Waveform document and optionally export + QA-validate. [export, mutating, multitrack]"""
        return await _run(
            "multitrack_render_mix",
            "export",
            lambda: runtime.multitrack_ops.render_mix(
                scope=scope, export_path=export_path, format_id=format_id, overwrite=overwrite
            ),
            arguments={"scope": scope, "export_path": export_path, "format_id": format_id},
            mutating_browser=True,
            destructive=overwrite,
        )

    @mcp.tool()
    async def multitrack_export_stems(
        include_master: bool = True,
        track_names: list[str] | None = None,
        format_id: str = "wav",
        base_name: str = "session_mixdown",
    ) -> dict[str, Any]:
        """Export master and/or individual multitrack stems via Export Multitrack Mixdown dialog. [export, mutating, multitrack]"""
        return await _run(
            "multitrack_export_stems",
            "export",
            lambda: runtime.multitrack_ops.export_stems(
                include_master=include_master, track_names=track_names, format_id=format_id, base_name=base_name
            ),
            arguments={"include_master": include_master, "track_names": track_names, "format_id": format_id, "base_name": base_name},
            mutating_browser=True,
        )

    # Bind functions into workflow dispatch table
    for name, fn in [
        ("audiostudio_open_audio", audiostudio_open_audio),
        ("audiostudio_list_documents", audiostudio_list_documents),
        ("audiostudio_switch_document", audiostudio_switch_document),
        ("audiostudio_create_project", audiostudio_create_project),
        ("audiostudio_save_project", audiostudio_save_project),
        ("waveform_set_selection", waveform_set_selection),
        ("waveform_select_all", waveform_select_all),
        ("waveform_trim", waveform_trim),
        ("waveform_adjust_gain", waveform_adjust_gain),
        ("waveform_fade_in", waveform_fade_in),
        ("waveform_fade_out", waveform_fade_out),
        ("waveform_reverse", waveform_reverse),
        ("waveform_insert_silence", waveform_insert_silence),
        ("multitrack_create_track", multitrack_create_track),
        ("multitrack_add_clip", multitrack_add_clip),
        ("multitrack_render_mix", multitrack_render_mix),
        ("audio_inspect_file", audio_inspect_file),
    ]:
        _bind(name, fn)

    return dispatch
