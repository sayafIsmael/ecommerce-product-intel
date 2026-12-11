from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from .base import Contract


class ReviewStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ReviewItem(Contract):
    schema_version: Literal["1"] = "1"
    kind: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    blocking: bool = True
    evidence: dict[str, Any] = Field(default_factory=dict)
    status: ReviewStatus = ReviewStatus.OPEN
