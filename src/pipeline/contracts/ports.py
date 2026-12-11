"""Provider and stage interfaces. Adapters arrive with the phase that needs them."""

import sqlite3
from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import BaseModel

from .base import Contract
from .jobs import Job


class OcrLine(Contract):
    text: str
    box: tuple[int, int, int, int]
    confidence: float


class SearchHit(Contract):
    url: str
    title: str = ""


class Page(Contract):
    url: str
    final_url: str
    status: int
    body: str
    """Untrusted external content."""


class OcrProvider(Protocol):
    def read(self, image: bytes) -> Sequence[OcrLine]: ...


class VisionProvider(Protocol):
    def describe(self, images: Sequence[bytes], instructions: str) -> dict[str, Any]: ...


class SearchProvider(Protocol):
    def search(self, query: str, limit: int) -> Sequence[SearchHit]: ...


class PageFetcher(Protocol):
    def fetch(self, url: str) -> Page: ...


class LanguageModel(Protocol):
    def complete(self, instructions: str, data: dict[str, Any]) -> dict[str, Any]: ...


class Stage(Protocol):
    name: str
    version: str
    phase: int
    output_model: type[BaseModel]

    def execute(self, job: Job) -> BaseModel:
        """Do the work. No database writes here."""
        ...

    def commit(self, conn: sqlite3.Connection, job: Job, output: BaseModel) -> None:
        """Write stage tables inside the same transaction that completes the job."""
        ...
