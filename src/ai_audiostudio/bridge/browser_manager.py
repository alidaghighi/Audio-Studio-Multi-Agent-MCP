"""Non-invasive Playwright/CDP browser manager for unmodified HeyPuter Audio Studio.

- Headed Chromium by default so the user watches AI agents edit live.
- Dedicated persistent profile under <INSTALL_ROOT>/browser-profile (never personal browser profile).
- Strict local-only egress guard blocking all non-loopback network requests by default.
- Never exposes arbitrary JS execution to MCP clients.
"""

from __future__ import annotations

import asyncio
import logging
import re
import urllib.parse
from typing import Any

from playwright.async_api import Browser, BrowserContext, Page, Playwright, Route, async_playwright

from ai_audiostudio.bridge.process_supervisor import AudioStudioSupervisor
from ai_audiostudio.bridge.protocol import BrowserMode, ErrorCode, ToolError
from ai_audiostudio.bridge.state_observer import StateObserver
from ai_audiostudio.platform_paths import detect_host_platform
from ai_audiostudio.settings import AppSettings

logger = logging.getLogger("ai_audiostudio.browser")

ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "audio-studio.puter.localhost"})


def is_allowed_local_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme in ("data", "blob", "about", "chrome-error"):
        return True
    return parsed.scheme in ("http", "ws") and parsed.hostname in ALLOWED_LOOPBACK_HOSTS


