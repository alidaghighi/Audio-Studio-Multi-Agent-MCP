"""Data models for SQLite persistence: jobs, locks, checkpoints, confirmations, and audit records."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_USER = "waiting_for_user"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    NEEDS_RECOVERY = "needs_recovery"


class JobRecord(BaseModel):
    job_id: str
    session_id: str = "default"
    operation: str
    client_profile: str
    state: JobState = JobState.QUEUED
    idempotency_key: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str


class SessionLockRecord(BaseModel):
    session_id: str
    owner_profile: str
    job_id: str
    acquired_at: str
    heartbeat_at: str
    expires_at: str
    paused_for_user: bool = False


class CheckpointRecord(BaseModel):
    checkpoint_id: str
    session_id: str
    job_id: str | None = None
    label: str
    source_path: str
    backup_path: str
    sha256: str
    created_at: str


class AuditRecord(BaseModel):
    audit_id: str
    timestamp: str
    request_id: str
    job_id: str
    session_id: str
    client_profile: str
    operation: str
    execution_route: str
    status: str
    error_code: str | None = None
    input_hashes: dict[str, str] = Field(default_factory=dict)
    output_hashes: dict[str, str] = Field(default_factory=dict)
    details: dict[str, Any] = Field(default_factory=dict)
