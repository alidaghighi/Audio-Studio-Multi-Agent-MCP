"""Unified runtime container assembling coordinator, bridge, files, audio QA, and all operation adapters."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ai_audiostudio.audiostudio.capabilities import CapabilityMatrix
from ai_audiostudio.audiostudio.operations.effects_transport_export import EffectsTransportExportOps
from ai_audiostudio.audiostudio.operations.multitrack import MultitrackOps
from ai_audiostudio.audiostudio.operations.session_and_files import SessionAndFileOps
from ai_audiostudio.audiostudio.operations.waveform import WaveformOps
from ai_audiostudio.bridge.browser_manager import BrowserManager
from ai_audiostudio.bridge.file_bridge import FileBridge
from ai_audiostudio.bridge.process_supervisor import AudioStudioSupervisor
from ai_audiostudio.coordinator.jobs import JobManager
from ai_audiostudio.coordinator.locks import SessionLockManager
from ai_audiostudio.coordinator.scheduler import TaskCoordinator
from ai_audiostudio.coordinator.workflow import WorkflowEngine
from ai_audiostudio.files.backups import BackupManager
from ai_audiostudio.files.workspace import WorkspaceManager
from ai_audiostudio.logging_config import configure_logging
from ai_audiostudio.security.audit import AuditLogger
from ai_audiostudio.security.auth import SecretStore
from ai_audiostudio.security.permissions import PermissionEngine
from ai_audiostudio.settings import AppSettings
from ai_audiostudio.storage.database import Database


class StudioRuntime:
    """Single shared control plane owning database, locks, browser bridge, and allowlisted operations."""

    def __init__(self, settings: AppSettings, *, stderr_only_logs: bool = False) -> None:
        self.settings = settings
        self.settings.ensure_runtime_dirs()
        configure_logging(self.settings.logs_dir, self.settings.log_level, stderr_only=stderr_only_logs)

        self.db = Database(self.settings.database_path)
        self.capabilities = CapabilityMatrix(self.settings.capabilities_path)
        self.secrets = SecretStore(self.settings.config_dir / ".secrets.json")
        self.permissions = PermissionEngine(self.settings.client_profiles_path, self.db)
        self.audit = AuditLogger(self.db)
        self.workspace = WorkspaceManager(self.settings)
        self.backups = BackupManager(self.settings, self.db)
        self.locks = SessionLockManager(self.db)
        self.jobs = JobManager(self.db)
        self.workflows = WorkflowEngine(self.db, self.jobs, self.permissions)

        self.supervisor = AudioStudioSupervisor(self.settings)
        self.browser = BrowserManager(self.settings, self.supervisor)
        self.file_bridge = FileBridge(self.browser, self.workspace)

        self.coordinator = TaskCoordinator(
            capabilities=self.capabilities,
            permissions=self.permissions,
            locks=self.locks,
            jobs=self.jobs,
            audit=self.audit,
            browser=self.browser,
        )

        self.session_ops = SessionAndFileOps(
            settings=self.settings,
            capabilities=self.capabilities,
            supervisor=self.supervisor,
            browser=self.browser,
            file_bridge=self.file_bridge,
            workspace=self.workspace,
            backups=self.backups,
            locks=self.locks,
        )
        self.waveform_ops = WaveformOps(
            browser=self.browser,
            file_bridge=self.file_bridge,
            workspace=self.workspace,
        )
        self.multitrack_ops = MultitrackOps(
            browser=self.browser,
            file_bridge=self.file_bridge,
            workspace=self.workspace,
        )
        self.fx_ops = EffectsTransportExportOps(
            browser=self.browser,
            file_bridge=self.file_bridge,
            workspace=self.workspace,
        )

    async def shutdown(self, *, stop_server: bool = False) -> dict[str, Any]:
        info = await self.browser.disconnect(stop_server=stop_server)
        self.db.close()
        return info

    def resolve_workspace_audio(self, path: str) -> Path:
        return self.workspace.resolve_input_file(path, allow_audio=True, allow_project=False)
