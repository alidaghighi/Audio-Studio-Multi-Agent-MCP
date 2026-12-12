"""Automated UI and API drift-detection suite against unmodified local HeyPuter Audio Studio."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ai_audiostudio.audiostudio.command_broker import StudioRuntime
from ai_audiostudio.audiostudio.drift_detector import check_upstream_drift
from ai_audiostudio.settings import load_settings


@pytest.mark.drift
async def test_live_audio_studio_matches_pinned_selectors_and_commands(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    local_cfg = load_settings(install_root=repo_root)
    if not local_cfg.audio_studio_path or not local_cfg.audio_studio_path.is_dir():
        pytest.skip("No local <AUDIO_STUDIO_PATH> configured in gitignored settings/env.")

    headless = os.environ.get("AUDIO_STUDIO_TEST_HEADLESS", "0") == "1"
    settings = load_settings(
        install_root=tmp_path / "Drift Test Space",
        audio_studio_path=local_cfg.audio_studio_path,
        browser_mode="headless" if headless else "headed",
    )
    runtime = StudioRuntime(settings, stderr_only_logs=True)
    try:
        await runtime.browser.launch(headless=headless)
        drift = await check_upstream_drift(runtime.browser, runtime.capabilities, raise_on_drift=True)
        assert drift["ok"] is True
        assert drift["broken_bindings"] == []
        assert drift["checks"]["window_as_present"] is True
        assert drift["checks"]["command_count"] >= 500
    finally:
        await runtime.shutdown(stop_server=True)