class BrowserManager:
    def __init__(self, settings: AppSettings, supervisor: AudioStudioSupervisor) -> None:
        self.settings = settings
        self.supervisor = supervisor
        self.observer = StateObserver()
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._browser_mode: BrowserMode = settings.browser_mode
        self._live_pacing_ms: int = settings.live_pacing_ms
        self._cdp_attached: bool = False
        self._browser_version: str | None = None
        self._session_id: str = "default"

    @property
    def connected(self) -> bool:
        return self._page is not None and not self._page.is_closed() and not self.observer.crashed

    @property
    def browser_mode(self) -> BrowserMode:
        return self._browser_mode if self.connected else "none"

    @property
    def configured_browser_mode(self) -> BrowserMode:
        return self._browser_mode

    @property
    def browser_version(self) -> str | None:
        return self._browser_version

    @property
    def live_pacing_ms(self) -> int:
        return self._live_pacing_ms

    def set_live_pacing(self, ms: int) -> int:
        if not (0 <= ms <= 5000):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "live_pacing_ms must be between 0 and 5000.")
        self._live_pacing_ms = ms
        return self._live_pacing_ms

    async def set_browser_mode(self, mode: BrowserMode) -> dict[str, Any]:
        if mode not in ("headed", "headless"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "browser_mode must be 'headed' or 'headless'.")
        if mode == "headed" and not detect_host_platform(self.settings.platform).display_available:
            raise ToolError(
                ErrorCode.DISPLAY_UNAVAILABLE,
                "Cannot switch to headed mode: no active desktop display (DISPLAY/WAYLAND_DISPLAY) detected.",
            )
        was_connected = self.connected
        self._browser_mode = mode
        if was_connected:
            await self.disconnect(stop_server=False)
            await self.launch(headless=(mode == "headless"))
        return {"browser_mode": self._browser_mode, "restarted": was_connected}

    async def pace(self) -> None:
        if self._live_pacing_ms > 0 and self._browser_mode == "headed":
            await asyncio.sleep(self._live_pacing_ms / 1000.0)

    def _require_page(self) -> Page:
        if self.observer.crashed:
            raise ToolError(
                ErrorCode.PAGE_CRASHED,
                "Audio Studio browser tab crashed. Relaunch or recover the browser session before continuing.",
            )
        if self._page is None or self._page.is_closed():
            raise ToolError(
                ErrorCode.BROWSER_NOT_CONNECTED,
                "Audio Studio browser session is not connected. Call audiostudio_launch first.",
            )
        return self._page

    async def _install_guards(self, context: BrowserContext, page: Page) -> None:
        if self.settings.block_external_egress:
            async def _egress_guard(route: Route) -> None:
                req_url = route.request.url
                if is_allowed_local_url(req_url):
                    await route.continue_()
                else:
                    self.observer.record_blocked_egress(req_url)
                    await route.abort("blockedbyclient")

            await context.route("**/*", _egress_guard)

        page.on("console", lambda msg: self.observer.record_console(msg.type, msg.text))
        page.on("pageerror", lambda err: self.observer.record_page_error(str(err)))
        page.on("crash", lambda _page: self.observer.mark_crashed())

        def _on_dialog(dialog: Any) -> None:
            self.observer.record_dialog(dialog.type, dialog.message)
            asyncio.create_task(dialog.dismiss())

        page.on("dialog", _on_dialog)

    async def launch(
        self,
        *,
        headless: bool | None = None,
        session_id: str = "default",
        verify_integrity: bool = True,
    ) -> dict[str, Any]:
        use_headless = (self._browser_mode == "headless") if headless is None else headless
        if not use_headless and not detect_host_platform(self.settings.platform).display_available:
            raise ToolError(
                ErrorCode.DISPLAY_UNAVAILABLE,
                "Headed Chromium requested but no active desktop display is available. Pass headless=True explicitly for CI.",
            )

        self._browser_mode = "headless" if use_headless else "headed"
        self._session_id = session_id

        # Ensure unmodified local Vite server is running on 127.0.0.1
        server_info = self.supervisor.ensure_running(verify_integrity=verify_integrity)

        if self.connected:
            return {
                "connected": True,
                "already_running": True,
                "browser_mode": self._browser_mode,
                "browser_version": self._browser_version,
                "server": server_info,
            }

        await self.disconnect(stop_server=False)
        self.observer.reset()

        profile_dir = self.settings.browser_profile_dir / session_id
        profile_dir.mkdir(parents=True, exist_ok=True)

        self._pw = await async_playwright().start()
        launch_args = [
            "--autoplay-policy=no-user-gesture-required",
            "--disable-background-timer-throttling",
        ]
        if self.settings.cdp_port:
            launch_args.append("--remote-debugging-address=127.0.0.1")
            launch_args.append(f"--remote-debugging-port={self.settings.cdp_port}")

        self._context = await self._pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=use_headless,
            accept_downloads=True,
            viewport={"width": 1440, "height": 900},
            args=launch_args,
        )
        self._cdp_attached = False
        self._browser_version = self._context.browser.version if self._context.browser else "chromium"
        self._page = self._context.pages[0] if self._context.pages else await self._context.new_page()
        await self._install_guards(self._context, self._page)

        await self._page.goto(self.supervisor.url, wait_until="domcontentloaded", timeout=30000)
        await self._page.locator('[role="menubar"]').wait_for(state="visible", timeout=20000)
        # Wait briefly for autosave check timer (600ms) and shell mount
        await self._page.wait_for_timeout(750)

        return {
            "connected": True,
            "already_running": False,
            "browser_mode": self._browser_mode,
            "browser_version": self._browser_version,
            "url": self.supervisor.url,
            "server": server_info,
            "blocked_external_requests": sorted({e["url"] for e in self.observer.blocked_egress}),
        }

    async def attach_cdp(self, cdp_url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(cdp_url)
        if parsed.scheme not in ("http", "ws") or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ToolError(
                ErrorCode.PERMISSION_DENIED,
                "CDP attach is restricted strictly to local loopback (127.0.0.1 / localhost).",
            )
        await self.disconnect(stop_server=False)
        self.observer.reset()
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.connect_over_cdp(cdp_url)
        self._browser_version = self._browser.version
        self._cdp_attached = True
        self._context = self._browser.contexts[0] if self._browser.contexts else await self._browser.new_context(accept_downloads=True)
        target_page: Page | None = None
        for pg in self._context.pages:
            if is_allowed_local_url(pg.url) and str(self.settings.port) in pg.url:
                target_page = pg
                break
        if target_page is None:
            target_page = await self._context.new_page()
            await self._install_guards(self._context, target_page)
            await target_page.goto(self.supervisor.url, wait_until="domcontentloaded", timeout=30000)
        else:
            await self._install_guards(self._context, target_page)
        await target_page.locator('[role="menubar"]').wait_for(state="visible", timeout=20000)
        self._page = target_page
        return {
            "connected": True,
            "cdp_attached": True,
            "browser_version": self._browser_version,
            "url": target_page.url,
        }

    async def disconnect(self, *, stop_server: bool = False) -> dict[str, Any]:
        closed_browser = False
        try:
            if self._cdp_attached and self._browser is not None:
                await self._browser.close()
                closed_browser = True
            elif self._context is not None:
                await self._context.close()
                closed_browser = True
        except Exception as exc:
            logger.warning("Error closing browser context: %s", exc)
        finally:
            self._page = None
            self._context = None
            self._browser = None
            self._cdp_attached = False
            if self._pw is not None:
                try:
                    await self._pw.stop()
                except Exception:
                    pass
                self._pw = None

        stopped_server = self.supervisor.stop() if stop_server else False
        return {"disconnected": True, "closed_browser": closed_browser, "stopped_server": stopped_server}

    async def recover(self) -> dict[str, Any]:
        """Recover cleanly from a crashed browser tab/context by relaunching in the configured mode."""
        mode = self._browser_mode if self._browser_mode in ("headed", "headless") else self.settings.browser_mode
        await self.disconnect(stop_server=False)
        info = await self.launch(headless=(mode == "headless"), session_id=self._session_id)
        return {"recovered": True, **info}

    async def assert_no_blocking_modal(self) -> None:
        page = self._require_page()
        modal = page.locator('[role="dialog"][aria-modal="true"]')
        if await modal.count() > 0 and await modal.first.is_visible():
            title = (await modal.first.locator(".dialog-title").text_content() or "Modal dialog").strip()
            raise ToolError(
                ErrorCode.UNEXPECTED_MODAL_DIALOG,
                f"Unexpected blocking modal dialog open in Audio Studio: '{title}'. Dismiss or resolve it before continuing.",
                details={"dialog_title": title},
            )

    async def click_menu_path(self, top_menu: str, *submenu_labels: str) -> None:
        """Click a WAI-ARIA menubar path cleanly across OSes using .menu-label matching."""
        page = self._require_page()
        await self.assert_no_blocking_modal()
        await page.locator('[role="menubar"] [role="menuitem"]', has_text=re.compile(f"^{re.escape(top_menu)}$")).first.click()
        await self.pace()

        for idx, label in enumerate(submenu_labels):
            item = page.locator('[role="menu"] [role="menuitem"]').filter(
                has=page.locator(".menu-label", has_text=re.compile(f"^{re.escape(label)}$"))
            ).first
            await item.wait_for(state="visible", timeout=10000)
            if idx < len(submenu_labels) - 1:
                await item.hover()
                await self.pace()
            else:
                await item.click()
                await self.pace()

    async def eval_internal(self, js_fn: str, arg: Any = None) -> Any:
        """Internal-only Playwright evaluation helper used exclusively by pre-reviewed allowlisted adapters."""
        page = self._require_page()
        try:
            if arg is None:
                res = await page.evaluate(js_fn)
            else:
                res = await page.evaluate(js_fn, arg)
            await self.pace()
            return res
        except Exception as exc:
            msg = str(exc)
            if "Target crashed" in msg or "Target page, context or browser has been closed" in msg:
                self.observer.mark_crashed()
                raise ToolError(
                    ErrorCode.PAGE_CRASHED,
                    "Audio Studio browser page crashed or closed unexpectedly during operation.",
                ) from exc
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Browser adapter step failed: {msg[:300]}") from exc

    async def run_command(self, command_id: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run a pre-reviewed Audio Studio CommandRegistry command via window.as.commands.run()."""
        await self.assert_no_blocking_modal()
        return await self.eval_internal(
            """async ({ id, args }) => {
                const as = window.as;
                if (!as) return { error: 'WINDOW_AS_UNAVAILABLE' };
                const cmd = as.commands.get(id);
                if (!cmd) return { error: 'UNKNOWN_COMMAND', id };
                if (!as.commands.isEnabled(id, args)) return { error: 'COMMAND_DISABLED', id };
                const result = await as.commands.run(id, args);
                const doc = as.active;
                return {
                    ok: true,
                    command_id: id,
                    raw_result: typeof result === 'boolean' || typeof result === 'string' || typeof result === 'number' ? result : Boolean(result !== false),
                    active: doc ? {
                        id: doc.id,
                        kind: doc.kind,
                        name: doc.name,
                        sampleRate: doc.sampleRate,
                        channelCount: doc.channelCount,
                        length: doc.length,
                        duration: doc.duration,
                        dirty: doc.dirty,
                        undoLabel: doc.history?.undoLabel || null,
                        redoLabel: doc.history?.redoLabel || null,
                        historyIndex: doc.history?.index ?? 0,
                        historyLength: doc.history?.entries?.length ?? 0,
                    } : null,
                };
            }""",
            {"id": command_id, "args": args},
        )
