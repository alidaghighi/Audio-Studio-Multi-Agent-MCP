"""Non-invasive Playwright file-chooser upload and atomic download bridge."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.workspace import WorkspaceManager


class FileBridge:
    def __init__(self, browser: BrowserManager, workspace: WorkspaceManager) -> None:
        self.browser = browser
        self.workspace = workspace

    async def open_local_files(self, paths: list[Path], *, expect_kind: str | None = None) -> dict[str, Any]:
        page = self.browser._require_page()
        await self.browser.assert_no_blocking_modal()

        prev_count = await self.browser.eval_internal("() => window.as ? window.as.documents.length : 0")
        await page.locator('[role="menubar"] [role="menuitem"]', has_text=re.compile(r"^File$")).first.click()
        await self.browser.pace()

        item = page.locator('[role="menu"] [role="menuitem"]').filter(
            has=page.locator(".menu-label", has_text=re.compile(r"^Open from This Device\.\.\.$"))
        ).first
        async with page.expect_file_chooser(timeout=15000) as fc_info:
            await item.click()
        chooser = await fc_info.value
        await chooser.set_files([str(p) for p in paths])

        # Wait for at least one new document (or active document) to decode
        await page.wait_for_function(
            """({ prevCount, expectKind }) => {
                if (!window.as) return false;
                const d = window.as.active;
                if (!d) return false;
                if (expectKind && d.kind !== expectKind) return false;
                return window.as.documents.length > prevCount || (d.kind === 'audio' ? d.length > 0 : true);
            }""",
            arg={"prevCount": prev_count, "expectKind": expect_kind},
            timeout=30000,
        )
        await self.browser.pace()
        return await self.browser.eval_internal(
            """() => {
                const d = window.as.active;
                return {
                    id: d.id,
                    kind: d.kind,
                    name: d.name,
                    sampleRate: d.sampleRate,
                    channelCount: d.channelCount,
                    length: d.length,
                    duration: d.duration,
                    bitDepth: d.info?.bitDepth ?? null,
                    dirty: d.dirty,
                    documentCount: window.as.documents.length,
                };
            }"""
        )

    async def append_local_files(self, paths: list[Path], *, to_new: bool = False) -> dict[str, Any]:
        page = self.browser._require_page()
        await self.browser.assert_no_blocking_modal()
        prev_len = await self.browser.eval_internal("() => window.as?.active?.length ?? 0")

        await page.locator('[role="menubar"] [role="menuitem"]', has_text=re.compile(r"^File$")).first.click()
        await self.browser.pace()
        append_sub = page.locator('[role="menu"] [role="menuitem"]').filter(
            has=page.locator(".menu-label", has_text=re.compile(r"^Open Append$"))
        ).first
        await append_sub.hover()
        await self.browser.pace()

        target_label = "To New..." if to_new else "To Current..."
        item = page.locator('[role="menu"] [role="menuitem"]').filter(
            has=page.locator(".menu-label", has_text=re.compile(f"^{re.escape(target_label)}$"))
        ).first
        async with page.expect_file_chooser(timeout=15000) as fc_info:
            await item.click()
        chooser = await fc_info.value
        await chooser.set_files([str(p) for p in paths])

        await page.wait_for_function(
            """(prevLen) => Boolean(window.as?.active && window.as.active.length > prevLen)""",
            arg=prev_len,
            timeout=30000,
        )
        await self.browser.pace()
        return await self.browser.eval_internal(
            """() => {
                const d = window.as.active;
                return { name: d.name, length: d.length, duration: d.duration, undoLabel: d.history?.undoLabel || null };
            }"""
        )

    async def export_audio_via_dialog(
        self,
        *,
        format_id: str = "wav",
        destination: Path,
        sample_rate: int | None = None,
        channels: int | None = None,
        bit_depth: int | None = None,
        bitrate: int | None = None,
        compression_level: int | None = None,
        include_metadata: bool = True,
    ) -> dict[str, Any]:
        """Drive Audio Studio's native Download/Export dialog and capture the download atomically."""
        page = self.browser._require_page()
        await self.browser.click_menu_path("File", "Export", "Download to This Device...")

        dialog = page.locator('[role="dialog"]')
        await dialog.wait_for(state="visible", timeout=15000)
        try:
            # Verify requested format is offered by this browser
            fmt_select = dialog.locator('select[aria-label="Format"]')
            available_vals = await fmt_select.locator("option").evaluate_all(
                "(opts) => opts.map((o) => o.value)"
            )
            if format_id not in available_vals:
                await dialog.get_by_role("button", name="Cancel", exact=True).click()
                raise ToolError(
                    ErrorCode.UNSUPPORTED_OPERATION,
                    f"Export format '{format_id}' is not available in this browser/Audio Studio build. Available: {available_vals}",
                    alternatives=available_vals,
                )

            await fmt_select.select_option(format_id)
            await self.browser.pace()

            # Optional format-specific settings (bitrate or FLAC compression level)
            if bitrate is not None:
                br_sel = dialog.locator('select[aria-label*="Bitrate"]')
                if await br_sel.count() > 0:
                    await br_sel.first.select_option(str(bitrate))
            if compression_level is not None:
                lv_sel = dialog.locator('select[aria-label="Compression Level"]')
                if await lv_sel.count() > 0:
                    await lv_sel.first.select_option(str(compression_level))

            # Optional sample type sub-page
            if sample_rate is not None or channels is not None or bit_depth is not None:
                await dialog.locator('button[aria-label="Change sample type"]').click()
                sample_page = dialog.locator('[role="group"][aria-label="Sample type"]')
                await sample_page.wait_for(state="visible", timeout=5000)
                if sample_rate is not None:
                    rate_sel = sample_page.locator('select[aria-label="Sample rate"]')
                    rate_opts = await rate_sel.locator("option").evaluate_all("(o) => o.map(x => x.value)")
                    if str(sample_rate) in rate_opts:
                        await rate_sel.select_option(str(sample_rate))
                    elif "custom" in rate_opts:
                        await rate_sel.select_option("custom")
                        await sample_page.locator('input[aria-label="Custom sample rate (Hz)"]').fill(str(sample_rate))
                if channels is not None:
                    await sample_page.locator('select[aria-label="Channels"]').select_option(str(channels))
                if bit_depth is not None:
                    bit_sel = sample_page.locator('select[aria-label="Bit depth"]')
                    if await bit_sel.is_visible():
                        await bit_sel.select_option(str(bit_depth))
                await sample_page.get_by_role("button", name="OK", exact=True).click()
                await self.browser.pace()

            # Metadata/markers checkbox
            meta_cb = dialog.locator(".io-check input[type='checkbox']")
            if await meta_cb.count() > 0 and await meta_cb.is_checked() != include_metadata:
                await meta_cb.click()

            # Set target filename stem
            name_input = dialog.locator('input[aria-label="File name"]')
            await name_input.fill(destination.name)

            # Capture download atomically into staging path
            staged = self.workspace.stage_path(destination.name)
            try:
                async with page.expect_download(timeout=60000) as dl_info:
                    await dialog.get_by_role("button", name="Download", exact=True).click()
                download = await dl_info.value
                await download.save_as(str(staged))
            except Exception as exc:
                raise ToolError(
                    ErrorCode.DOWNLOAD_TIMEOUT,
                    f"Timed out capturing Audio Studio export download for '{destination.name}': {exc}",
                ) from exc

            out_hash = self.workspace.atomic_commit(staged, destination)
            return {
                "format": format_id,
                "suggested_filename": download.suggested_filename,
                "output_path": str(destination),
                "output_sha256": out_hash,
                "size_bytes": destination.stat().st_size,
            }
        except ToolError:
            raise
        except Exception as exc:
            if await dialog.is_visible():
                cancel_btn = dialog.get_by_role("button", name="Cancel", exact=True)
                if await cancel_btn.count() > 0:
                    await cancel_btn.click()
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Export dialog failed: {exc}") from exc

    async def capture_command_download(
        self, command_id: str, destination: Path, args: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Run a command that triggers downloadBlob() offline (e.g. session ZIP save or CSV markers export)."""
        page = self.browser._require_page()
        await self.browser.assert_no_blocking_modal()
        staged = self.workspace.stage_path(destination.name)
        try:
            async with page.expect_download(timeout=60000) as dl_info:
                res = await self.browser.run_command(command_id, args)
                if res.get("error"):
                    raise ToolError(ErrorCode.OPERATION_FAILED, f"Command {command_id} failed: {res['error']}")
            download = await dl_info.value
            await download.save_as(str(staged))
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError(
                ErrorCode.DOWNLOAD_TIMEOUT,
                f"Timed out waiting for download from '{command_id}': {exc}",
            ) from exc

        out_hash = self.workspace.atomic_commit(staged, destination)
        return {
            "suggested_filename": download.suggested_filename,
            "output_path": str(destination),
            "output_sha256": out_hash,
            "size_bytes": destination.stat().st_size,
        }
