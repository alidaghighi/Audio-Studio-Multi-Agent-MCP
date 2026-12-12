"""Job lifecycle manager backed by SQLite with state transitions, idempotency, and cancellation."""

from __future__ import annotations

from typing import Any

from ai_audiostudio.storage.database import Database
from ai_audiostudio.storage.models import JobRecord, JobState

VALID_TRANSITIONS: dict[JobState, set[JobState]] = {
    JobState.QUEUED: {JobState.RUNNING, JobState.CANCELLED, JobState.FAILED, JobState.WAITING_FOR_USER},
    JobState.RUNNING: {
        JobState.SUCCEEDED,
        JobState.FAILED,
        JobState.CANCELLED,
        JobState.WAITING_FOR_USER,
        JobState.NEEDS_RECOVERY,
    },
    JobState.WAITING_FOR_USER: {JobState.RUNNING, JobState.CANCELLED, JobState.FAILED, JobState.SUCCEEDED},
    JobState.NEEDS_RECOVERY: {JobState.RUNNING, JobState.FAILED, JobState.CANCELLED},
    JobState.SUCCEEDED: set(),
    JobState.FAILED: set(),
    JobState.CANCELLED: set(),
}


class JobManager:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._cancel_flags: set[str] = set()

    def create(
        self,
        *,
        operation: str,
        client_profile: str,
        session_id: str = "default",
        arguments: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> JobRecord:
        return self.db.create_job(
            operation=operation,
            client_profile=client_profile,
            session_id=session_id,
            arguments=arguments,
            idempotency_key=idempotency_key,
        )

    def get(self, job_id: str) -> JobRecord | None:
        return self.db.get_job(job_id)

    def transition(
        self,
        job_id: str,
        new_state: JobState,
        *,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> JobRecord:
        current = self.db.get_job(job_id)
        if current is None:
            raise ValueError(f"Unknown job_id: {job_id}")
        if new_state != current.state and new_state not in VALID_TRANSITIONS.get(current.state, set()):
            raise ValueError(f"Invalid job transition: {current.state.value} -> {new_state.value}")
        updated = self.db.update_job(
            job_id,
            state=new_state,
            result=result,
            error_code=error_code,
            error_message=error_message,
        )
        assert updated is not None
        return updated

    def request_cancel(self, job_id: str) -> JobRecord | None:
        self._cancel_flags.add(job_id)
        current = self.db.get_job(job_id)
        if current and current.state in (JobState.QUEUED, JobState.WAITING_FOR_USER):
            return self.transition(job_id, JobState.CANCELLED, error_message="Cancelled by request")
        return current

    def is_cancelled(self, job_id: str) -> bool:
        return job_id in self._cancel_flags
