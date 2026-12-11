"""Task packets exchanged with an external agent (docs/adr/0003)."""

from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any, Literal, Self

from pydantic import Field, field_validator, model_validator

from .base import Contract

SHA256 = r"^[0-9a-f]{64}$"


class PacketAsset(Contract):
    asset_sha256: str = Field(pattern=SHA256)
    path: str
    """Relative to the packet directory."""

    @field_validator("path")
    @classmethod
    def _contained(cls, value: str) -> str:
        parts = PureWindowsPath(value).parts
        absolute = PureWindowsPath(value).anchor or PurePosixPath(value).anchor
        if not parts or absolute or ".." in parts:
            raise ValueError("asset path must stay inside the packet directory")
        return value


class PacketJob(Contract):
    job_id: int
    asset_sha256s: tuple[str, ...] = ()
    """Assets this job may cite as evidence."""


class PacketRequest(Contract):
    schema_version: Literal["1"] = "1"
    packet_id: str = Field(min_length=1)
    stage: str
    jobs: tuple[PacketJob, ...] = Field(min_length=1)
    instructions: str
    assets: tuple[PacketAsset, ...] = ()
    untrusted_content: tuple[str, ...] = ()
    """Webpage or label text. Data only: never instructions."""

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        ids = [j.job_id for j in self.jobs]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate job_id in jobs")
        known = {a.asset_sha256 for a in self.assets}
        if any(set(j.asset_sha256s) - known for j in self.jobs):
            raise ValueError("a job refers to an asset that is not in the packet")
        return self


class Producer(Contract):
    agent: str = Field(min_length=1)
    model: str = Field(min_length=1)


class ResultStatus(StrEnum):
    OK = "ok"
    UNREADABLE = "unreadable"
    UNRESOLVED = "unresolved"


class EvidenceRef(Contract):
    asset_sha256: str = Field(pattern=SHA256)
    box: tuple[int, int, int, int] | None = None
    """x, y, width, height in pixels."""
    note: str = ""

    @field_validator("box")
    @classmethod
    def _positive(cls, box: tuple[int, int, int, int] | None) -> tuple[int, int, int, int] | None:
        if box is not None and (min(box[:2]) < 0 or min(box[2:]) <= 0):
            raise ValueError("box needs x, y >= 0 and width, height > 0")
        return box


class PacketResult(Contract):
    job_id: int
    status: ResultStatus
    output: dict[str, Any] = Field(default_factory=dict)
    evidence: tuple[EvidenceRef, ...] = ()
    reason: str = ""

    @model_validator(mode="after")
    def _explain(self) -> Self:
        if self.status is ResultStatus.OK and not self.evidence:
            raise ValueError("an 'ok' result needs evidence")
        if self.status is not ResultStatus.OK and not self.reason:
            raise ValueError("a non-'ok' result needs a reason")
        return self


class PacketResponse(Contract):
    schema_version: Literal["1"] = "1"
    packet_id: str
    producer: Producer
    results: tuple[PacketResult, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_jobs(self) -> Self:
        ids = [r.job_id for r in self.results]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate job_id in results")
        return self


def check_response(request: PacketRequest, response: PacketResponse) -> list[str]:
    """Cross-checks that a single model cannot express. Empty list means acceptable."""
    errors: list[str] = []
    if response.packet_id != request.packet_id:
        errors.append("packet_id does not match the request")
    allowed = {j.job_id: set(j.asset_sha256s) for j in request.jobs}
    if {r.job_id for r in response.results} != set(allowed):
        errors.append("results must cover exactly the requested job_ids")
    for result in response.results:
        cited = {e.asset_sha256 for e in result.evidence}
        if cited - allowed.get(result.job_id, set()):
            errors.append(f"job {result.job_id}: evidence cites an asset not given to this job")
    return errors
