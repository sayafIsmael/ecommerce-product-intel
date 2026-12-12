"""Describe a CSV template from its blank file and its field dictionary."""

import csv
import io
import re
from pathlib import Path

from pipeline.contracts.templates import TemplateColumn, TemplateSpec

MAX_RE = re.compile(r"up to (\d+)")


def _read(path: Path) -> tuple[str, bytes]:
    raw = path.read_bytes()
    return raw.decode("utf-8-sig"), raw


def _dictionary(path: Path) -> dict[str, dict[str, str]]:
    text, _ = _read(path)
    return {row["column"]: row for row in csv.DictReader(io.StringIO(text))}


def _entry(name: str, dictionary: dict[str, dict[str, str]]) -> dict[str, str]:
    if name in dictionary:
        return dictionary[name]
    if name.startswith("facet:") and "facet:<name>" in dictionary:
        return dictionary["facet:<name>"]
    return {}


def inspect_template(
    blank: Path, dictionary: Path, *, template_id: str, version: int
) -> TemplateSpec:
    """Header names and order, dialect, and per-column rules from the dictionary."""
    text, raw = _read(blank)
    first = text.splitlines()[0] if text.splitlines() else ""
    names = next(csv.reader(io.StringIO(first)), [])
    if not names:
        raise ValueError(f"{blank} has no header row")
    rules = _dictionary(dictionary)
    columns = []
    for index, name in enumerate(names):
        entry = _entry(name, rules)
        match = MAX_RE.search(entry.get("format", ""))
        columns.append(
            TemplateColumn(
                index=index,
                name=name,
                inferred_type=entry.get("format", "text") or "text",
                samples=(),
                required=entry.get("required_to_create", "").strip().lower() == "yes",
                max_length=int(match.group(1)) if match else None,
            )
        )
    return TemplateSpec(
        template_id=template_id,
        version=version,
        encoding="utf-8",
        bom=raw.startswith(b"\xef\xbb\xbf"),
        newline="\r\n" if b"\r\n" in raw else "\n",
        quoting="all" if first.startswith('"') else "minimal",
        columns=tuple(columns),
    )
