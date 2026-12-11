from typing import Literal, Self

from pydantic import Field, model_validator

from .base import Contract


class ProviderConfig(Contract):
    schema_version: Literal["1"] = "1"
    mode: Literal["agent", "api"] = "agent"
    allow_paid_calls: bool = False

    @model_validator(mode="after")
    def _no_unapproved_spend(self) -> Self:
        if self.mode == "api" and not self.allow_paid_calls:
            raise ValueError("mode 'api' needs allow_paid_calls: true (explicit approval)")
        return self


class WorkflowProfile(Contract):
    schema_version: Literal["1"] = "1"
    dataset: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    assume_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    """Used only when a price shows no currency; such prices are flagged."""
    packet_batch_size: int = Field(default=8, ge=1, le=50)
    max_attempts: int = Field(default=3, ge=1)
