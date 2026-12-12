"""Comprehensive audio QA validation engine with explicit pass/warning/fail reporting."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from ai_audiostudio.audio.analysis import (
    detect_silence_regions,
    measure_loudness_ebur128,
    measure_peak_and_clipping,
    measure_stereo_phase,
)
from ai_audiostudio.audio.inspect import inspect_audio_file

QaOutcome = Literal["pass", "warning", "fail"]


def _combine_outcome(current: QaOutcome, new: QaOutcome) -> QaOutcome:
    order = {"pass": 0, "warning": 1, "fail": 2}
    return new if order[new] > order[current] else current


def validate_loudness_target(
    path: Path,
    *,
    target_lufs: float,
    tolerance_lu: float = 1.0,
    max_true_peak_dbtp: float = -1.0,
) -> dict[str, Any]:
    loudness = measure_loudness_ebur128(path)
    lufs = loudness.get("integrated_lufs")
    tp = loudness.get("true_peak_dbtp")

    outcome: QaOutcome = "pass"
    issues: list[str] = []

    delta_lu = round(lufs - target_lufs, 3) if lufs is not None else None
    if lufs is None:
        outcome = _combine_outcome(outcome, "fail")
        issues.append("Integrated loudness could not be measured (silent or unreadable audio).")
    elif abs(delta_lu or 0.0) > tolerance_lu:
        outcome = _combine_outcome(outcome, "fail")
        issues.append(f"Integrated loudness {lufs} LUFS exceeds target {target_lufs} ± {tolerance_lu} LU (delta {delta_lu:+.2f} LU).")

    if tp is not None and tp > max_true_peak_dbtp:
        outcome = _combine_outcome(outcome, "fail")
        issues.append(f"True peak {tp} dBTP exceeds ceiling {max_true_peak_dbtp} dBTP.")
    elif loudness.get("warning"):
        outcome = _combine_outcome(outcome, "warning")
        issues.append(str(loudness["warning"]))

    return {
        "execution_route": "external_audio_engine",
        "outcome": outcome,
        "target_lufs": target_lufs,
        "tolerance_lu": tolerance_lu,
        "max_true_peak_dbtp": max_true_peak_dbtp,
        "measured_lufs": lufs,
        "delta_lu": delta_lu,
        "measured_true_peak_dbtp": tp,
        "measurement_method": loudness.get("method"),
        "weighting": loudness.get("weighting"),
        "issues": issues,
    }


def generate_qa_report(
    path: Path,
    *,
    expected_duration_s: float | None = None,
    duration_tolerance_s: float = 0.05,
    expected_sample_rate: int | None = None,
    expected_channels: int | None = None,
    target_lufs: float | None = None,
    lufs_tolerance_lu: float = 1.0,
    max_true_peak_dbtp: float | None = None,
    silence_threshold_db: float = -50.0,
    silence_min_duration_s: float = 0.5,
) -> dict[str, Any]:
    """Run full QA battery. Never silently upgrades a warning to a pass."""
    meta = inspect_audio_file(path)
    peak = measure_peak_and_clipping(path)
    loudness = measure_loudness_ebur128(path)
    silence = detect_silence_regions(
        path, noise_db=silence_threshold_db, min_duration_s=silence_min_duration_s
    )
    phase = measure_stereo_phase(path)

    checks: list[dict[str, Any]] = []
    overall: QaOutcome = "pass"

    def add_check(name: str, status: QaOutcome, detail: str, data: dict[str, Any] | None = None) -> None:
        nonlocal overall
        overall = _combine_outcome(overall, status)
        checks.append({"check": name, "status": status, "detail": detail, "data": data or {}})

    # 1. Decode integrity
    add_check(
        "decode_integrity",
        "pass" if meta["decode_ok"] and meta["size_bytes"] > 0 else "fail",
        f"Decoded {meta['codec_name']} ({meta['size_bytes']} bytes)",
        {"sha256": meta["sha256"]},
    )

    # 2. Duration check
    if expected_duration_s is not None:
        diff = abs(meta["duration_s"] - expected_duration_s)
        st: QaOutcome = "pass" if diff <= duration_tolerance_s else "fail"
        add_check(
            "duration",
            st,
            f"Duration {meta['duration_s']:.3f}s vs expected {expected_duration_s:.3f}s (diff {diff:.3f}s)",
        )
    else:
        add_check("duration", "pass" if meta["duration_s"] > 0 else "fail", f"Duration {meta['duration_s']:.3f}s")

    # 3. Sample rate
    if expected_sample_rate is not None:
        st = "pass" if meta["sample_rate"] == expected_sample_rate else "fail"
        add_check("sample_rate", st, f"{meta['sample_rate']} Hz (expected {expected_sample_rate} Hz)")
    else:
        add_check("sample_rate", "pass", f"{meta['sample_rate']} Hz")

    # 4. Channels
    if expected_channels is not None:
        st = "pass" if meta["channels"] == expected_channels else "fail"
        add_check("channels", st, f"{meta['channels']} ch (expected {expected_channels} ch)")
    else:
        add_check("channels", "pass", f"{meta['channels']} ch")

    # 5. Clipping
    if peak["clipping_detected"]:
        add_check(
            "clipping",
            "warning" if peak["clipped_samples"] < 10 else "fail",
            f"Detected {peak['clipped_samples']} clipped samples (peak {peak['peak_dbfs']} dBFS)",
            peak,
        )
    else:
        add_check("clipping", "pass", f"No clipping (peak {peak['peak_dbfs']} dBFS)", peak)

    # 6. Loudness & true peak
    if target_lufs is not None:
        t_res = validate_loudness_target(
            path,
            target_lufs=target_lufs,
            tolerance_lu=lufs_tolerance_lu,
            max_true_peak_dbtp=max_true_peak_dbtp if max_true_peak_dbtp is not None else -1.0,
        )
        add_check(
            "loudness_target",
            t_res["outcome"],
            "; ".join(t_res["issues"]) if t_res["issues"] else f"Integrated {t_res['measured_lufs']} LUFS within target {target_lufs} ± {lufs_tolerance_lu} LU",
            t_res,
        )
    else:
        st = "warning" if loudness.get("warning") else "pass"
        add_check(
            "loudness",
            st,
            f"Integrated {loudness.get('integrated_lufs')} LUFS, true peak {loudness.get('true_peak_dbtp')} dBTP ({loudness.get('method')})",
            loudness,
        )

    # 7. Silence detection
    if silence["region_count"] > 0:
        add_check(
            "silence",
            "warning",
            f"Found {silence['region_count']} silence region(s) below {silence_threshold_db} dB (>= {silence_min_duration_s}s)",
            silence,
        )
    else:
        add_check("silence", "pass", "No excessive silence regions detected", silence)

    # 8. Phase compatibility
    corr = phase.get("phase_correlation")
    if corr is not None and corr < 0.0:
        add_check("phase", "warning", f"Negative stereo phase correlation ({corr}); mono sum may cancel", phase)
    else:
        add_check("phase", "pass", f"Phase correlation: {corr if corr is not None else 'mono'}", phase)

    return {
        "execution_route": "external_audio_engine",
        "file_name": path.name,
        "sha256": meta["sha256"],
        "outcome": overall,
        "metadata": meta,
        "peak": peak,
        "loudness": loudness,
        "silence": silence,
        "phase": phase,
        "checks": checks,
    }
