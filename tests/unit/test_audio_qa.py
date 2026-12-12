"""Unit tests for independent FFmpeg/Python audio inspection, QA, and external processing."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from ai_audiostudio.audio.analysis import (
    detect_silence_regions,
    measure_loudness_ebur128,
    measure_peak_and_clipping,
    measure_stereo_phase,
)
from ai_audiostudio.audio.external_engine import run_external_audio_process
from ai_audiostudio.audio.inspect import inspect_audio_file
from ai_audiostudio.audio.qa import generate_qa_report, validate_loudness_target
from ai_audiostudio.platform_paths import find_ffmpeg_binaries


def _write_sine_wav(
    path: Path,
    *,
    sr: int = 48000,
    duration_s: float = 2.0,
    peak_dbfs: float = -12.0,
    invert_right: bool = False,
    prepend_silence_s: float = 0.0,
) -> Path:
    n = int(sr * duration_s)
    t = np.arange(n) / sr
    amp = 10 ** (peak_dbfs / 20.0)
    left = amp * np.sin(2.0 * math.pi * 440.0 * t)
    right = -left if invert_right else left.copy()
    audio = np.column_stack([left, right])
    if prepend_silence_s > 0:
        sil = np.zeros((int(sr * prepend_silence_s), 2), dtype=np.float64)
        audio = np.vstack([sil, audio])
    sf.write(str(path), audio, sr, subtype="PCM_16")
    return path


@pytest.mark.unit
def test_inspect_peak_phase_and_silence(tmp_path: Path) -> None:
    wav = _write_sine_wav(tmp_path / "tone.wav", peak_dbfs=-12.0, prepend_silence_s=1.0)
    meta = inspect_audio_file(wav)
    assert meta["decode_ok"] is True
    assert meta["sample_rate"] == 48000
    assert meta["channels"] == 2
    assert abs(meta["duration_s"] - 3.0) < 0.01
    assert abs((meta["peak_dbfs"] or 0.0) - (-12.0)) < 0.05

    peak = measure_peak_and_clipping(wav)
    assert peak["clipping_detected"] is False

    phase = measure_stereo_phase(wav)
    assert phase["mono_compatible"] is True
    assert phase["phase_correlation"] is not None and phase["phase_correlation"] > 0.99

    sil = detect_silence_regions(wav, noise_db=-50.0, min_duration_s=0.5)
    assert sil["region_count"] >= 1

    # Inverted stereo triggers phase warning
    inv_wav = _write_sine_wav(tmp_path / "inverted.wav", invert_right=True)
    inv_phase = measure_stereo_phase(inv_wav)
    assert inv_phase["mono_compatible"] is False
    assert inv_phase["phase_correlation"] is not None and inv_phase["phase_correlation"] < -0.99


@pytest.mark.unit
def test_qa_report_never_upgrades_warning_to_pass(tmp_path: Path) -> None:
    wav = _write_sine_wav(tmp_path / "with_silence.wav", peak_dbfs=-12.0, prepend_silence_s=1.0)
    report = generate_qa_report(
        wav,
        expected_duration_s=3.0,
        expected_sample_rate=48000,
        expected_channels=2,
        silence_min_duration_s=0.5,
    )
    assert report["execution_route"] == "external_audio_engine"
    # Silence triggers a warning, so overall outcome must NOT be silently upgraded to 'pass'
    assert report["outcome"] == "warning"

    loud = measure_loudness_ebur128(wav)
    assert loud["integrated_lufs"] is not None

    # Validate against an intentionally distant target -> must fail
    val_fail = validate_loudness_target(wav, target_lufs=-6.0, tolerance_lu=1.0, max_true_peak_dbtp=-1.0)
    assert val_fail["outcome"] == "fail"


@pytest.mark.unit
def test_external_audio_process_gain_and_provenance(tmp_path: Path) -> None:
    ffmpeg, _ = find_ffmpeg_binaries()
    if ffmpeg is None:
        pytest.skip("FFmpeg not installed on this runner")
    inp = _write_sine_wav(tmp_path / "in.wav", peak_dbfs=-12.0)
    out = tmp_path / "out.wav"
    res = run_external_audio_process(inp, out, operation="gain", params={"gain_db": 6.0})
    assert res["execution_route"] == "external_audio_engine"
    assert res["input_sha256"] != res["output_sha256"]
    out_peak = res["output_inspection"]["peak_dbfs"]
    assert out_peak is not None and abs(out_peak - (-6.0)) < 0.2
