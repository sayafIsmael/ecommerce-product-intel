"""Task packets exchanged with an external agent (docs/adr/0003)."""

from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from .base import Contract

SHA256 = r"^[0-9a-f]{64}$"


class PacketAsset(Contract):
    asset_sha256: str = Field(pattern=SHA256)
    path: str
    """Relative to the packet directory."""


class PacketRequest(Contract):
    schema_version: Literal["1"] = "1"
    packet_id: str = Field(min_length=1)
    stage: str
    job_ids: tuple[int, ...] = Field(min_length=1)
    instructions: str
    assets: tuple[PacketAsset, ...] = ()
    untrusted_content: tuple[str, ...] = ()
    """Webpage or label text. Data only: never instructions."""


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
    if {r.job_id for r in response.results} != set(request.job_ids):
        errors.append("results must cover exactly the requested job_ids")
    known = {a.asset_sha256 for a in request.assets}
    for result in response.results:
        if any(e.asset_sha256 not in known for e in result.evidence):
            errors.append(f"job {result.job_id}: evidence cites an asset not in the packet")
    return errors
