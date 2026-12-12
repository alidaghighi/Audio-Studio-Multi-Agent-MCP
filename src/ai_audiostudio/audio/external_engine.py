"""Explicitly opt-in external audio processing engine (FFmpeg/Python).

NEVER silently substituted for operations requested inside HeyPuter Audio Studio.
Every operation is allowlisted, typed, and tagged execution_route='external_audio_engine'.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Literal

from ai_audiostudio.audio.inspect import inspect_audio_file
from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.hashing import sha256_file
from ai_audiostudio.platform_paths import find_ffmpeg_binaries

ExternalOperation = Literal["resample", "convert_channels", "trim", "loudnorm", "gain", "convert_format"]


def run_external_audio_process(
    input_path: Path,
    output_path: Path,
    *,
    operation: ExternalOperation,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run an allowlisted, non-shell FFmpeg processing step with full input/output SHA-256 provenance."""
    ffmpeg, _ = find_ffmpeg_binaries()
    if ffmpeg is None:
        raise ToolError(
            ErrorCode.UNSUPPORTED_OPERATION,
            "FFmpeg binary is not installed; external_audio_process is unavailable.",
        )
    if not input_path.is_file():
        raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Input file not found: {input_path.name}")

    p = params or {}
    input_hash = sha256_file(input_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd: list[str] = [str(ffmpeg), "-v", "error", "-y", "-i", str(input_path)]

    if operation == "resample":
        rate = int(p.get("sample_rate", 48000))
        if not (8000 <= rate <= 192000):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "sample_rate must be between 8000 and 192000 Hz.")
        cmd += ["-ar", str(rate)]
    elif operation == "convert_channels":
        ch = int(p.get("channels", 2))
        if ch not in (1, 2):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "channels must be 1 (mono) or 2 (stereo).")
        cmd += ["-ac", str(ch)]
    elif operation == "trim":
        start_s = float(p.get("start_s", 0.0))
        end_s = float(p["end_s"]) if "end_s" in p and p["end_s"] is not None else None
        if start_s < 0 or (end_s is not None and end_s <= start_s):
            raise ToolError(ErrorCode.INVALID_SELECTION, "Invalid trim range (require 0 <= start_s < end_s).")
        cmd += ["-ss", str(start_s)]
        if end_s is not None:
            cmd += ["-to", str(end_s)]
    elif operation == "gain":
        gain_db = float(p.get("gain_db", 0.0))
        if not (-60.0 <= gain_db <= 36.0):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "gain_db must be between -60 and +36 dB.")
        cmd += ["-af", f"volume={gain_db}dB"]
    elif operation == "loudnorm":
        target_i = float(p.get("target_lufs", -16.0))
        target_tp = float(p.get("true_peak_dbtp", -1.5))
        target_lra = float(p.get("lra", 11.0))
        cmd += ["-af", f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"]
    elif operation == "convert_format":
        if "bitrate" in p and p["bitrate"]:
            cmd += ["-b:a", str(p["bitrate"])]
    else:
        raise ToolError(
            ErrorCode.UNSUPPORTED_OPERATION,
            f"External operation '{operation}' is not in the allowlisted set.",
        )

    cmd.append(str(output_path))
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise ToolError(
            ErrorCode.OPERATION_FAILED,
            f"External FFmpeg '{operation}' failed: {proc.stderr.strip()[:240]}",
        )

    out_meta = inspect_audio_file(output_path)
    return {
        "execution_route": "external_audio_engine",
        "operation": operation,
        "parameters_applied": p,
        "input_path": str(input_path),
        "output_path": str(output_path),
        "input_sha256": input_hash,
        "output_sha256": out_meta["sha256"],
        "output_inspection": out_meta,
    }
