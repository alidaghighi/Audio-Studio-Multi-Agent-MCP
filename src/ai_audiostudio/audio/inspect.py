"""Independent read-only audio file inspection using ffprobe, soundfile, and wave."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.hashing import sha256_file
from ai_audiostudio.platform_paths import find_ffmpeg_binaries


def inspect_audio_file(path: Path) -> dict[str, Any]:
    """Inspect container, codec, sample rate, channels, duration, bit depth, peak, RMS, and SHA-256."""
    if not path.is_file():
        raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Audio file not found: {path.name}")

    size_bytes = path.stat().st_size
    if size_bytes == 0:
        raise ToolError(ErrorCode.EXPORT_VALIDATION_FAILED, f"Audio file is empty (0 bytes): {path.name}")

    digest = sha256_file(path)
    _, ffprobe = find_ffmpeg_binaries()

    ff_info: dict[str, Any] = {}
    if ffprobe is not None:
        proc = subprocess.run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise ToolError(
                ErrorCode.EXPORT_VALIDATION_FAILED,
                f"ffprobe failed to decode '{path.name}': {proc.stderr.strip()[:240]}",
            )
        parsed = json.loads(proc.stdout)
        stream = next((s for s in parsed.get("streams", []) if s.get("codec_type") == "audio"), None)
        if not stream:
            raise ToolError(
                ErrorCode.EXPORT_VALIDATION_FAILED,
                f"No audio stream found inside '{path.name}'.",
            )
        fmt = parsed.get("format", {})
        ff_info = {
            "container_format": fmt.get("format_name"),
            "codec_name": stream.get("codec_name"),
            "sample_fmt": stream.get("sample_fmt"),
            "sample_rate": int(stream["sample_rate"]) if stream.get("sample_rate") else None,
            "channels": int(stream["channels"]) if stream.get("channels") else None,
            "channel_layout": stream.get("channel_layout"),
            "bits_per_sample": int(stream.get("bits_per_sample") or stream.get("bits_per_raw_sample") or 0) or None,
            "bit_rate": int(stream.get("bit_rate") or fmt.get("bit_rate") or 0) or None,
            "duration_s": float(stream.get("duration") or fmt.get("duration") or 0.0),
        }

    py_info: dict[str, Any] = {}
    try:
        info = sf.info(str(path))
        data, sr = sf.read(str(path), dtype="float64", always_2d=True)
        peak_linear = float(np.max(np.abs(data))) if data.size else 0.0
        rms_linear = float(np.sqrt(np.mean(data * data))) if data.size else 0.0
        py_info = {
            "sf_format": info.format,
            "sf_subtype": info.subtype,
            "frames": int(info.frames),
            "sample_rate": int(sr),
            "channels": int(info.channels),
            "duration_s": round(info.frames / sr, 6) if sr else 0.0,
            "peak_linear": round(peak_linear, 6),
            "peak_dbfs": round(float(20.0 * np.log10(peak_linear)), 3) if peak_linear > 0 else None,
            "rms_dbfs": round(float(20.0 * np.log10(rms_linear)), 3) if rms_linear > 0 else None,
        }
    except Exception:
        # Compressed formats (e.g. m4a/aac) may be decoded via ffprobe/ffmpeg only
        pass

    if not ff_info and not py_info:
        raise ToolError(
            ErrorCode.EXPORT_VALIDATION_FAILED,
            f"Unable to inspect '{path.name}': neither ffprobe nor soundfile could decode it.",
        )

    return {
        "file_name": path.name,
        "size_bytes": size_bytes,
        "sha256": digest,
        "execution_route": "external_audio_engine",
        "decode_ok": True,
        "sample_rate": ff_info.get("sample_rate") or py_info.get("sample_rate"),
        "channels": ff_info.get("channels") or py_info.get("channels"),
        "channel_layout": ff_info.get("channel_layout"),
        "duration_s": round(float(py_info.get("duration_s") or ff_info.get("duration_s") or 0.0), 6),
        "frames": py_info.get("frames"),
        "codec_name": ff_info.get("codec_name") or py_info.get("sf_subtype"),
        "container_format": ff_info.get("container_format") or py_info.get("sf_format"),
        "bits_per_sample": ff_info.get("bits_per_sample"),
        "bit_rate": ff_info.get("bit_rate"),
        "peak_linear": py_info.get("peak_linear"),
        "peak_dbfs": py_info.get("peak_dbfs"),
        "rms_dbfs": py_info.get("rms_dbfs"),
    }
