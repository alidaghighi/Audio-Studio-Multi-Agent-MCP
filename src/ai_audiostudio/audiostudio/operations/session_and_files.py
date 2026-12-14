"""Session lifecycle, diagnostics, workspace files, projects, backups, and metadata operations."""

from __future__ import annotations

import platform
import uuid
from pathlib import Path
from typing import Any

from ai_audiostudio import __version__
from ai_audiostudio.audio.audition_export import convert_session_to_audition, sanitize_stem
from ai_audiostudio.audiostudio.capabilities import CapabilityMatrix
from ai_audiostudio.audiostudio.drift_detector import check_upstream_drift
from ai_audiostudio.audiostudio.integrity import verify_upstream_integrity
from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.file_bridge import FileBridge
from ai_audiostudio.bridge.health import run_health_check
from ai_audiostudio.bridge.process_supervisor import AudioStudioSupervisor
from ai_audiostudio.bridge.protocol import BrowserMode, ErrorCode, ToolError
from ai_audiostudio.coordinator.locks import SessionLockManager
from ai_audiostudio.files.backups import BackupManager
from ai_audiostudio.files.hashing import sha256_file
from ai_audiostudio.files.validation import resolve_within_roots
from ai_audiostudio.files.workspace import WorkspaceManager
from ai_audiostudio.settings import AppSettings


