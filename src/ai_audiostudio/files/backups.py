"""Timestamped backup and checkpoint manager with SQLite recording."""

from __future__ import annotations

import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

from ai_audiostudio.files.hashing import sha256_file
from ai_audiostudio.files.validation import sanitize_filename
from ai_audiostudio.settings import AppSettings
from ai_audiostudio.storage.database import Database, utc_now_iso
from ai_audiostudio.storage.models import CheckpointRecord


class BackupManager:
    def __init__(self, settings: AppSettings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.settings.backups_dir.mkdir(parents=True, exist_ok=True)

    def create_backup(
        self,
        source_path: Path,
        *,
        session_id: str = "default",
        job_id: str | None = None,
        label: str = "checkpoint",
    ) -> CheckpointRecord:
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        cp_id = uuid.uuid4().hex[:12]
        safe_label = sanitize_filename(label, fallback="checkpoint")
        safe_stem = sanitize_filename(source_path.stem, fallback="audio")
        backup_name = f"{ts}_{safe_stem}_{safe_label}_{cp_id}{source_path.suffix.lower()}"
        backup_path = self.settings.backups_dir / backup_name
        shutil.copy2(source_path, backup_path)
        digest = sha256_file(backup_path)
        rec = CheckpointRecord(
            checkpoint_id=cp_id,
            session_id=session_id,
            job_id=job_id,
            label=label,
            source_path=str(source_path),
            backup_path=str(backup_path),
            sha256=digest,
            created_at=utc_now_iso(),
        )
        self.db.record_checkpoint(rec)
        return rec
