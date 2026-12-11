from pydantic import BaseModel, ConfigDict


class Contract(BaseModel):
    """Immutable, closed model. Unknown fields are errors, so drift is caught early."""

    model_config = ConfigDict(extra="forbid", frozen=True)