class SessionAndFileOps:
    def __init__(
        self,
        *,
        settings: AppSettings,
        capabilities: CapabilityMatrix,
        supervisor: AudioStudioSupervisor,
        browser: BrowserManager,
        file_bridge: FileBridge,
        workspace: WorkspaceManager,
        backups: BackupManager,
        locks: SessionLockManager,
    ) -> None:
        self.settings = settings
        self.capabilities = capabilities
        self.supervisor = supervisor
        self.browser = browser
        self.file_bridge = file_bridge
        self.workspace = workspace
        self.backups = backups
        self.locks = locks
        self._working_sources: dict[str, tuple[Path, str]] = {}

    async def get_status(self) -> dict[str, Any]:
        srv = self.supervisor.status()
        lock = self.locks.status("default")
        if not self.browser.connected:
            return {
                "application": "HeyPuter Audio Studio",
                "connected": False,
                "browser_mode": "none",
                "configured_browser_mode": self.browser.configured_browser_mode,
                "local_server": srv,
                "session_lock": lock,
            }
        live = await self.browser.eval_internal(
            """() => {
                const as = window.as;
                const d = as?.active || null;
                return {
                    title: document.title,
                    window_as_present: Boolean(as),
                    window_puter_present: Boolean(window.puter),
                    editor_mode: d ? (d.kind === 'session' ? 'multitrack' : 'waveform') : 'empty',
                    active_document: d ? d.name : null,
                    open_documents_count: as ? as.documents.length : 0,
                    playback_state: as?.engine?.state || 'stopped',
                    status_message: as?.statusMessage || '',
                };
            }"""
        )
        return {
            "application": "HeyPuter Audio Studio",
            "connected": True,
            "browser_mode": self.browser.browser_mode,
            "live_pacing_ms": self.browser.live_pacing_ms,
            "local_server": srv,
            "session_lock": lock,
            **live,
        }

    def get_version_info(self) -> dict[str, Any]:
        return {
            "mcp_server_version": __version__,
            "host_platform": self.settings.resolved_platform,
            "host_architecture": platform.machine().lower(),
            "audio_studio_version": self.capabilities.application_version,
            "audio_studio_license": self.capabilities.application_license,
            "pinned_upstream_commit_sha": self.capabilities.upstream_commit_sha,
            "audio_studio_last_commit_sha": self.capabilities.audio_studio_last_commit_sha,
            "browser_version": self.browser.browser_version,
            "browser_mode": self.browser.configured_browser_mode,
            "local_only": self.settings.local_only,
        }

    def get_capabilities(self) -> dict[str, Any]:
        return {
            "summary": self.capabilities.summary(),
            "operations": self.capabilities.all_operations(),
        }

    async def launch(self, *, headless: bool | None = None, session_id: str = "default") -> dict[str, Any]:
        return await self.browser.launch(headless=headless, session_id=session_id)

    async def attach_browser(self, cdp_url: str) -> dict[str, Any]:
        return await self.browser.attach_cdp(cdp_url)

    async def disconnect(self, *, stop_server: bool = False) -> dict[str, Any]:
        return await self.browser.disconnect(stop_server=stop_server)

    async def set_browser_mode(self, mode: BrowserMode) -> dict[str, Any]:
        return await self.browser.set_browser_mode(mode)

    def set_live_pacing(self, pacing_ms: int) -> dict[str, Any]:
        val = self.browser.set_live_pacing(pacing_ms)
        return {"live_pacing_ms": val}

    def pause_for_user(self, session_id: str = "default") -> dict[str, Any]:
        return self.locks.pause_for_user(session_id)

    async def resume_after_user(self, session_id: str = "default") -> dict[str, Any]:
        state = self.locks.resume_after_user(session_id)
        if self.browser.connected:
            await self.browser.assert_no_blocking_modal()
            state["active_document"] = await self.get_active_document()
        return state

    async def get_active_document(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const as = window.as;
                const d = as?.active;
                if (!d) return { active: false };
                return {
                    active: true,
                    id: d.id,
                    kind: d.kind,
                    editor_mode: d.kind === 'session' ? 'multitrack' : 'waveform',
                    name: d.name,
                    sampleRate: d.sampleRate,
                    channelCount: d.channelCount,
                    length: d.length,
                    duration: d.duration,
                    bitDepth: d.info?.bitDepth ?? null,
                    dirty: d.dirty,
                    cursor: d.cursor,
                    selection: d.selection ? { start: d.selection.start, end: d.selection.end } : null,
                    markerCount: d.state?.markers?.length ?? 0,
                    undoLabel: d.history?.undoLabel || null,
                    redoLabel: d.history?.redoLabel || null,
                    historyIndex: d.history?.index ?? 0,
                    historyLength: d.history?.entries?.length ?? 0,
                };
            }"""
        )

    async def list_documents(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const as = window.as;
                const activeId = as?.active?.id || null;
                const docs = (as?.documents || []).map(d => ({
                    id: d.id,
                    kind: d.kind,
                    editor_mode: d.kind === 'session' ? 'multitrack' : 'waveform',
                    name: d.name,
                    active: d.id === activeId,
                    sampleRate: d.sampleRate ?? null,
                    channelCount: d.channelCount ?? null,
                    duration: d.duration ?? null,
                    dirty: Boolean(d.dirty),
                }));
                return {
                    count: docs.length,
                    active_id: activeId,
                    documents: docs,
                };
            }"""
        )

    async def switch_document(self, doc_id: str) -> dict[str, Any]:
        if not doc_id or not doc_id.strip():
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "doc_id must be a non-empty document ID or open filename.")
        res = await self.browser.eval_internal(
            """(query) => {
                const as = window.as;
                const docs = as?.documents || [];
                let target = docs.find(d => d.id === query);
                if (!target) {
                    const byName = docs.filter(d => d.name === query);
                    if (byName.length === 1) target = byName[0];
                    else if (byName.length > 1) return { error: 'AMBIGUOUS_NAME', matches: byName.map(d => d.id) };
                }
                if (!target) return { error: 'DOCUMENT_NOT_FOUND', available: docs.map(d => ({ id: d.id, name: d.name, kind: d.kind })) };
                as.activate(target);
                return { ok: true, id: target.id, name: target.name, kind: target.kind };
            }""",
            doc_id.strip(),
        )
        if res.get("error"):
            raise ToolError(
                ErrorCode.INVALID_ARGUMENT,
                f"Cannot switch to document '{doc_id}': {res['error']}",
                details=res,
            )
        await self.browser.pace()
        return await self.get_active_document()

    async def get_editor_mode(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const d = window.as?.active;
                const mode = d ? (d.kind === 'session' ? 'multitrack' : 'waveform') : 'empty';
                return { editor_mode: mode, document_kind: d?.kind || null };
            }"""
        )

    async def get_playback_state(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const as = window.as;
                return {
                    state: as?.engine?.state || 'stopped',
                    playing: Boolean(as?.engine?.playing),
                    playhead_frames: as ? Math.round(as.playhead) : 0,
                    sample_rate: as?.active?.sampleRate || as?.engine?.rate || 48000,
                    loop: Boolean(as?.loop),
                    audio_context_state: as?.engine?.ctx?.state || 'uninitialized',
                };
            }"""
        )

    def get_recent_errors(self) -> dict[str, Any]:
        return self.browser.observer.snapshot()

    async def run_diagnostics(self, *, include_drift: bool = True) -> dict[str, Any]:
        health = await run_health_check(self.settings, self.supervisor, self.browser)
        if include_drift and self.browser.connected:
            health["drift"] = await check_upstream_drift(self.browser, self.capabilities, raise_on_drift=False)
        return health

    def verify_upstream_integrity(self) -> dict[str, Any]:
        res = verify_upstream_integrity(
            self.settings.audio_studio_path, self.settings.upstream_manifest_path
        )
        return res.model_dump()

    # ------------------------------------------------------------ file & project ops

    async def open_audio(self, path: str, *, use_working_copy: bool = True) -> dict[str, Any]:
        source = self.workspace.resolve_input_file(path, allow_audio=True, allow_project=False)
        source_hash = sha256_file(source)
        if use_working_copy:
            target_to_open, _ = self.workspace.create_working_copy(source)
        else:
            target_to_open = source

        doc = await self.file_bridge.open_local_files([target_to_open], expect_kind="audio")
        self._working_sources[doc["id"]] = (source, source_hash)

        # Verify source was completely untouched
        post_hash = sha256_file(source)
        return {
            "opened": True,
            "document": doc,
            "source_path": str(source),
            "working_copy_path": str(target_to_open),
            "source_protected": use_working_copy and (post_hash == source_hash),
            "_input_hashes": {source.name: source_hash},
            "_verification": {"source_sha256_unchanged": post_hash == source_hash},
        }

    async def open_project(self, path: str) -> dict[str, Any]:
        source = self.workspace.resolve_input_file(path, allow_audio=False, allow_project=True)
        source_hash = sha256_file(source)
        working, _ = self.workspace.create_working_copy(source)
        doc = await self.file_bridge.open_local_files([working], expect_kind="session")
        self._working_sources[doc["id"]] = (source, source_hash)
        return {
            "opened": True,
            "project": doc,
            "source_path": str(source),
            "working_copy_path": str(working),
            "_input_hashes": {source.name: source_hash},
        }

    async def create_project(
        self,
        *,
        name: str = "Untitled Session",
        template: str = "none",
        sample_rate: int = 48000,
        bit_depth: int = 32,
        master_channels: int = 2,
    ) -> dict[str, Any]:
        page = self.browser._require_page()
        await self.browser.assert_no_blocking_modal()
        await self.browser.click_menu_path("File", "New", "Multitrack Session...")
        dialog = page.locator('[role="dialog"]')
        await dialog.wait_for(state="visible", timeout=10000)
        try:
            await dialog.locator('input[aria-label="Session name"]').fill(name)
            tpl_sel = dialog.locator('select[aria-label="Template"]')
            if await tpl_sel.count() > 0:
                opts = await tpl_sel.locator("option").evaluate_all("(o) => o.map(x => x.value)")
                if template in opts:
                    await tpl_sel.select_option(template)
            bit_sel = dialog.locator('select[aria-label="Bit depth"]')
            if await bit_sel.count() > 0 and str(bit_depth) in ("16", "24", "32"):
                await bit_sel.select_option(str(bit_depth))
            mix_sel = dialog.locator('select[aria-label="Mix"]')
            if await mix_sel.count() > 0 and str(master_channels) in ("1", "2", "6"):
                await mix_sel.select_option(str(master_channels))
            rate_sel = dialog.locator('select[aria-label*="Sample rate"], input[aria-label*="Sample rate"]').first
            if await rate_sel.count() > 0:
                tag = await rate_sel.evaluate("(el) => el.tagName")
                if tag == "SELECT":
                    r_opts = await rate_sel.locator("option").evaluate_all("(o) => o.map(x => x.value)")
                    if str(sample_rate) in r_opts:
                        await rate_sel.select_option(str(sample_rate))
                else:
                    await rate_sel.fill(str(sample_rate))
            await dialog.get_by_role("button", name="OK", exact=True).click()
        except Exception as exc:
            if await dialog.is_visible():
                await dialog.get_by_role("button", name="Cancel", exact=True).click()
            raise ToolError(ErrorCode.OPERATION_FAILED, f"Failed creating multitrack session: {exc}") from exc

        await page.wait_for_function("() => window.as?.active?.kind === 'session'", timeout=15000)
        doc = await self.get_active_document()
        return {"created": True, "project": doc}

    async def save_project(self, *, output_path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        doc = await self.get_active_document()
        if not doc.get("active") or doc.get("kind") != "session":
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Active document must be a Multitrack Session to save a project.")
        stem = Path(doc["name"]).stem
        dest = self.workspace.resolve_output_path(
            output_path,
            default_dir=self.settings.projects_dir,
            default_name=f"{stem}.zip",
            overwrite=overwrite,
        )
        backup_info = None
        if dest.exists():
            cp = self.backups.create_backup(dest, label="pre-save-project")
            backup_info = cp.model_dump()
        dl = await self.file_bridge.capture_command_download("file.save", dest)
        return {
            "saved": True,
            "project_archive": dl,
            "backup": backup_info,
            "_output_hashes": {dest.name: dl["output_sha256"]},
        }

    async def save_project_as(self, output_path: str, *, overwrite: bool = False) -> dict[str, Any]:
        return await self.save_project(output_path=output_path, overwrite=overwrite)

    async def close_document(self, *, force: bool = False) -> dict[str, Any]:
        doc = await self.get_active_document()
        if not doc.get("active"):
            return {"closed": False, "reason": "no_active_document"}
        if doc.get("dirty") and not force:
            raise ToolError(
                ErrorCode.USER_CONFIRMATION_REQUIRED,
                f"Document '{doc['name']}' has unsaved changes. Save/export first or pass force=True.",
                details={"action": "close_dirty_document", "document": doc["name"]},
            )
        closed = await self.browser.eval_internal(
            """async (force) => {
                const as = window.as;
                if (!as?.active) return false;
                return Boolean(await as.closeDocument(as.active, { force }));
            }""",
            force,
        )
        return {"closed": bool(closed), "document_name": doc["name"]}

    async def get_project_info(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const as = window.as;
                if (!as) return { documents: [] };
                return {
                    active_id: as.active?.id || null,
                    documents: as.documents.map(d => ({
                        id: d.id,
                        kind: d.kind,
                        name: d.name,
                        sampleRate: d.sampleRate,
                        channelCount: d.channelCount,
                        length: d.length,
                        duration: d.duration,
                        dirty: d.dirty,
                        trackCount: d.kind === 'session' ? (d.state?.tracks?.length || 0) : 1,
                        clipCount: d.kind === 'session' ? (d.state?.clips?.length || 0) : 0,
                        markerCount: d.state?.markers?.length || 0,
                    })),
                };
            }"""
        )

    def create_backup(self, path: str, *, label: str = "manual-backup", session_id: str = "default") -> dict[str, Any]:
        src = self.workspace.resolve_input_file(path, allow_audio=True, allow_project=True)
        cp = self.backups.create_backup(src, session_id=session_id, label=label)
        return {
            "checkpoint": cp.model_dump(),
            "_input_hashes": {src.name: cp.sha256},
            "_output_hashes": {Path(cp.backup_path).name: cp.sha256},
        }

    async def get_metadata(self) -> dict[str, Any]:
        return await self.browser.eval_internal(
            """() => {
                const d = window.as?.active;
                if (!d || d.kind !== 'audio') return { error: 'NO_AUDIO_DOCUMENT' };
                return { name: d.name, meta: { ...(d.state?.meta || {}) } };
            }"""
        )

    async def set_metadata(self, fields: dict[str, str]) -> dict[str, Any]:
        if not fields:
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Provide at least one metadata field to update.")
        res = await self.browser.eval_internal(
            """(fields) => {
                const d = window.as?.active;
                if (!d || d.kind !== 'audio') return { error: 'NO_AUDIO_DOCUMENT' };
                const nextMeta = { ...(d.state.meta || {}) };
                for (const [k, v] of Object.entries(fields)) {
                    const cleaned = String(v ?? '').trim();
                    if (cleaned) nextMeta[k] = cleaned;
                    else delete nextMeta[k];
                }
                d.apply('Edit Metadata', { ...d.state, meta: nextMeta });
                return { ok: true, meta: { ...(d.state.meta || {}) }, undoLabel: d.history?.undoLabel || null };
            }""",
            fields,
        )
        if res.get("error"):
            raise ToolError(ErrorCode.INVALID_ARGUMENT, "Open an audio file in Waveform mode before setting metadata.")
        return res

    async def export_audition_session(
        self,
        *,
        input_path: str | None = None,
        output_dir: str | None = None,
        session_name: str | None = None,
        media_dir: str | None = None,
        make_zip: bool = True,
        make_fcp7: bool = True,
        make_csv: bool = True,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Convert an active live Audio Studio multitrack session or a saved .zip/.asesx into a portable Adobe Audition (.sesx v1.9) package."""
        temp_zip: Path | None = None
        exported_from_live = False

        if input_path is None or not input_path.strip():
            doc = await self.get_active_document()
            if not doc.get("active") or doc.get("kind") != "session":
                raise ToolError(
                    ErrorCode.INVALID_ARGUMENT,
                    "No input_path provided and active Audio Studio document is not a Multitrack Session. "
                    "Pass input_path to an existing .zip/.asesx session, or switch to a Multitrack Session first.",
                )
            live_stem = sanitize_stem(Path(str(doc["name"])).stem)
            staging_dir = self.settings.temp_dir / "audition_staging"
            staging_dir.mkdir(parents=True, exist_ok=True)
            temp_zip = staging_dir / f"{live_stem}_{uuid.uuid4().hex[:8]}.zip"
            await self.save_project(output_path=str(temp_zip), overwrite=True)
            resolved_input = temp_zip
            default_stem = sanitize_stem(session_name) if session_name else live_stem
            exported_from_live = True
        else:
            raw_in = Path(input_path.strip().strip('"').strip("'"))
            candidate: str | Path = raw_in
            if not raw_in.is_absolute():
                for root in (
                    self.settings.projects_dir,
                    self.settings.exports_dir,
                    *self.settings.allowed_media_dirs,
                    self.settings.install_root,
                ):
                    trial = root / raw_in
                    if trial.exists():
                        candidate = trial
                        break
            resolved_input = resolve_within_roots(candidate, self.workspace.readable_roots, must_exist=True)
            default_stem = sanitize_stem(session_name) if session_name else sanitize_stem(resolved_input.stem)

        resolved_media_dir: Path | None = None
        if media_dir and media_dir.strip():
            raw_md = Path(media_dir.strip().strip('"').strip("'"))
            resolved_media_dir = resolve_within_roots(raw_md, self.workspace.readable_roots, must_exist=True)

        if output_dir and output_dir.strip():
            raw_out = Path(output_dir.strip().strip('"').strip("'"))
            target_out = raw_out if raw_out.is_absolute() else (self.settings.exports_dir / raw_out)
            resolved_out = resolve_within_roots(target_out, self.workspace.writable_export_roots, must_exist=False)
        else:
            resolved_out = resolve_within_roots(
                self.settings.exports_dir / f"{default_stem}_Adobe_Audition",
                self.workspace.writable_export_roots,
                must_exist=False,
            )

        try:
            res = convert_session_to_audition(
                resolved_input,
                output_dir=resolved_out,
                session_name=session_name or default_stem,
                media_dir=resolved_media_dir,
                allowed_media_roots=self.workspace.readable_roots,
                make_zip=make_zip,
                make_fcp7=make_fcp7,
                make_csv=make_csv,
                overwrite=overwrite,
            )
            res["exported_from_live_session"] = exported_from_live
            return res
        finally:
            if temp_zip and temp_zip.is_file():
                try:
                    temp_zip.unlink()
                except Exception:
                    pass
