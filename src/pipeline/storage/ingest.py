"""Ingest a migration manifest into assets and source_files.

One asset per SHA-256, every original path kept. Hashing and image metadata are computed before
the write transaction; a missing or corrupt copy aborts the whole batch.
"""

import hashlib
import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from pipeline.storage.db import transaction
from pipeline.storage.reviews import add_review
from pipeline.storage.workspace import sources_dir

NEAR_DUPLICATE_DISTANCE = 6


class IngestError(RuntimeError):
    pass


@dataclass
class IngestReport:
    entries: int = 0
    assets: int = 0
    new_assets: int = 0
    new_sources: int = 0
    exact_duplicates: int = 0
    near_duplicates: int = 0
    reviews: int = 0
    skipped: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"entries={self.entries} assets={self.assets} new_assets={self.new_assets} "
            f"new_sources={self.new_sources} exact_duplicates={self.exact_duplicates} "
            f"near_duplicates={self.near_duplicates} reviews={self.reviews}"
        )


def manifest_path(workspace: Path, dataset: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", dataset):
        raise IngestError(f"invalid dataset name: {dataset!r}")
    return workspace / "state" / "migrations" / f"{dataset}.json"


def read_manifest(workspace: Path, dataset: str) -> dict[str, Any]:
    path = manifest_path(workspace, dataset)
    if not path.exists():
        raise IngestError(f"no migration manifest: {path}")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != "1" or not isinstance(data.get("entries"), list):
        raise IngestError(f"unsupported manifest: {path}")
    return data


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _store_path(workspace: Path, relative: str) -> Path:
    path = (workspace / relative).resolve()
    if not path.is_relative_to(sources_dir(workspace).resolve()):
        raise IngestError(f"manifest destination escapes the source store: {relative}")
    return path


def _metadata(path: Path) -> tuple[int, int, str]:
    with Image.open(path) as image:
        oriented: Image.Image = ImageOps.exif_transpose(image)
        width, height = oriented.size
        grey = oriented.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        values = list(grey.tobytes())
    bits = 0
    for row in range(8):
        for column in range(8):
            bits = (bits << 1) | (values[row * 9 + column] < values[row * 9 + column + 1])
    return width, height, f"{bits:016x}"


def distance(left: str, right: str) -> int:
    return (int(left, 16) ^ int(right, 16)).bit_count()


def _prepare(workspace: Path, dataset: str) -> tuple[list[dict[str, Any]], list[str]]:
    manifest = read_manifest(workspace, dataset)
    prepared: list[dict[str, Any]] = []
    skipped: list[str] = []
    for entry in manifest["entries"]:
        relative = str(entry.get("dest", ""))
        expected = str(entry.get("sha256", ""))
        path = _store_path(workspace, relative)
        if not path.is_file():
            raise IngestError(f"missing stored copy for {entry.get('original_path')}: {path}")
        actual = sha256(path)
        if actual != expected:
            raise IngestError(f"stored copy is corrupt: {path}")
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise IngestError(f"invalid sha256 in manifest: {expected!r}")
        try:
            width, height, dhash = _metadata(path)
        except (OSError, ValueError) as exc:
            raise IngestError(f"cannot read image {path}: {exc}") from exc
        prepared.append(
            {
                "sha256": expected,
                "extension": path.suffix.lower(),
                "size": int(entry.get("size") or path.stat().st_size),
                "path": relative.replace("\\", "/"),
                "dataset_id": 0,
                "original_path": str(entry.get("original_path", "")),
                "role": str(entry.get("role", "dataset")),
                "width": width,
                "height": height,
                "dhash": dhash,
            }
        )
    return prepared, skipped


def near_duplicate_pairs(rows: list[tuple[str, str | None]]) -> list[tuple[str, str, int]]:
    """(sha1, sha2, distance) for image pairs whose dhash distance is at most the threshold.

    `rows` are (sha256, dhash). Distance 0 counts: a re-encoded copy has other bytes but the same
    hash. Pairs are sorted by (sha1, sha2).
    """
    pairs: list[tuple[str, str, int]] = []
    ordered = sorted(rows)
    for index, (sha_a, dhash_a) in enumerate(ordered):
        if dhash_a is None:
            continue
        for sha_b, dhash_b in ordered[index + 1 :]:
            if dhash_b is None:
                continue
            delta = distance(dhash_a, dhash_b)
            if delta > NEAR_DUPLICATE_DISTANCE:
                continue
            pairs.append((sha_a, sha_b, delta))
    pairs.sort()
    return pairs


def ingest(
    conn: sqlite3.Connection,
    workspace: Path,
    dataset: str,
    *,
    clock: float | None = None,
) -> IngestReport:
    prepared, skipped = _prepare(workspace, dataset)
    now = clock or time.time()
    report = IngestReport(entries=len(prepared), skipped=skipped)
    known_hashes = {row[0] for row in conn.execute("SELECT sha256 FROM assets")}
    unique = {entry["sha256"] for entry in prepared}
    report.exact_duplicates = len(prepared) - len(unique)
    report.assets = len(unique)
    report.new_assets = len(unique - known_hashes)

    with transaction(conn):
        conn.execute(
            "INSERT OR IGNORE INTO datasets(name, created_at) VALUES (?, ?)", (dataset, now)
        )
        dataset_id = int(
            conn.execute("SELECT id FROM datasets WHERE name = ?", (dataset,)).fetchone()[0]
        )
        for entry in prepared:
            row = conn.execute(
                "SELECT id FROM assets WHERE sha256 = ?", (entry["sha256"],)
            ).fetchone()
            if row is None:
                cursor = conn.execute(
                    "INSERT INTO assets(sha256, extension, size, path, width, height, dhash, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        entry["sha256"],
                        entry["extension"],
                        entry["size"],
                        entry["path"],
                        entry["width"],
                        entry["height"],
                        entry["dhash"],
                        now,
                    ),
                )
                asset_id = int(cursor.lastrowid or 0)
            else:
                asset_id = int(row[0])
            before = conn.total_changes
            conn.execute(
                "INSERT OR IGNORE INTO source_files(dataset_id, asset_id, original_path, role, "
                "size, sha256, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    dataset_id,
                    asset_id,
                    entry["original_path"],
                    entry["role"],
                    entry["size"],
                    entry["sha256"],
                    now,
                ),
            )
            if conn.total_changes > before:
                report.new_sources += 1

        rows = [
            (str(row["sha256"]), str(row["dhash"]) if row["dhash"] else None)
            for row in conn.execute(
                "SELECT DISTINCT a.sha256, a.dhash FROM assets a "
                "JOIN source_files s ON s.asset_id = a.id WHERE s.dataset_id = ? "
                "AND s.role = 'dataset' AND a.dhash IS NOT NULL ORDER BY a.sha256",
                (dataset_id,),
            )
        ]
        for sha_a, sha_b, delta in near_duplicate_pairs(rows):
            current = conn.execute("SELECT id FROM assets WHERE sha256 = ?", (sha_a,)).fetchone()
            canonical = conn.execute("SELECT id FROM assets WHERE sha256 = ?", (sha_b,)).fetchone()
            assert current is not None and canonical is not None
            before = conn.total_changes
            conn.execute(
                "INSERT OR IGNORE INTO duplicate_groups(asset_id, canonical_asset_id, kind, "
                "distance, created_at) VALUES (?, ?, 'near', ?, ?)",
                (current[0], canonical[0], delta, now),
            )
            new = add_review(
                conn,
                dataset_id,
                kind="near_duplicate",
                reason="near-duplicate images need a human decision; never merged automatically",
                evidence={"asset": sha_a, "canonical": sha_b, "distance": delta},
                blocking=False,
                clock=now,
            )
            report.near_duplicates += int(conn.total_changes > before)
            report.reviews += int(new is not None)
    return report
