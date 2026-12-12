"""Allowlisted Waveform editing operations backed by verified Audio Studio commands."""

from __future__ import annotations

from typing import Any

from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.file_bridge import FileBridge
from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.workspace import WorkspaceManager


class WaveformOps:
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

    async def _require_audio_doc(self) -> dict[str, Any]:
        info = await self.browser.eval_internal(
            """() => {
                const d = window.as?.active;
                if (!d || d.kind !== 'audio') return null;
                return { id: d.id, name: d.name, sampleRate: d.sampleRate, length: d.length, channelCount: d.channelCount, selection: d.selection, cursor: d.cursor };
            }"""
        )
        if not info:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Active document is not an audio file in Waveform mode.")
        return info

    async def _run_checked(self, cmd_id: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        res = await self.browser.run_command(cmd_id, args)
        if res.get("error") == "COMMAND_DISABLED":
            raise ToolError(
                ErrorCode.INVALID_SELECTION,
                f"Command '{cmd_id}' is currently disabled (check that a valid selection or clipboard exists).",
            )
        if res.get("error"):
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Audio Studio command '{cmd_id}' failed: {res['error']}")
        return res

    async def get_selection(self) -> dict[str, Any]:
        doc = await self._require_audio_doc()
        sr = doc["sampleRate"]
        sel = doc["selection"]
        return {
            "start_frame": sel["start"],
            "end_frame": sel["end"],
            "start_seconds": round(sel["start"] / sr, 6),
            "end_seconds": round(sel["end"] / sr, 6),
            "length_frames": sel["end"] - sel["start"],
            "cursor_frame": doc["cursor"],
            "channels_enabled": sel.get("channels", []),
            "sample_rate": sr,
        }

    async def set_selection(
        self,
        *,
        start_seconds: float | None = None,
        end_seconds: float | None = None,
        start_frame: int | None = None,
        end_frame: int | None = None,
        channels: list[bool] | None = None,
    ) -> dict[str, Any]:
        doc = await self._require_audio_doc()
        sr = doc["sampleRate"]
        s = start_frame if start_frame is not None else (int(round(start_seconds * sr)) if start_seconds is not None else 0)
        e = end_frame if end_frame is not None else (int(round(end_seconds * sr)) if end_seconds is not None else doc["length"])
        if s < 0 or e < s:
            raise ToolError(ErrorCode.INVALID_SELECTION, f"Invalid selection range [{s}, {e}].")
        await self.browser.eval_internal(
            """({ s, e, channels }) => {
                const d = window.as.active;
                d.setSelection(s, e, channels ? { channels } : {});
                d.setCursor(s);
            }""",
            {"s": s, "e": e, "channels": channels},
        )
        return await self.get_selection()

    async def select_all(self) -> dict[str, Any]:
        await self._require_audio_doc()
        await self._run_checked("edit.selectAll")
        return await self.get_selection()

    async def cut(self) -> dict[str, Any]:
        await self._require_audio_doc()
        return await self._run_checked("edit.cut")

    async def copy(self) -> dict[str, Any]:
        await self._require_audio_doc()
        return await self._run_checked("edit.copy")

    async def paste(self) -> dict[str, Any]:
        await self._require_audio_doc()
        return await self._run_checked("edit.paste")

    async def delete_selection(self) -> dict[str, Any]:
        await self._require_audio_doc()
        return await self._run_checked("edit.delete")

    async def trim(self) -> dict[str, Any]:
        await self._require_audio_doc()
        return await self._run_checked("edit.crop")

    async def split(self) -> dict[str, Any]:
        raise ToolError(
            ErrorCode.UNSUPPORTED_OPERATION,
            "Waveform mode in unmodified HeyPuter Audio Studio does not have an in-place split command.",
            alternatives=[
                "multitrack_split_clip (clip.split in Multitrack mode)",
                "waveform_trim (edit.crop on a selection)",
                "markers_add (add range markers and export ranges)",
            ],
        )

    async def join(self, append_path: str, *, to_new: bool = False) -> dict[str, Any]:
        if not to_new:
            await self._require_audio_doc()
        src = self.workspace.resolve_input_file(append_path, allow_audio=True, allow_project=False)
        working, src_hash = self.workspace.create_working_copy(src)
        res = await self.file_bridge.append_local_files([working], to_new=to_new)
        return {
            "joined": True,
            **res,
            "_input_hashes": {src.name: src_hash},
        }

    async def insert_silence(self, seconds: float) -> dict[str, Any]:
        await self._require_audio_doc()
        if seconds <= 0 or seconds > 3600:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "seconds must be > 0 and <= 3600.")
        return await self._run_checked("edit.insertSilence", {"seconds": seconds})

    async def adjust_gain(self, gain_db: float, *, right_gain_db: float | None = None) -> dict[str, Any]:
        await self._require_audio_doc()
        if not (-60.0 <= gain_db <= 48.0):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "gain_db must be between -60 and +48 dB.")
        r_db = gain_db if right_gain_db is None else right_gain_db
        linked = right_gain_db is None or right_gain_db == gain_db
        return await self._run_checked(
            "fx.amplify",
            {"values": {"left": gain_db, "right": r_db, "linked": linked}},
        )

    async def fade_in(self, curve: float = 0.0) -> dict[str, Any]:
        await self._require_audio_doc()
        return await self._run_checked("fx.fadeIn", {"curve": curve})

    async def fade_out(self, curve: float = 0.0) -> dict[str, Any]:
        await self._require_audio_doc()
        return await self._run_checked("fx.fadeOut", {"curve": curve})

    async def reverse(self) -> dict[str, Any]:
        await self._require_audio_doc()
        return await self._run_checked("fx.reverse")

    async def change_tempo(self, *, ratio: float = 1.0, preserve_pitch: bool = True) -> dict[str, Any]:
        await self._require_audio_doc()
        if not (0.25 <= ratio <= 4.0):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Tempo ratio must be between 0.25 and 4.0.")
        stretch_pct = round(100.0 / ratio, 2)
        return await self._run_checked(
            "fx.stretchPitch",
            {"values": {"stretch": stretch_pct, "pitchShift": 0, "preservePitch": preserve_pitch}},
        )

    async def change_pitch(self, *, semitones: float = 0.0, cents: float = 0.0, preserve_formants: bool = False) -> dict[str, Any]:
        await self._require_audio_doc()
        if not (-24.0 <= semitones <= 24.0):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "semitones must be between -24 and +24.")
        return await self._run_checked(
            "fx.pitchShifter",
            {
                "values": {
                    "semitones": int(round(semitones)),
                    "cents": int(round(cents)),
                    "precision": 1,
                    "formants": preserve_formants,
                }
            },
        )

    async def undo(self) -> dict[str, Any]:
        return await self._run_checked("edit.undo")

    async def redo(self) -> dict[str, Any]:
        return await self._run_checked("edit.redo")
