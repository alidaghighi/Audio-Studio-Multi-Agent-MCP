"""Automated upstream UI & API drift detector against pinned Audio Studio contracts.

Fails loudly with UPSTREAM_UI_DRIFT_DETECTED and an exact list of broken bindings.
"""

from __future__ import annotations

from typing import Any

from ai_audiostudio.audiostudio.capabilities import CapabilityMatrix
from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.protocol import ErrorCode, ToolError

REQUIRED_MENUS = ["File", "Edit", "Multitrack", "Clip", "Effects", "Favorites", "View", "Window", "Help"]
REQUIRED_COMMANDS = [
    "file.openLocal",
    "file.newSession",
    "file.save",
    "file.download",
    "file.exportFile",
    "file.exportMarkers",
    "edit.undo",
    "edit.redo",
    "edit.cut",
    "edit.copy",
    "edit.paste",
    "edit.delete",
    "edit.crop",
    "edit.insertSilence",
    "edit.selectAll",
    "fx.amplify",
    "fx.fadeIn",
    "fx.fadeOut",
    "fx.reverse",
    "fx.normalizePeak",
    "fx.denoise",
    "fx.dereverb",
    "fx.autoClickRemover",
    "fx.deesser",
    "fx.stretchPitch",
    "fx.pitchShifter",
    "fx.hardLimiter",
    "fx.mastering",
    "mt.addTracks",
    "mt.deleteTrack",
    "mt.renameTrack",
    "mt.setTrackOutput",
    "mt.mixdownAll",
    "export.mixdownSession",
    "clip.split",
    "clip.gain",
    "clip.trimToSelection",
    "transport.play",
    "transport.stop",
    "transport.pause",
    "marker.add",
    "marker.addRange",
    "marker.deleteSelected",
]


async def check_upstream_drift(
    browser: BrowserManager,
    capabilities: CapabilityMatrix,
    *,
    raise_on_drift: bool = False,
) -> dict[str, Any]:
    """Verify live Audio Studio DOM/ARIA selectors and window.as commands match the pinned contract."""
    probe = await browser.eval_internal(
        """({ requiredMenus, requiredCommands }) => {
            const broken = [];
            const checks = {};

            const menubar = document.querySelector('[role="menubar"]');
            checks.menubar = Boolean(menubar);
            if (!menubar) broken.push('selector:[role="menubar"]');

            const menus = [...document.querySelectorAll('[role="menubar"] [role="menuitem"]')].map(e => e.textContent.trim());
            for (const m of requiredMenus) {
                if (!menus.includes(m)) broken.push('menu:' + m);
            }
            checks.menus_found = menus;

            const modeGroup = document.querySelector('[role="radiogroup"][aria-label="Editor"]');
            checks.mode_radiogroup = Boolean(modeGroup);
            if (!modeGroup) broken.push('selector:[role="radiogroup"][aria-label="Editor"]');

            const toolbar = document.querySelector('[role="toolbar"][aria-label="Main toolbar"]');
            checks.main_toolbar = Boolean(toolbar);
            if (!toolbar) broken.push('selector:[role="toolbar"][aria-label="Main toolbar"]');

            const search = document.querySelector('input[aria-label="Search commands"]');
            checks.command_search = Boolean(search);
            if (!search) broken.push('selector:input[aria-label="Search commands"]');

            const as = window.as || null;
            checks.window_as_present = Boolean(as);
            if (!as) {
                broken.push('api:window.as (ensure Vite dev mode, not preview)');
            } else {
                const missingCmds = requiredCommands.filter(id => !as.commands.commands.has(id));
                checks.missing_commands = missingCmds;
                for (const id of missingCmds) broken.push('command:' + id);
                checks.command_count = as.commands.commands.size;
                checks.panel_count = as.panels.size;
                checks.has_effects_rack_api = Boolean(as.effectsRack && typeof as.effectsRack.get === 'function');
                if (!checks.has_effects_rack_api) broken.push('api:window.as.effectsRack');
                checks.has_multitrack_api = Boolean(as.multitrack && typeof as.multitrack.insertDocs === 'function');
                if (!checks.has_multitrack_api) broken.push('api:window.as.multitrack');
            }
            return { broken, checks };
        }""",
        {"requiredMenus": REQUIRED_MENUS, "requiredCommands": REQUIRED_COMMANDS},
    )

    broken: list[str] = probe.get("broken", [])
    result = {
        "ok": len(broken) == 0,
        "upstream_commit_pinned": capabilities.upstream_commit_sha,
        "broken_bindings": broken,
        "checks": probe.get("checks", {}),
    }
    if raise_on_drift and broken:
        raise ToolError(
            ErrorCode.UPSTREAM_UI_DRIFT_DETECTED,
            f"Detected {len(broken)} broken Audio Studio UI/API binding(s).",
            details={"broken_bindings": broken},
        )
    return result
