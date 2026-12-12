"""Independent DSP/FFmpeg audio measurements: loudness (ITU-R BS.1770-4 ebur128), true peak, clipping, silence, phase."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.platform_paths import find_ffmpeg_binaries


def _decode_to_float64(path: Path) -> tuple[np.ndarray, int]:
    """Decode audio to float64 2D array (frames, channels) via soundfile or FFmpeg pipe fallback."""
    try:
        data, sr = sf.read(str(path), dtype="float64", always_2d=True)
        return data, int(sr)
    except Exception as exc:
        ffmpeg, ffprobe = find_ffmpeg_binaries()
        if not ffmpeg or not ffprobe:
            raise ToolError(
                ErrorCode.EXPORT_VALIDATION_FAILED,
                f"Cannot decode '{path.name}': unsupported by soundfile and FFmpeg is unavailable.",
            ) from exc
        probe = subprocess.run(
            [str(ffprobe), "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate,channels", "-of", "csv=p=0", str(path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
        )
        parts = probe.stdout.strip().split(",")
        sr = int(parts[0])
        ch = int(parts[1])
        proc = subprocess.run(
            [str(ffmpeg), "-v", "error", "-i", str(path), "-f", "f64le", "-acodec", "pcm_f64le", "-"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
        )
        arr = np.frombuffer(proc.stdout, dtype=np.float64)
        frames = len(arr) // ch
        return arr[: frames * ch].reshape((frames, ch)), sr


def measure_peak_and_clipping(path: Path, *, clip_threshold: float = 0.999) -> dict[str, Any]:
    data, sr = _decode_to_float64(path)
    if data.size == 0:
        return {
            "execution_route": "external_audio_engine",
            "method": "python_float64_sample_scan",
            "sample_rate": sr,
            "peak_linear": 0.0,
            "peak_dbfs": None,
            "rms_dbfs": None,
            "clipped_samples": 0,
            "clipping_detected": False,
        }
    abs_data = np.abs(data)
    peak_linear = float(np.max(abs_data))
    rms_linear = float(np.sqrt(np.mean(data * data)))
    clipped_samples = int(np.sum(abs_data >= clip_threshold))
    return {
        "execution_route": "external_audio_engine",
        "method": "python_float64_sample_scan",
        "sample_rate": sr,
        "peak_linear": round(peak_linear, 6),
        "peak_dbfs": round(float(20.0 * np.log10(peak_linear)), 3) if peak_linear > 0 else None,
        "rms_dbfs": round(float(20.0 * np.log10(rms_linear)), 3) if rms_linear > 0 else None,
        "clipped_samples": clipped_samples,
        "clip_threshold_linear": clip_threshold,
        "clipping_detected": clipped_samples > 0,
    }


def measure_loudness_ebur128(path: Path) -> dict[str, Any]:
    """Measure integrated LUFS, LRA, and true peak (dBTP) using FFmpeg ebur128 (ITU-R BS.1770-4 / K-weighted)."""
    ffmpeg, _ = find_ffmpeg_binaries()
    if ffmpeg is None:
        # Fallback to unweighted RMS approximation with explicit method label
        stats = measure_peak_and_clipping(path)
        return {
            "execution_route": "external_audio_engine",
            "method": "python_unweighted_rms_fallback",
            "weighting": "unweighted",
            "integrated_lufs": stats["rms_dbfs"],
            "loudness_range_lu": None,
            "true_peak_dbtp": stats["peak_dbfs"],
            "sample_peak_dbfs": stats["peak_dbfs"],
            "warning": "FFmpeg not installed; returning unweighted RMS and sample peak instead of ITU-R BS.1770-4 K-weighted LUFS/true peak.",
        }

    proc = subprocess.run(
        [str(ffmpeg), "-nostats", "-i", str(path), "-filter_complex", "ebur128=peak=true+sample", "-f", "null", "-"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise ToolError(
            ErrorCode.EXPORT_VALIDATION_FAILED,
            f"FFmpeg ebur128 loudness analysis failed for '{path.name}': {proc.stderr[-240:]}",
        )
    stderr = proc.stderr
    # Extract summary section values
    summary_idx = stderr.rfind("Summary:")
    tail = stderr[summary_idx:] if summary_idx >= 0 else stderr

    def _find_float(pattern: str) -> float | None:
        m = re.search(pattern, tail)
        return float(m.group(1)) if m else None

    integrated = _find_float(r"I:\s*([-\d.]+)\s*LUFS")
    lra = _find_float(r"LRA:\s*([-\d.]+)\s*LU")
    true_peak = _find_float(r"True peak:\s*\n?\s*Peak:\s*([-\d.]+)\s*dBFS")
    sample_peak = _find_float(r"Sample peak:\s*\n?\s*Peak:\s*([-\d.]+)\s*dBFS")

    return {
        "execution_route": "external_audio_engine",
        "method": "ffmpeg_ebur128",
        "weighting": "ITU-R BS.1770-4 (K-weighted)",
        "integrated_lufs": integrated,
        "loudness_range_lu": lra,
        "true_peak_dbtp": true_peak,
        "sample_peak_dbfs": sample_peak,
    }


def detect_silence_regions(
    path: Path,
    *,
    noise_db: float = -50.0,
    min_duration_s: float = 0.5,
) -> dict[str, Any]:
    """Detect silence/near-silence regions using FFmpeg silencedetect (or Python RMS window fallback)."""
    ffmpeg, _ = find_ffmpeg_binaries()
    if ffmpeg is not None:
        proc = subprocess.run(
            [
                str(ffmpeg),
                "-v",
                "info",
                "-i",
                str(path),
                "-af",
                f"silencedetect=n={noise_db}dB:d={min_duration_s}",
                "-f",
                "null",
                "-",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        regions: list[dict[str, float]] = []
        current_start: float | None = None
        for line in proc.stderr.splitlines():
            ms = re.search(r"silence_start:\s*([\d.]+)", line)
            if ms:
                current_start = float(ms.group(1))
            me = re.search(r"silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)", line)
            if me:
                end = float(me.group(1))
                dur = float(me.group(2))
                regions.append({
                    "start_s": round(current_start if current_start is not None else max(0.0, end - dur), 4),
                    "end_s": round(end, 4),
                    "duration_s": round(dur, 4),
                })
                current_start = None
        return {
            "execution_route": "external_audio_engine",
            "method": "ffmpeg_silencedetect",
            "threshold_db": noise_db,
            "min_duration_s": min_duration_s,
            "region_count": len(regions),
            "regions": regions,
        }

    # Python window fallback
    data, sr = _decode_to_float64(path)
    win = max(1, int(sr * 0.05))
    thresh_lin = 10 ** (noise_db / 20.0)
    mono = np.max(np.abs(data), axis=1) if data.size else np.array([])
    regions = []
    in_sil = False
    start_idx = 0
    for i in range(0, len(mono), win):
        rms = float(np.sqrt(np.mean(mono[i : i + win] ** 2)))
        if rms <= thresh_lin and not in_sil:
            in_sil = True
            start_idx = i
        elif rms > thresh_lin and in_sil:
            dur = (i - start_idx) / sr
            if dur >= min_duration_s:
                regions.append({"start_s": round(start_idx / sr, 4), "end_s": round(i / sr, 4), "duration_s": round(dur, 4)})
            in_sil = False
    if in_sil:
        dur = (len(mono) - start_idx) / sr
        if dur >= min_duration_s:
            regions.append({"start_s": round(start_idx / sr, 4), "end_s": round(len(mono) / sr, 4), "duration_s": round(dur, 4)})
    return {
        "execution_route": "external_audio_engine",
        "method": "python_window_rms",
        "threshold_db": noise_db,
        "min_duration_s": min_duration_s,
        "region_count": len(regions),
        "regions": regions,
    }


def measure_stereo_phase(path: Path) -> dict[str, Any]:
    """Compute stereo L/R Pearson correlation (+1 mono-compatible, 0 decorrelated, -1 phase-inverted)."""
    data, sr = _decode_to_float64(path)
    channels = data.shape[1] if data.ndim == 2 else 1
    if channels < 2 or data.shape[0] == 0:
        return {
            "execution_route": "external_audio_engine",
            "channels": channels,
            "sample_rate": sr,
            "phase_correlation": None,
            "mono_compatible": True,
            "note": "Mono audio has no inter-channel phase cancellation.",
        }
    left = data[:, 0]
    right = data[:, 1]
    denom = float(np.sqrt(np.sum(left * left) * np.sum(right * right)))
    corr = float(np.sum(left * right) / denom) if denom > 0 else 1.0
    mono_sum = 0.5 * (left + right)
    stereo_rms = float(np.sqrt(0.5 * (np.mean(left * left) + np.mean(right * right))))
    mono_rms = float(np.sqrt(np.mean(mono_sum * mono_sum)))
    mono_drop_db = round(float(20.0 * np.log10(mono_rms / stereo_rms)), 3) if stereo_rms > 0 and mono_rms > 0 else 0.0
    return {
        "execution_route": "external_audio_engine",
        "channels": channels,
        "sample_rate": sr,
        "phase_correlation": round(corr, 4),
        "mono_sum_drop_db": mono_drop_db,
        "mono_compatible": corr >= 0.0,
    }
