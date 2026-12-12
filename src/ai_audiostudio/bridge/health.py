"""Health check probes for Audio Studio local server, Chromium runtime, WebGL2, AudioWorklet, and egress guard."""

from __future__ import annotations

from typing import Any

from ai_audiostudio.audiostudio.integrity import verify_upstream_integrity
from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.process_supervisor import AudioStudioSupervisor
from ai_audiostudio.settings import AppSettings


async def run_health_check(
    settings: AppSettings,
    supervisor: AudioStudioSupervisor,
    browser: BrowserManager,
) -> dict[str, Any]:
    integrity = verify_upstream_integrity(settings.audio_studio_path, settings.upstream_manifest_path)
    srv = supervisor.status()
    telemetry = browser.observer.snapshot()

    runtime: dict[str, Any] = {"connected": browser.connected, "browser_mode": browser.browser_mode}
    if browser.connected:
        runtime.update(
            await browser.eval_internal(
                """async () => {
                    const as = window.as || null;
                    let audioCtxState = null;
                    try {
                        const ac = new AudioContext();
                        audioCtxState = ac.state;
                        await ac.close();
                    } catch (e) {
                        audioCtxState = 'error:' + e.message;
                    }
                    return {
                        title: document.title,
                        window_as_present: Boolean(as),
                        window_puter_present: Boolean(window.puter),
                        command_count: as ? as.commands.commands.size : 0,
                        panel_count: as ? as.panels.size : 0,
                        open_documents: as ? as.documents.length : 0,
                        has_webgl2: Boolean(document.createElement('canvas').getContext('webgl2')),
                        has_audio_worklet: typeof AudioContext !== 'undefined' && typeof AudioWorkletNode !== 'undefined',
                        audio_context_state: audioCtxState,
                    };
                }"""
            )
        )

    ok = (
        integrity.source_tree_clean
        and srv["reachable"]
        and (not browser.connected or (not telemetry["crashed"] and len(telemetry["page_errors"]) == 0))
    )
    return {
        "ok": ok,
        "upstream_integrity": integrity.model_dump(),
        "local_server": srv,
        "browser": runtime,
        "telemetry": telemetry,
    }
