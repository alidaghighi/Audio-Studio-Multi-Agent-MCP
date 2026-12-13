"""Allowlisted Multitrack editing, track/clip routing, automation, mixdown, and stem export operations."""

from __future__ import annotations

from typing import Any

from ai_audiostudio.audio.inspect import inspect_audio_file
from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.file_bridge import FileBridge
from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.workspace import WorkspaceManager


class MultitrackOps:
    def __init__(
        self,
        *,
        browser: BrowserManager,
        file_bridge: FileBridge,
        workspace: WorkspaceManager,
    ) -> None:
        self.browser = browser
        self.file_bridge = file_bridge
        self.workspace = workspace

    async def _require_session(self) -> dict[str, Any]:
        info = await self.browser.eval_internal(
            """() => {
                const d = window.as?.active;
                if (!d || d.kind !== 'session') return null;
                const s = d.state;
                return {
                    id: d.id,
                    name: d.name,
                    sampleRate: d.sampleRate,
                    bitDepth: s.bitDepth,
                    tempo: s.tempo,
                    beatsPerBar: s.beatsPerBar,
                    length: d.length,
                    duration: d.duration,
                    cursor: d.cursor,
                    selectedTrack: d.selectedTrack,
                    selectedClips: [...(d.selectedClips || [])],
                    master: {
                        id: s.master.id,
                        name: s.master.name,
                        channels: s.master.channels,
                        volume: s.master.volume,
                        mute: s.master.mute,
                    },
                    trackCount: s.tracks.length,
                    clipCount: s.clips.length,
                };
            }"""
        )
        if not info:
            raise ToolError(
                ErrorCode.INVALID_ARGUMENT,
                "Active document is not a Multitrack Session. Call audiostudio_create_project or audiostudio_open_project first.",
            )
        return info

    async def get_session(self) -> dict[str, Any]:
        return await self._require_session()

    async def get_tracks(self) -> dict[str, Any]:
        await self._require_session()
        return await self.browser.eval_internal(
            """() => {
                const s = window.as.active.state;
                return {
                    tracks: s.tracks.map(t => ({
                        id: t.id,
                        name: t.name,
                        type: t.type,
                        channels: t.channels,
                        volume: t.volume,
                        pan: t.pan,
                        mute: Boolean(t.mute),
                        solo: Boolean(t.solo),
                        output: t.output || 'master',
                        mode: t.mode || 'read',
                        fxCount: (t.fx || []).filter(Boolean).length,
                    })),
                    master: {
                        id: s.master.id,
                        name: s.master.name,
                        type: 'master',
                        channels: s.master.channels,
                        volume: s.master.volume,
                        mute: Boolean(s.master.mute),
                        fxCount: (s.master.fx || []).filter(Boolean).length,
                    },
                };
            }"""
        )

    async def get_clips(self) -> dict[str, Any]:
        await self._require_session()
        return await self.browser.eval_internal(
            """() => {
                const d = window.as.active;
                const sr = d.sampleRate;
                return {
                    sampleRate: sr,
                    clips: d.state.clips.map(c => ({
                        id: c.id,
                        trackId: c.trackId,
                        sourceId: c.sourceId,
                        name: c.name,
                        startFrame: c.start,
                        startSeconds: Number((c.start / sr).toFixed(4)),
                        offsetFrame: c.offset,
                        lengthFrames: c.length,
                        durationSeconds: Number((c.length / sr).toFixed(4)),
                        gainDb: c.gain || 0,
                        mute: Boolean(c.mute),
                        locked: Boolean(c.locked),
                        fadeIn: c.fadeIn,
                        fadeOut: c.fadeOut,
                    })),
                };
            }"""
        )

    async def create_track(self, *, track_type: str = "audio", channels: int = 2, count: int = 1, name: str | None = None) -> dict[str, Any]:
        await self._require_session()
        if track_type not in ("audio", "bus"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "track_type must be 'audio' or 'bus'.")
        if channels not in (1, 2, 6):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "channels must be 1, 2, or 6.")
        args = {"audio": {"count": count, "channels": channels}} if track_type == "audio" else {"bus": {"count": count, "channels": channels}}
        res = await self.browser.run_command("mt.addTracks", args)
        if res.get("error"):
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Failed creating track: {res['error']}")
        if name and count == 1:
            sel_id = await self.browser.eval_internal("() => window.as.active.selectedTrack")
            if sel_id:
                await self.browser.run_command("mt.renameTrack", {"id": sel_id, "name": name})
        return await self.get_tracks()

    async def delete_track(self, track_id: str) -> dict[str, Any]:
        await self._require_session()
        res = await self.browser.run_command("mt.deleteTrack", {"id": track_id})
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Cannot delete track '{track_id}': {res['error']}")
        return await self.get_tracks()

    async def rename_track(self, track_id: str, name: str) -> dict[str, Any]:
        await self._require_session()
        res = await self.browser.run_command("mt.renameTrack", {"id": track_id, "name": name})
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Cannot rename track '{track_id}': {res['error']}")
        return await self.get_tracks()

    async def set_track_volume(self, track_id: str, volume_db: float) -> dict[str, Any]:
        await self._require_session()
        if not (-96.0 <= volume_db <= 15.0):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "volume_db must be between -96 and +15 dB.")
        res = await self.browser.eval_internal(
            """({ id, v }) => {
                const d = window.as.active;
                if (!d.controls) return { error: 'NO_TRACK_CONTROLS' };
                d.controls.set(id, 'volume', v, 'change');
                const t = d.state.tracks.find(x => x.id === id) || (d.state.master.id === id ? d.state.master : null);
                return t ? { ok: true, id: t.id, volume: t.volume } : { error: 'TRACK_NOT_FOUND' };
            }""",
            {"id": track_id, "v": volume_db},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Track volume failed: {res['error']}")
        return res

    async def set_track_pan(self, track_id: str, pan: float) -> dict[str, Any]:
        await self._require_session()
        if not (-100.0 <= pan <= 100.0):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "pan must be between -100 (left) and +100 (right).")
        res = await self.browser.eval_internal(
            """({ id, v }) => {
                const d = window.as.active;
                if (!d.controls) return { error: 'NO_TRACK_CONTROLS' };
                d.controls.set(id, 'pan', v, 'change');
                const t = d.state.tracks.find(x => x.id === id);
                return t ? { ok: true, id: t.id, pan: t.pan } : { error: 'TRACK_NOT_FOUND' };
            }""",
            {"id": track_id, "v": pan},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Track pan failed: {res['error']}")
        return res

    async def set_track_mute(self, track_id: str, muted: bool) -> dict[str, Any]:
        await self._require_session()
        res = await self.browser.eval_internal(
            """({ id, v }) => {
                const d = window.as.active;
                d.controls.toggle(id, 'mute', Boolean(v));
                const t = d.state.tracks.find(x => x.id === id) || (d.state.master.id === id ? d.state.master : null);
                return t ? { ok: true, id: t.id, mute: Boolean(t.mute) } : { error: 'TRACK_NOT_FOUND' };
            }""",
            {"id": track_id, "v": muted},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Track mute failed: {res['error']}")
        return res

    async def set_track_solo(self, track_id: str, solo: bool) -> dict[str, Any]:
        await self._require_session()
        res = await self.browser.eval_internal(
            """({ id, v }) => {
                const d = window.as.active;
                d.controls.toggle(id, 'solo', Boolean(v));
                const t = d.state.tracks.find(x => x.id === id);
                return t ? { ok: true, id: t.id, solo: Boolean(t.solo) } : { error: 'TRACK_NOT_FOUND' };
            }""",
            {"id": track_id, "v": solo},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Track solo failed: {res['error']}")
        return res

    async def set_track_output(self, track_id: str, output: str) -> dict[str, Any]:
        await self._require_session()
        res = await self.browser.run_command("mt.setTrackOutput", {"id": track_id, "output": output})
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Set track output failed: {res['error']}")
        return await self.get_tracks()

    async def add_clip(
        self,
        audio_path: str | None = None,
        *,
        doc_id: str | None = None,
        track_id: str | None = None,
        start_seconds: float = 0.0,
    ) -> dict[str, Any]:
        if not audio_path and not doc_id:
            raise ToolError(
                ErrorCode.INVALID_ARGUMENT,
                "Provide either 'audio_path' (local workspace/media file) or 'doc_id' (already-open Audio Studio document ID like 'f1').",
            )
        sess = await self._require_session()
        sess_id = sess["id"]
        sr = sess["sampleRate"]
        start_frame = max(0, int(round(start_seconds * sr)))

        input_hashes: dict[str, str] = {}
        resolved_doc_id: str
        if doc_id:
            resolved_doc_id = doc_id.strip()
        else:
            assert audio_path is not None
            src = self.workspace.resolve_input_file(audio_path, allow_audio=True, allow_project=False)
            working, src_hash = self.workspace.create_working_copy(src)
            input_hashes[src.name] = src_hash
            opened = await self.file_bridge.open_local_files([working], expect_kind="audio")
            resolved_doc_id = opened["id"]

        res = await self.browser.eval_internal(
            """async ({ sessId, docId, trackId, at }) => {
                const as = window.as;
                const session = as.documents.find(d => d.id === sessId);
                let audioDoc = as.documents.find(d => d.id === docId && d.kind === 'audio');
                if (!audioDoc) {
                    const byName = as.documents.filter(d => d.name === docId && d.kind === 'audio');
                    if (byName.length === 1) audioDoc = byName[0];
                }
                if (!session) return { error: 'SESSION_NOT_FOUND' };
                if (!audioDoc) {
                    return {
                        error: 'AUDIO_DOCUMENT_NOT_FOUND',
                        available: as.documents.filter(d => d.kind === 'audio').map(d => ({ id: d.id, name: d.name })),
                    };
                }
                as.activate(session);
                if (trackId) session.selectTrack(trackId);
                session.setCursor(at);
                await as.multitrack.insertDocs(session, [audioDoc], { at });
                return { ok: true, docId: audioDoc.id, clipCount: session.state.clips.length };
            }""",
            {"sessId": sess_id, "docId": resolved_doc_id, "trackId": track_id, "at": start_frame},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Failed inserting clip: {res['error']}", details=res)
        clips = await self.get_clips()
        out: dict[str, Any] = {
            "added": True,
            "source_doc_id": res.get("docId", resolved_doc_id),
            **clips,
        }
        if input_hashes:
            out["_input_hashes"] = input_hashes
        return out

    async def move_clip(self, clip_id: str, *, start_seconds: float | None = None, track_id: str | None = None) -> dict[str, Any]:
        sess = await self._require_session()
        sr = sess["sampleRate"]
        new_start = int(round(start_seconds * sr)) if start_seconds is not None else None
        res = await self.browser.eval_internal(
            """({ clipId, newStart, trackId }) => {
                const d = window.as.active;
                const clip = d.state.clips.find(c => c.id === clipId);
                if (!clip) return { error: 'CLIP_NOT_FOUND' };
                const patch = {};
                if (newStart !== null) patch.start = Math.max(0, newStart);
                if (trackId !== null) {
                    if (!d.state.tracks.some(t => t.id === trackId)) return { error: 'TRACK_NOT_FOUND' };
                    patch.trackId = trackId;
                }
                const nextClips = d.state.clips.map(c => c.id === clipId ? { ...c, ...patch } : c);
                d.apply('Move Clip', { ...d.state, clips: nextClips }, { clips: [clipId] });
                const updated = d.state.clips.find(c => c.id === clipId);
                return { ok: true, id: updated.id, trackId: updated.trackId, startFrame: updated.start };
            }""",
            {"clipId": clip_id, "newStart": new_start, "trackId": track_id},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Move clip failed: {res['error']}")
        return res

    async def trim_clip(self, clip_id: str, *, start_seconds: float, end_seconds: float) -> dict[str, Any]:
        sess = await self._require_session()
        sr = sess["sampleRate"]
        s_frame = max(0, int(round(start_seconds * sr)))
        e_frame = max(0, int(round(end_seconds * sr)))
        if e_frame <= s_frame:
            raise ToolError(ErrorCode.INVALID_SELECTION, "end_seconds must be greater than start_seconds.")
        await self.browser.eval_internal(
            """({ clipId, s, e }) => {
                const d = window.as.active;
                d.selectClips([clipId]);
                d.setSelection(s, e);
            }""",
            {"clipId": clip_id, "s": s_frame, "e": e_frame},
        )
        res = await self.browser.run_command("clip.trimToSelection")
        if res.get("error"):
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Trim clip failed: {res['error']}")
        return await self.get_clips()

    async def split_clip(self, clip_id: str, *, at_seconds: float) -> dict[str, Any]:
        sess = await self._require_session()
        frame = max(0, int(round(at_seconds * sess["sampleRate"])))
        await self.browser.eval_internal(
            """({ clipId, frame }) => {
                const d = window.as.active;
                d.selectClips([clipId]);
                d.setCursor(frame);
            }""",
            {"clipId": clip_id, "frame": frame},
        )
        res = await self.browser.run_command("clip.split")
        if res.get("error"):
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Split clip failed: {res['error']}")
        return await self.get_clips()

    async def delete_clip(self, clip_id: str) -> dict[str, Any]:
        await self._require_session()
        await self.browser.eval_internal("(id) => window.as.active.selectClips([id])", clip_id)
        res = await self.browser.run_command("edit.delete")
        if res.get("error"):
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Delete clip failed: {res['error']}")
        return await self.get_clips()

    async def set_clip_gain(self, clip_id: str, gain_db: float) -> dict[str, Any]:
        await self._require_session()
        if not (-48.0 <= gain_db <= 24.0):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Clip gain_db must be between -48 and +24 dB.")
        page = self.browser._require_page()
        await self.browser.eval_internal("(id) => window.as.active.selectClips([id])", clip_id)
        # Open clip gain dialog via menu/command
        await self.browser.eval_internal("() => { window.as.commands.run('clip.gain'); }")
        dialog = page.locator('[role="dialog"]')
        await dialog.wait_for(state="visible", timeout=10000)
        await dialog.locator('input[aria-label="Clip gain in dB"]').fill(str(gain_db))
        await dialog.get_by_role("button", name="OK", exact=True).click()
        await dialog.wait_for(state="hidden", timeout=5000)
        return await self.get_clips()

    async def set_clip_fades(
        self,
        clip_id: str,
        *,
        fade_in_mode: str | None = None,
        fade_out_mode: str | None = None,
        curve: str | None = None,
    ) -> dict[str, Any]:
        await self._require_session()
        await self.browser.eval_internal("(id) => window.as.active.selectClips([id])", clip_id)
        mode_map = {"none": "None", "fade": "On", "crossfade": "Crossfade"}
        curve_map = {"linear": "Linear", "log": "Log", "cosine": "Cosine"}
        if fade_in_mode in mode_map:
            await self.browser.run_command(f"clip.fadeIn{mode_map[fade_in_mode]}")
        if fade_out_mode in mode_map:
            await self.browser.run_command(f"clip.fadeOut{mode_map[fade_out_mode]}")
        if curve in curve_map:
            if fade_in_mode != "none":
                await self.browser.run_command(f"clip.fadeIn{curve_map[curve]}")
            if fade_out_mode != "none":
                await self.browser.run_command(f"clip.fadeOut{curve_map[curve]}")
        return await self.get_clips()

    async def set_automation(
        self,
        track_id: str,
        *,
        param: str = "volume",
        mode: str = "read",
        points: list[dict[str, float]] | None = None,
        clear: bool = False,
    ) -> dict[str, Any]:
        sess = await self._require_session()
        sr = sess["sampleRate"]
        if mode not in ("off", "read", "write", "latch", "touch"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "mode must be off, read, write, latch, or touch.")
        await self.browser.run_command("mt.setAutomationMode", {"id": track_id, "mode": mode})
        if clear:
            await self.browser.run_command("mt.clearAutomation", {"id": track_id, "param": param})
        if points:
            for pt in points:
                frame = max(0, int(round(float(pt["seconds"]) * sr)))
                val = float(pt["value"])
                await self.browser.eval_internal(
                    """({ id, param, frame, val }) => {
                        const d = window.as.active;
                        d.setCursor(frame);
                        d.controls.set(id, param, val, 'change');
                    }""",
                    {"id": track_id, "param": param, "frame": frame, "val": val},
                )
        return await self.browser.eval_internal(
            """({ id, param }) => {
                const t = window.as.active.state.tracks.find(x => x.id === id);
                return t ? { id: t.id, mode: t.mode, param, points: t.automation?.[param] || [] } : { error: 'TRACK_NOT_FOUND' };
            }""",
            {"id": track_id, "param": param},
        )

    async def get_timeline(self) -> dict[str, Any]:
        sess = await self._require_session()
        tracks = await self.get_tracks()
        clips = await self.get_clips()
        return {"session": sess, **tracks, "clips": clips["clips"]}

    async def render_mix(
        self,
        *,
        scope: str = "all",
        export_path: str | None = None,
        format_id: str = "wav",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        await self._require_session()
        cmd_map = {"all": "mt.mixdownAll", "time": "mt.mixdownTime", "clips": "mt.mixdownClips"}
        cmd = cmd_map.get(scope)
        if not cmd:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "scope must be 'all', 'time', or 'clips'.")
        res = await self.browser.run_command(cmd)
        if res.get("error"):
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Mixdown failed: {res['error']}")

        out: dict[str, Any] = {"rendered_to_waveform": True, "document": res.get("active")}
        if export_path:
            dest = self.workspace.resolve_output_path(
                export_path,
                default_dir=self.workspace.settings.exports_dir,
                default_name=f"mixdown.{format_id}",
                overwrite=overwrite,
            )
            dl = await self.file_bridge.export_audio_via_dialog(format_id=format_id, destination=dest)
            qa = inspect_audio_file(dest)
            out["export"] = dl
            out["qa_inspection"] = qa
            out["_output_hashes"] = {dest.name: dl["output_sha256"]}
            out["_verification"] = {"decode_ok": qa["decode_ok"], "duration_s": qa["duration_s"]}
        return out

    async def export_stems(
        self,
        *,
        include_master: bool = True,
        track_names: list[str] | None = None,
        format_id: str = "wav",
        base_name: str = "session_mixdown",
    ) -> dict[str, Any]:
        await self._require_session()
        page = self.browser._require_page()
        await self.browser.assert_no_blocking_modal()

        # Launch Export Multitrack Mixdown dialog
        await self.browser.eval_internal("() => { window.as.commands.run('export.mixdownSession'); }")
        dialog = page.locator('[role="dialog"]')
        await dialog.wait_for(state="visible", timeout=15000)

        try:
            fmt_select = dialog.locator('select[aria-label="Format"]')
            await fmt_select.select_option(format_id)
            await dialog.locator('input[aria-label="File name"]').fill(f"{base_name}.{format_id}")

            await dialog.locator('button[aria-label="Change mixdown options"]').click()
            mix_page = dialog.locator('[role="group"][aria-label="Mixdown options"]')
            await mix_page.wait_for(state="visible", timeout=5000)

            master_cb = mix_page.locator('input[aria-label="Master"]')
            if await master_cb.is_checked() != include_master:
                await master_cb.click()

            if track_names is None:
                await mix_page.get_by_role("button", name="All", exact=True).click()
            else:
                await mix_page.get_by_role("button", name="None", exact=True).click()
                for tname in track_names:
                    cb = mix_page.locator(f'input[aria-label="{tname}"]')
                    if await cb.count() > 0 and not await cb.is_checked():
                        await cb.click()

            checked_count = (1 if include_master else 0) + await mix_page.locator(".io-mix-track input[type='checkbox']:checked").count()
            await mix_page.get_by_role("button", name="OK", exact=True).click()

            downloads: list[dict[str, Any]] = []
            captured = []

            def _on_dl(dl: Any) -> None:
                captured.append(dl)

            page.on("download", _on_dl)
            try:
                await dialog.get_by_role("button", name="Export", exact=True).click()
                # Wait until all expected stem downloads arrive
                for _ in range(120):
                    if len(captured) >= max(1, checked_count):
                        break
                    await page.wait_for_timeout(250)
            finally:
                page.remove_listener("download", _on_dl)

            output_hashes: dict[str, str] = {}
            for dl in captured:
                fname = dl.suggested_filename or f"{base_name}.{format_id}"
                dest = self.workspace.resolve_output_path(
                    None,
                    default_dir=self.workspace.settings.exports_dir,
                    default_name=fname,
                    overwrite=True,
                )
                staged = self.workspace.stage_path(fname)
                await dl.save_as(str(staged))
                h = self.workspace.atomic_commit(staged, dest)
                qa = inspect_audio_file(dest)
                output_hashes[dest.name] = h
                downloads.append({"path": str(dest), "sha256": h, "inspection": qa})

            return {
                "exported_count": len(downloads),
                "stems": downloads,
                "_output_hashes": output_hashes,
            }
        except Exception as exc:
            if await dialog.is_visible():
                cancel = dialog.get_by_role("button", name="Cancel", exact=True)
                if await cancel.count() > 0:
                    await cancel.click()
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Export stems failed: {exc}") from exc
