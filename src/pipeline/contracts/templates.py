"""Template and mapping contracts. Describes any CSV template; none is built in."""

import codecs
from enum import StrEnum
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator

from .base import Contract


class MissingPolicy(StrEnum):
    BLANK = "blank"
    BLOCK_ROW = "block_row"
    REVIEW = "review"


class Transform(StrEnum):
    """Closed allow-list: mappings are data and must not execute code."""

    TRIM = "trim"
    UPPER = "upper"
    LOWER = "lower"
    TITLE = "title"
    JOIN = "join"
    DECIMAL_2 = "decimal_2"


class MappingStatus(StrEnum):
    APPROVED = "approved"
    NEEDS_MAPPING = "needs_mapping"


class TemplateColumn(Contract):
    index: int = Field(ge=0)
    name: str
    inferred_type: str = "text"
    samples: tuple[str, ...] = ()
    required: bool = False
    max_length: int | None = Field(default=None, ge=1)


class TemplateSpec(Contract):
    schema_version: Literal["1"] = "1"
    template_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    encoding: str = "utf-8"
    bom: bool = False
    delimiter: str = Field(default=",", min_length=1, max_length=1)
    newline: Literal["\n", "\r\n"] = "\r\n"
    quotechar: str = Field(default='"', min_length=1, max_length=1)
    quoting: Literal["minimal", "all", "nonnumeric", "none"] = "minimal"
    columns: tuple[TemplateColumn, ...] = Field(min_length=1)

    @field_validator("encoding")
    @classmethod
    def _known_encoding(cls, value: str) -> str:
        try:
            codecs.lookup(value)
        except LookupError as exc:
            raise ValueError(f"unknown encoding {value!r}") from exc
        return value

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if [c.index for c in self.columns] != list(range(len(self.columns))):
            raise ValueError("column indexes must be 0..n-1 in file order")
        return self


class ColumnMapping(Contract):
    index: int = Field(ge=0)
    column: str
    status: MappingStatus = MappingStatus.NEEDS_MAPPING
    field: str | None = None
    """Canonical field path, for example 'variant.size'."""
    constant: str | None = None
    sources: tuple[str, ...] = ()
    """Priority order, for example ('label', 'verified_page')."""
    transforms: tuple[Transform, ...] = ()
    validators: tuple[str, ...] = ()
    default: str | None = None
    missing: MissingPolicy = MissingPolicy.REVIEW

    @model_validator(mode="after")
    def _target(self) -> Self:
        if self.field is not None and self.constant is not None:
            raise ValueError(f"{self.column!r}: use 'field' or 'constant', not both")
        if self.status is MappingStatus.APPROVED and self.field is None and self.constant is None:
            raise ValueError(f"{self.column!r}: an approved column needs 'field' or 'constant'")
        return self


class MappingSpec(Contract):
    schema_version: Literal["1"] = "1"
    template_id: str
    template_version: int = Field(ge=1)
    version: int = Field(ge=1)
    columns: tuple[ColumnMapping, ...] = Field(min_length=1)

    def unresolved(self) -> tuple[str, ...]:
        return tuple(c.column for c in self.columns if c.status is not MappingStatus.APPROVED)


def check_mapping(template: TemplateSpec, mapping: MappingSpec) -> list[str]:
    """Reasons a mapping cannot be registered for a template. Empty list means it can."""
    errors: list[str] = []
    if (mapping.template_id, mapping.template_version) != (template.template_id, template.version):
        errors.append("mapping targets a different template or version")
    expected = [(c.index, c.name) for c in template.columns]
    if [(c.index, c.column) for c in mapping.columns] != expected:
        errors.append("mapping columns must match template names and order exactly")
    errors.extend(f"column needs mapping: {name}" for name in mapping.unresolved())
    required = {c.index for c in template.columns if c.required}
    errors.extend(
        f"required column may be left blank: {c.column}"
        for c in mapping.columns
        if c.index in required
        and c.missing is MissingPolicy.BLANK
        and not (c.default or c.constant)
    )
    return errors
