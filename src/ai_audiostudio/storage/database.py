"""SQLite persistence layer for jobs, per-session locks, checkpoints, confirmations, and audit logs."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_audiostudio.storage.models import (
    AuditRecord,
    CheckpointRecord,
    JobRecord,
    JobState,
    SessionLockRecord,
)


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    client_profile TEXT NOT NULL,
    state TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    arguments_json TEXT NOT NULL,
    result_json TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_locks (
    session_id TEXT PRIMARY KEY,
    owner_profile TEXT NOT NULL,
    job_id TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    paused_for_user INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    job_id TEXT,
    label TEXT NOT NULL,
    source_path TEXT NOT NULL,
    backup_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    request_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    client_profile TEXT NOT NULL,
    operation TEXT NOT NULL,
    execution_route TEXT NOT NULL,
    status TEXT NOT NULL,
    error_code TEXT,
    input_hashes_json TEXT NOT NULL,
    output_hashes_json TEXT NOT NULL,
    details_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS confirmation_tokens (
    token TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    client_profile TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS workflow_templates (
    name TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    steps_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA_SQL)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ jobs

    def create_job(
        self,
        *,
        operation: str,
        client_profile: str,
        session_id: str = "default",
        arguments: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        job_id: str | None = None,
        state: JobState = JobState.QUEUED,
    ) -> JobRecord:
        with self._lock:
            if idempotency_key:
                existing = self.get_job_by_idempotency_key(idempotency_key)
                if existing:
                    return existing
            now = utc_now_iso()
            jid = job_id or str(uuid.uuid4())
            self._conn.execute(
                """
                INSERT INTO jobs (job_id, session_id, operation, client_profile, state,
                    idempotency_key, arguments_json, result_json, error_code, error_message,
                    created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)
                """,
                (
                    jid,
                    session_id,
                    operation,
                    client_profile,
                    state.value,
                    idempotency_key,
                    json.dumps(arguments or {}),
                    now,
                    now,
                ),
            )
            self._conn.commit()
            return JobRecord(
                job_id=jid,
                session_id=session_id,
                operation=operation,
                client_profile=client_profile,
                state=state,
                idempotency_key=idempotency_key,
                arguments=arguments or {},
                created_at=now,
                updated_at=now,
            )

    def _row_to_job(self, row: sqlite3.Row) -> JobRecord:
        return JobRecord(
            job_id=row["job_id"],
            session_id=row["session_id"],
            operation=row["operation"],
            client_profile=row["client_profile"],
            state=JobState(row["state"]),
            idempotency_key=row["idempotency_key"],
            arguments=json.loads(row["arguments_json"]),
            result=json.loads(row["result_json"]) if row["result_json"] else None,
            error_code=row["error_code"],
            error_message=row["error_message"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return self._row_to_job(row) if row else None

    def get_job_by_idempotency_key(self, key: str) -> JobRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE idempotency_key = ?", (key,)).fetchone()
            return self._row_to_job(row) if row else None

    def update_job(
        self,
        job_id: str,
        *,
        state: JobState,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> JobRecord | None:
        with self._lock:
            now = utc_now_iso()
            self._conn.execute(
                """
                UPDATE jobs
                SET state = ?, result_json = ?, error_code = ?, error_message = ?, updated_at = ?
                WHERE job_id = ?
                """,
                (
                    state.value,
                    json.dumps(result) if result is not None else None,
                    error_code,
                    error_message,
                    now,
                    job_id,
                ),
            )
            self._conn.commit()
            return self.get_job(job_id)

    def list_jobs(self, limit: int = 50) -> list[JobRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._row_to_job(r) for r in rows]

    # --------------------------------------------------------- session locks

    def get_lock(self, session_id: str) -> SessionLockRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM session_locks WHERE session_id = ?", (session_id,)
            ).fetchone()
            if not row:
                return None
            return SessionLockRecord(
                session_id=row["session_id"],
                owner_profile=row["owner_profile"],
                job_id=row["job_id"],
                acquired_at=row["acquired_at"],
                heartbeat_at=row["heartbeat_at"],
                expires_at=row["expires_at"],
                paused_for_user=bool(row["paused_for_user"]),
            )

    def insert_lock(self, lock: SessionLockRecord) -> bool:
        with self._lock:
            try:
                self._conn.execute(
                    """
                    INSERT INTO session_locks
                    (session_id, owner_profile, job_id, acquired_at, heartbeat_at, expires_at, paused_for_user)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lock.session_id,
                        lock.owner_profile,
                        lock.job_id,
                        lock.acquired_at,
                        lock.heartbeat_at,
                        lock.expires_at,
                        int(lock.paused_for_user),
                    ),
                )
                self._conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def update_lock_heartbeat(self, session_id: str, job_id: str, heartbeat_at: str, expires_at: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE session_locks SET heartbeat_at = ?, expires_at = ?
                WHERE session_id = ? AND job_id = ?
                """,
                (heartbeat_at, expires_at, session_id, job_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def set_lock_paused(self, session_id: str, paused: bool) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE session_locks SET paused_for_user = ? WHERE session_id = ?",
                (int(paused), session_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_lock(self, session_id: str, job_id: str | None = None) -> bool:
        with self._lock:
            if job_id:
                cur = self._conn.execute(
                    "DELETE FROM session_locks WHERE session_id = ? AND job_id = ?",
                    (session_id, job_id),
                )
            else:
                cur = self._conn.execute(
                    "DELETE FROM session_locks WHERE session_id = ?", (session_id,)
                )
            self._conn.commit()
            return cur.rowcount > 0

    # ----------------------------------------------------------- checkpoints

    def record_checkpoint(self, cp: CheckpointRecord) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO checkpoints
                (checkpoint_id, session_id, job_id, label, source_path, backup_path, sha256, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cp.checkpoint_id,
                    cp.session_id,
                    cp.job_id,
                    cp.label,
                    cp.source_path,
                    cp.backup_path,
                    cp.sha256,
                    cp.created_at,
                ),
            )
            self._conn.commit()

    def list_checkpoints(self, session_id: str | None = None, limit: int = 50) -> list[CheckpointRecord]:
        with self._lock:
            if session_id:
                rows = self._conn.execute(
                    "SELECT * FROM checkpoints WHERE session_id = ? ORDER BY created_at DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM checkpoints ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
            return [CheckpointRecord(**dict(r)) for r in rows]

    # ------------------------------------------------------------ audit logs

    def record_audit(self, record: AuditRecord) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO audit_logs
                (audit_id, timestamp, request_id, job_id, session_id, client_profile,
                 operation, execution_route, status, error_code,
                 input_hashes_json, output_hashes_json, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.audit_id,
                    record.timestamp,
                    record.request_id,
                    record.job_id,
                    record.session_id,
                    record.client_profile,
                    record.operation,
                    record.execution_route,
                    record.status,
                    record.error_code,
                    json.dumps(record.input_hashes),
                    json.dumps(record.output_hashes),
                    json.dumps(record.details),
                ),
            )
            self._conn.commit()

    def list_audit_logs(self, limit: int = 100) -> list[AuditRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
            return [
                AuditRecord(
                    audit_id=r["audit_id"],
                    timestamp=r["timestamp"],
                    request_id=r["request_id"],
                    job_id=r["job_id"],
                    session_id=r["session_id"],
                    client_profile=r["client_profile"],
                    operation=r["operation"],
                    execution_route=r["execution_route"],
                    status=r["status"],
                    error_code=r["error_code"],
                    input_hashes=json.loads(r["input_hashes_json"]),
                    output_hashes=json.loads(r["output_hashes_json"]),
                    details=json.loads(r["details_json"]),
                )
                for r in rows
            ]

    # --------------------------------------------------- confirmation tokens

    def save_confirmation_token(
        self, token: str, action: str, client_profile: str, summary: str, expires_at: str
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO confirmation_tokens (token, action, client_profile, summary, created_at, expires_at, used)
                VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (token, action, client_profile, summary, utc_now_iso(), expires_at),
            )
            self._conn.commit()

    def consume_confirmation_token(self, token: str, action: str, client_profile: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM confirmation_tokens WHERE token = ?", (token,)
            ).fetchone()
            if not row or row["used"]:
                return False
            if row["action"] != action or row["client_profile"] != client_profile:
                return False
            if datetime.fromisoformat(row["expires_at"]) < datetime.now(UTC):
                return False
            self._conn.execute("UPDATE confirmation_tokens SET used = 1 WHERE token = ?", (token,))
            self._conn.commit()
            return True

    # ---------------------------------------------------- workflow templates

    def save_workflow_template(self, name: str, description: str, steps: list[dict[str, Any]]) -> None:
        with self._lock:
            now = utc_now_iso()
            self._conn.execute(
                """
                INSERT INTO workflow_templates (name, description, steps_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    description = excluded.description,
                    steps_json = excluded.steps_json,
                    updated_at = excluded.updated_at
                """,
                (name, description, json.dumps(steps), now, now),
            )
            self._conn.commit()

    def list_workflow_templates(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM workflow_templates ORDER BY name ASC").fetchall()
            return [
                {
                    "name": r["name"],
                    "description": r["description"],
                    "steps": json.loads(r["steps_json"]),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]

    def get_workflow_template(self, name: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM workflow_templates WHERE name = ?", (name,)
            ).fetchone()
            if not row:
                return None
            return {
                "name": row["name"],
                "description": row["description"],
                "steps": json.loads(row["steps_json"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
