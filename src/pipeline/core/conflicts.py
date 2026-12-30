"""Hold back products that the store, an earlier supplier or this batch already has.

Nothing is dropped: a match is held back with the reason and what it matched, for a person to
decide. Names never prove identity, so a name match can be released; a shared barcode cannot.
"""

import csv
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from pipeline.core.rows import BuiltRow

SAME, MAYBE = 0.90, 0.72
REQUIRED = ("name", "handle", "sku")


@dataclass(frozen=True)
class Known:
    ref: str
    """What a person can look up: the product code, or the handle when there is none."""
    name: str
    handle: str
    barcode: str
    sku: str


def _key(brand: str, name: str) -> str:
    text = unicodedata.normalize("NFKD", f"{brand} {name}".lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(sorted(set(re.sub(r"[^a-z0-9 ]+", " ", text).split())))


def _code(value: str) -> str:
    """Barcodes compare without leading zeros, which spreadsheets drop."""
    return value.strip().lstrip("'").lstrip("0")


def _numbers(key: str) -> set[str]:
    return set(re.findall(r"\d+", key))


def read_store_export(path: Path) -> list[Known]:
    """Every variant in the store's own product export. Only a product's first row has its name."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"not a store product export, no column: {', '.join(missing)}")
        known: list[Known] = []
        names: dict[str, str] = {}
        for row in reader:
            slug, sku = (row["handle"] or "").strip(), (row["sku"] or "").strip()
            if row["name"]:
                names[slug] = _key(row.get("brand") or "", row["name"])
            barcode = _code(row.get("barcode") or "")
            known.append(Known(sku or slug, names.get(slug, ""), slug, barcode, sku.lower()))
    if not known:
        raise ValueError("the store export has no products")
    return known


def known_from_rows(rows: Iterable[BuiltRow], label: str) -> list[Known]:
    return [_known(r, f"{label}/{r.values['sku']}") for r in rows if r.ready]


def _known(row: BuiltRow, ref: str) -> Known:
    v = row.values
    return Known(
        ref, _key(v["brand"], v["name"]), v["handle"], _code(v["barcode"]), v["sku"].lower()
    )


def _match(row: BuiltRow, known: list[Known], *, strict: bool) -> tuple[str, str] | None:
    """(kind, ref). Strict, inside one batch: only near-identical names with the same numbers."""
    mine = _known(row, "")
    best: tuple[float, str] = (0.0, "")
    floor = SAME if strict else MAYBE
    matcher = SequenceMatcher(None, "", mine.name)
    for other in known:
        if mine.barcode and mine.barcode == other.barcode:
            return "same_barcode", other.ref
    for other in known:
        if mine.handle == other.handle:
            return "same_handle", other.ref
        if strict and _numbers(mine.name) != _numbers(other.name):
            continue
        matcher.set_seq1(other.name)
        if matcher.real_quick_ratio() < floor or matcher.quick_ratio() < floor:
            continue
        best = max(best, (matcher.ratio(), other.ref))
    if best[0] < floor:
        return None
    return ("same_name" if best[0] >= SAME else "similar_name"), best[1]


def hold_conflicts(
    rows: list[BuiltRow],
    sources: list[tuple[str, list[Known]]],
    release: frozenset[str] = frozenset(),
) -> dict[str, int]:
    """Mark conflicting products `skip`. `release` holds handles a person judged to be different."""
    counts: dict[str, int] = {}
    products: dict[int, list[BuiltRow]] = {}
    for row in rows:
        if row.ready:
            products.setdefault(row.product_id, []).append(row)
    taken = {k.handle for _, known in sources for k in known}
    batch: list[Known] = []
    for members in products.values():
        found: tuple[str, str, str] | None = None
        released = members[0].values["handle"] in release
        for where, known in [*sources, ("this_batch", batch)]:
            for row in members:
                hit = _match(row, known, strict=where == "this_batch")
                if hit and not (released and hit[0] != "same_barcode"):
                    found = (where, *hit)
                    break
            if found:
                break
        if found:
            where, kind, ref = found
            counts[where] = counts.get(where, 0) + 1
            for row in members:
                row.ready = False
                row.values["operation"] = "skip"
                row.reasons = sorted({*row.reasons, f"already_in_{where}:{kind}:{ref}"})
            continue
        if released and members[0].values["handle"] in taken:
            unique = f"{members[0].values['handle']}-{members[0].values['sku'].lower()}"
            for row in members:
                row.values["handle"] = unique
        batch += [_known(row, row.values["sku"]) for row in members]
    return counts


def taken_skus(rows: list[BuiltRow], known: list[Known]) -> list[str]:
    used = {k.sku for k in known if k.sku}
    return [r.values["sku"] for r in rows if r.ready and r.values["sku"].lower() in used]
