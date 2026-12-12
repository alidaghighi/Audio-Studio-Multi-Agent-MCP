"""Structured audit trail persistence for every MCP operation."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from ai_audiostudio.storage.database import Database, utc_now_iso
from ai_audiostudio.storage.models import AuditRecord

logger = logging.getLogger("ai_audiostudio.audit")


class AuditLogger:
    def __init__(self, db: Database) -> None:
        self.db = db

    def log(
        self,
        *,
        request_id: str,
        job_id: str,
        session_id: str,
        client_profile: str,
        operation: str,
        execution_route: str,
        status: str,
        error_code: str | None = None,
        input_hashes: dict[str, str] | None = None,
        output_hashes: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditRecord:
        record = AuditRecord(
            audit_id=str(uuid.uuid4()),
            timestamp=utc_now_iso(),
            request_id=request_id,
            job_id=job_id,
            session_id=session_id,
            client_profile=client_profile,
            operation=operation,
            execution_route=execution_route,
            status=status,
            error_code=error_code,
            input_hashes=input_hashes or {},
            output_hashes=output_hashes or {},
            details=details or {},
        )
        self.db.record_audit(record)
        logger.info(
            "operation=%s status=%s route=%s",
            operation,
            status,
            execution_route,
            extra={
                "request_id": request_id,
                "job_id": job_id,
                "session_id": session_id,
                "operation": operation,
                "client_profile": client_profile,
                "error_code": error_code,
            },
        )
        return record
