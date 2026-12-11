from enum import StrEnum
from typing import Any

from pydantic import Field

from .base import Contract


class JobState(StrEnum):
    PENDING = "pending"
    LEASED = "leased"
    AWAITING_EXTERNAL = "awaiting_external"
    SUCCEEDED = "succeeded"
    RETRYABLE = "retryable"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"
    BLOCKED_BUDGET = "blocked_budget"
    SUPERSEDED = "superseded"


class JobSpec(Contract):
    """A unit of work. Everything that changes the result belongs here; the provider does not."""

    stage: str = Field(min_length=1)
    stage_version: str = Field(min_length=1)
    input_hashes: tuple[str, ...] = ()
    config_fingerprint: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1)


class Job(Contract):
    id: int
    dataset_id: int
    stage: str
    stage_version: str
    identity: str
    state: JobState
    payload: dict[str, Any]
    output: dict[str, Any] | None = None
    attempt_count: int
    max_attempts: int
    lease_owner: str | None = None
    lease_expires_at: float | None = None
    last_error: str | None = None
