"""Allowlisted Effects, Restoration, Mixing/Mastering, Transport, Markers, and Export operations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ai_audiostudio.audio.inspect import inspect_audio_file
from ai_audiostudio.audio.qa import generate_qa_report
from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.file_bridge import FileBridge
from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.workspace import WorkspaceManager


class EffectsTransportExportOps:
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

    # --------------------------------------------------------- effects & rack

    async def effects_list_available(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const as = window.as;
                if (!as) return { effects: [] };
                const list = [];
                for (const [id, def] of as.commands.commands.entries()) {
                    if (!id.startsWith('fx.')) continue;
                    list.push({
                        command_id: id,
                        effect_id: id.slice(3),
                        label: as.commands.label(id),
                        enabled: as.commands.isEnabled(id),
                    });
                }
                list.sort((a, b) => a.effect_id.localeCompare(b.effect_id));
                return { count: list.length, effects: list };
            }"""
        )

    async def effects_get_parameters(self, effect_id: str) -> dict[str, Any]:
        # Verify effect exists in live command registry
        exists = await self.browser.eval_internal(
            "(id) => Boolean(window.as && window.as.commands.commands.has('fx.' + id))",
            effect_id,
        )
        if not exists:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Unknown Audio Studio effect id '{effect_id}'.")
        return {
            "effect_id": effect_id,
            "command_id": f"fx.{effect_id}",
            "note": "Parameters default to Audio Studio's registered effect defaults unless overridden in values dict.",
        }

    async def effects_apply(self, effect_id: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        cmd_id = effect_id if effect_id.startswith("fx.") else f"fx.{effect_id}"
        res = await self.browser.run_command(cmd_id, {"values": values} if values is not None else {})
        if res.get("error") == "UNKNOWN_COMMAND":
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Unknown Audio Studio effect '{effect_id}'.")
        if res.get("error") == "COMMAND_DISABLED":
            raise ToolError(ErrorCode.INVALID_SELECTION, f"Effect '{effect_id}' is disabled (open an audio file first).")
        if res.get("error"):
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Effect '{effect_id}' failed: {res['error']}")
        return res

    async def effects_get_rack_state(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const as = window.as;
                const d = as?.active;
                if (!d) return { active: false };
                if (d.kind === 'audio') {
                    const r = as.effectsRack?.get(d);
                    return {
                        target: 'file',
                        power: Boolean(r?.power),
                        input_db: r?.input ?? 0,
                        output_db: r?.output ?? 0,
                        mix: r?.mix ?? 1,
                        process: r?.process ?? 'selection',
                        slots: (r?.slots || []).map((s, i) => s ? { index: i, id: s.id, effect: s.effect, enabled: s.enabled !== false, values: s.values } : null).filter(Boolean),
                    };
                }
                const t = d.state.tracks.find(x => x.id === d.selectedTrack);
                return {
                    target: 'track',
                    track_id: t?.id || null,
                    slots: (t?.fx || []).map((s, i) => s ? { index: i, id: s.id, effect: s.effect, enabled: s.enabled !== false, values: s.values } : null).filter(Boolean),
                };
            }"""
        )

    async def effects_add_to_rack(self, effect_id: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        ok = await self.browser.eval_internal(
            "({ id, values }) => Boolean(window.as?.addToRack?.(id, values))",
            {"id": effect_id, "values": values or {}},
        )
        if not ok:
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Could not add '{effect_id}' to Effects Rack (check active audio file or rack slots).")
        return await self.effects_get_rack_state()

    async def effects_remove(self, slot_index: int) -> dict[str, Any]:
        res = await self.browser.eval_internal(
            """(idx) => {
                const as = window.as;
                const d = as?.active;
                if (!d || d.kind !== 'audio') return { error: 'NO_AUDIO_DOCUMENT' };
                const r = as.effectsRack.get(d);
                if (idx < 0 || idx >= r.slots.length) return { error: 'INVALID_SLOT' };
                const slots = r.slots.slice();
                slots[idx] = null;
                as.effectsRack.set({ ...r, slots }, d);
                return { ok: true };
            }""",
            slot_index,
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Cannot remove rack slot: {res['error']}")
        return await self.effects_get_rack_state()

    async def effects_reorder(self, from_index: int, to_index: int) -> dict[str, Any]:
        res = await self.browser.eval_internal(
            """({ fromIdx, toIdx }) => {
                const as = window.as;
                const d = as?.active;
                if (!d || d.kind !== 'audio') return { error: 'NO_AUDIO_DOCUMENT' };
                const r = as.effectsRack.get(d);
                if (fromIdx < 0 || toIdx < 0 || fromIdx >= r.slots.length || toIdx >= r.slots.length) return { error: 'INVALID_SLOT' };
                const slots = r.slots.slice();
                const [item] = slots.splice(fromIdx, 1);
                slots.splice(toIdx, 0, item);
                as.effectsRack.set({ ...r, slots }, d);
                return { ok: true };
            }""",
            {"fromIdx": from_index, "toIdx": to_index},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Cannot reorder rack slots: {res['error']}")
        return await self.effects_get_rack_state()

    async def effects_set_parameter(self, slot_index: int, param_id: str, value: Any) -> dict[str, Any]:
        res = await self.browser.eval_internal(
            """({ idx, k, v }) => {
                const as = window.as;
                const d = as?.active;
                if (!d || d.kind !== 'audio') return { error: 'NO_AUDIO_DOCUMENT' };
                const r = as.effectsRack.get(d);
                const slot = r.slots[idx];
                if (!slot) return { error: 'EMPTY_SLOT' };
                const slots = r.slots.slice();
                slots[idx] = { ...slot, values: { ...(slot.values || {}), [k]: v } };
                as.effectsRack.set({ ...r, slots }, d);
                return { ok: true };
            }""",
            {"idx": slot_index, "k": param_id, "v": value},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Cannot update slot parameter: {res['error']}")
        return await self.effects_get_rack_state()

    async def effects_load_preset(self, preset_name: str) -> dict[str, Any]:
        page = self.browser._require_page()
        await self.browser.run_command("fx.showRack")
        sel = page.locator('select[aria-label="Rack presets"]').first
        await sel.wait_for(state="visible", timeout=10000)
        opts = await sel.locator("option").evaluate_all("(o) => o.map(x => x.value)")
        if preset_name not in opts:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Rack preset '{preset_name}' not found. Available: {opts}")
        await sel.select_option(preset_name)
        return await self.effects_get_rack_state()

    async def effects_save_preset(self, preset_name: str) -> dict[str, Any]:
        clean = preset_name.strip()
        if not clean or clean == "(Default)":
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Provide a valid non-default preset name.")
        res = await self.browser.eval_internal(
            """(name) => {
                const as = window.as;
                const d = as?.active;
                if (!d || d.kind !== 'audio') return { error: 'NO_AUDIO_DOCUMENT' };
                const r = as.effectsRack.get(d);
                const snap = {
                    slots: r.slots.map(s => s ? { effect: s.effect, values: s.values, enabled: s.enabled !== false } : null),
                    input: r.input,
                    output: r.output,
                    mix: r.mix,
                };
                const list = (as.prefs.get('rackPresets') || []).filter(p => p.name !== name);
                list.push({ name, rack: snap });
                list.sort((a, b) => a.name.localeCompare(b.name));
                as.prefs.set('rackPresets', list);
                return { ok: true, preset_name: name, preset_count: list.length };
            }""",
            clean,
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Save rack preset failed: {res['error']}")
        return res

    # ------------------------------------------------------------ restoration

    async def restoration_noise_reduction(self, *, method: str = "denoise", values: dict[str, Any] | None = None) -> dict[str, Any]:
        allowed = {"denoise", "adaptiveNoiseReduction", "hissReduction", "noiseReduction", "captureNoisePrint"}
        if method not in allowed:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Unsupported noise reduction method '{method}'. Choose from: {sorted(allowed)}")
        return await self.effects_apply(method, values or {})

    async def restoration_de_reverb(self, values: dict[str, Any] | None = None) -> dict[str, Any]:
        return await self.effects_apply("dereverb", values or {})

    async def restoration_de_click(self, *, method: str = "autoClickRemover", values: dict[str, Any] | None = None) -> dict[str, Any]:
        allowed = {"autoClickRemover", "clickPopEliminator", "declicker"}
        if method not in allowed:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Unsupported de-click method '{method}'. Choose from: {sorted(allowed)}")
        return await self.effects_apply(method, values or {})

    async def restoration_de_ess(self, values: dict[str, Any] | None = None) -> dict[str, Any]:
        return await self.effects_apply("deesser", values or {})

    # ----------------------------------------------------- mastering chain

    async def master_apply_chain(
        self,
        *,
        ceiling_db: float = -1.0,
        input_boost_db: float = 0.0,
        true_peak: bool = True,
        maximize: bool = False,
        apply_mastering_eq: bool = False,
    ) -> dict[str, Any]:
        steps_applied: list[str] = []
        if apply_mastering_eq:
            await self.effects_apply("mastering", {})
            steps_applied.append("fx.mastering")
        limiter_vals = {
            "ceiling": ceiling_db,
            "inputBoost": input_boost_db,
            "lookahead": 5,
            "release": 100,
            "link": True,
            "truePeak": 1 if true_peak else 0,
            "maximize": maximize,
        }
        res = await self.effects_apply("hardLimiter", limiter_vals)
        steps_applied.append("fx.hardLimiter")
        return {"steps_applied": steps_applied, "last_result": res}

    # ------------------------------------------------------------ transport

    async def transport_play(self) -> dict[str, Any]:
        await self.browser.run_command("transport.play")
        return await self.browser.eval_internal(
            "() => ({ state: window.as.engine.state, playing: window.as.engine.playing, playhead: Math.round(window.as.playhead) })"
        )

    async def transport_stop(self) -> dict[str, Any]:
        await self.browser.run_command("transport.stop")
        return await self.browser.eval_internal(
            "() => ({ state: window.as.engine.state, playing: window.as.engine.playing, playhead: Math.round(window.as.playhead) })"
        )

    async def transport_pause(self) -> dict[str, Any]:
        await self.browser.run_command("transport.pause")
        return await self.browser.eval_internal(
            "() => ({ state: window.as.engine.state, playing: window.as.engine.playing, playhead: Math.round(window.as.playhead) })"
        )

    async def transport_seek(self, seconds: float) -> dict[str, Any]:
        if seconds < 0:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "seconds must be >= 0.")
        res = await self.browser.eval_internal(
            """(sec) => {
                const as = window.as;
                const d = as?.active;
                if (!d) return { error: 'NO_ACTIVE_DOCUMENT' };
                const frame = Math.max(0, Math.min(d.length, Math.round(sec * d.sampleRate)));
                d.setCursor(frame);
                if (as.engine.playing) as.engine.seek(frame);
                return { ok: true, frame, seconds: Number((frame / d.sampleRate).toFixed(4)), sampleRate: d.sampleRate };
            }""",
            seconds,
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Open a document before seeking.")
        return res

    async def transport_get_position(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const as = window.as;
                const d = as?.active;
                const sr = d?.sampleRate || as?.engine?.rate || 48000;
                const frame = Math.round(as?.playhead || 0);
                return {
                    frame,
                    seconds: Number((frame / sr).toFixed(4)),
                    sampleRate: sr,
                    duration: d?.duration || 0,
                    state: as?.engine?.state || 'stopped',
                };
            }"""
        )

    # -------------------------------------------------------------- markers

    async def markers_list(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const d = window.as?.active;
                if (!d) return { markers: [] };
                const sr = d.sampleRate || 48000;
                return {
                    sampleRate: sr,
                    markers: (d.state?.markers || []).map(m => ({
                        id: m.id,
                        name: m.name,
                        startFrame: m.start,
                        startSeconds: Number((m.start / sr).toFixed(4)),
                        durationFrames: m.duration || 0,
                        durationSeconds: Number(((m.duration || 0) / sr).toFixed(4)),
                        type: m.type || 'cue',
                        description: m.description || '',
                    })),
                };
            }"""
        )

    async def markers_add(
        self,
        *,
        at_seconds: float,
        duration_seconds: float = 0.0,
        name: str | None = None,
        marker_type: str = "cue",
    ) -> dict[str, Any]:
        res = await self.browser.eval_internal(
            """({ atSec, durSec, name, type }) => {
                const d = window.as?.active;
                if (!d || !d.state?.markers) return { error: 'NO_ACTIVE_DOCUMENT' };
                const sr = d.sampleRate || 48000;
                const start = Math.max(0, Math.round(atSec * sr));
                const duration = Math.max(0, Math.round(durSec * sr));
                const id = 'm' + Date.now().toString(36) + Math.floor(Math.random() * 1000);
                const m = { id, name: name || ('Marker ' + (d.state.markers.length + 1)), start, duration, type: type || 'cue', description: '' };
                const next = [...d.state.markers, m].sort((a, b) => a.start - b.start);
                d.apply('Add Marker', { ...d.state, markers: next });
                return { ok: true, marker: m };
            }""",
            {"atSec": at_seconds, "durSec": duration_seconds, "name": name, "type": marker_type},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Open a document before adding markers.")
        return res

    async def markers_update(
        self,
        marker_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        marker_type: str | None = None,
    ) -> dict[str, Any]:
        res = await self.browser.eval_internal(
            """({ id, name, description, type }) => {
                const d = window.as?.active;
                if (!d || !d.state?.markers) return { error: 'NO_ACTIVE_DOCUMENT' };
                const exists = d.state.markers.some(m => m.id === id);
                if (!exists) return { error: 'MARKER_NOT_FOUND' };
                const next = d.state.markers.map(m => m.id === id ? {
                    ...m,
                    ...(name !== null ? { name } : {}),
                    ...(description !== null ? { description } : {}),
                    ...(type !== null ? { type } : {}),
                } : m);
                d.apply('Update Marker', { ...d.state, markers: next });
                return { ok: true, marker: d.state.markers.find(m => m.id === id) };
            }""",
            {"id": marker_id, "name": name, "description": description, "type": marker_type},
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Update marker failed: {res['error']}")
        return res

    async def markers_delete(self, marker_id: str | None = None, *, delete_all: bool = False) -> dict[str, Any]:
        if delete_all:
            res = await self.browser.run_command("marker.deleteAll")
        else:
            if not marker_id:
                raise ToolError(ErrorCode.INVALID_ARGUMENT, "Provide marker_id or set delete_all=True.")
            res = await self.browser.run_command("marker.deleteSelected", {"ids": [marker_id]})
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Delete marker failed: {res['error']}")
        return await self.markers_list()

    async def markers_export(self, *, output_path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        dest = self.workspace.resolve_output_path(
            output_path,
            default_dir=self.workspace.settings.exports_dir,
            default_name="markers.csv",
            overwrite=overwrite,
        )
        dl = await self.file_bridge.capture_command_download("file.exportMarkers", dest)
        return {"exported": True, **dl, "_output_hashes": {dest.name: dl["output_sha256"]}}

    # --------------------------------------------------------------- export

    async def export_audio(
        self,
        *,
        format_id: str = "wav",
        output_path: str | None = None,
        sample_rate: int | None = None,
        channels: int | None = None,
        bit_depth: int | None = None,
        bitrate: int | None = None,
        compression_level: int | None = None,
        include_metadata: bool = True,
        overwrite: bool = False,
        run_qa: bool = True,
    ) -> dict[str, Any]:
        fmt = format_id.lower().strip()
        if fmt == "ogg" or fmt == "vorbis":
            raise ToolError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Audio Studio does not include an Ogg Vorbis encoder. Use format_id='opus' for Ogg Opus (*.opus) when supported by browser WebCodecs, or export wav/flac/mp3.",
                alternatives=["opus", "wav", "flac", "mp3"],
            )
        ext_map = {"wav": "wav", "aiff": "aif", "flac": "flac", "mp3": "mp3", "opus": "opus", "m4a": "m4a"}
        if fmt not in ext_map:
            raise ToolError(
                ErrorCode.UNSUPPORTED_OPERATION,
                f"Unsupported export format '{format_id}'. Supported Audio Studio formats: {sorted(ext_map)}",
                alternatives=sorted(ext_map),
            )

        active_name = await self.browser.eval_internal("() => window.as?.active?.name || 'export'")
        stem = Path(active_name).stem
        dest = self.workspace.resolve_output_path(
            output_path,
            default_dir=self.workspace.settings.exports_dir,
            default_name=f"{stem}_edited.{ext_map[fmt]}",
            overwrite=overwrite,
        )
        dl = await self.file_bridge.export_audio_via_dialog(
            format_id=fmt,
            destination=dest,
            sample_rate=sample_rate,
            channels=channels,
            bit_depth=bit_depth,
            bitrate=bitrate,
            compression_level=compression_level,
            include_metadata=include_metadata,
        )

        # Mandatory independent post-export validation!
        inspection = inspect_audio_file(dest)
        qa_summary = (
            generate_qa_report(
                dest,
                expected_sample_rate=sample_rate,
                expected_channels=channels,
            )
            if run_qa
            else None
        )
        if not inspection.get("decode_ok") or inspection.get("size_bytes", 0) <= 0:
            raise ToolError(
                ErrorCode.EXPORT_VALIDATION_FAILED,
                f"Exported file '{dest.name}' failed independent decode verification.",
            )

        return {
            "exported": True,
            **dl,
            "inspection": inspection,
            "qa_outcome": qa_summary["outcome"] if qa_summary else None,
            "_output_hashes": {dest.name: dl["output_sha256"]},
            "_verification": {
                "decode_ok": inspection["decode_ok"],
                "sample_rate": inspection["sample_rate"],
                "channels": inspection["channels"],
                "duration_s": inspection["duration_s"],
                "peak_dbfs": inspection["peak_dbfs"],
                "qa_outcome": qa_summary["outcome"] if qa_summary else "skipped",
            },
        }

    async def export_get_presets(self) -> dict[str, Any]:
        return {
            "formats": [
                {"id": "wav", "ext": "wav", "lossy": False, "bit_depths": [8, 16, 24, 32], "webcodecs": False},
                {"id": "aiff", "ext": "aif", "lossy": False, "bit_depths": [8, 16, 24, 32], "webcodecs": False},
                {"id": "flac", "ext": "flac", "lossy": False, "bit_depths": [8, 16, 24], "levels": [0, 1, 2, 3, 4, 5, 6, 7, 8], "webcodecs": False},
                {"id": "mp3", "ext": "mp3", "lossy": True, "mode": "CBR", "default_bitrate": 192, "webcodecs": False},
                {"id": "opus", "ext": "opus", "lossy": True, "rates": [48000], "bitrates": [32, 48, 64, 96, 128, 160, 192, 256], "webcodecs": True},
                {"id": "m4a", "ext": "m4a", "lossy": True, "rates": [44100, 48000], "bitrates": [96, 128, 160, 192], "webcodecs": True},
            ]
        }
