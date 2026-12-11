"""Review queue helpers. Review items are append-only; resolution keeps the evidence."""

import json
import sqlite3
import time
from typing import Any


def add_review(
    conn: sqlite3.Connection,
    dataset_id: int,
    *,
    kind: str,
    reason: str,
    evidence: dict[str, Any] | None = None,
    blocking: bool = True,
    job_id: int | None = None,
    clock: float | None = None,
) -> int | None:
    """Insert an open review item unless an identical open one already exists.

    Identity is kind plus evidence, so re-running an ingest or a stage does not create a queue
    full of duplicates. Returns the row id when a new item was inserted.
    """
    stored = json.dumps(evidence or {}, ensure_ascii=False, sort_keys=True)
    row = conn.execute(
        "SELECT id FROM review_items WHERE dataset_id = ? AND kind = ? AND evidence = ? "
        "AND status = 'open'",
        (dataset_id, kind, stored),
    ).fetchone()
    if row is not None:
        return None
    cursor = conn.execute(
        "INSERT INTO review_items(dataset_id, job_id, kind, reason, blocking, evidence, status, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, 'open', ?)",
        (dataset_id, job_id, kind, reason, int(blocking), stored, clock or time.time()),
    )
    return int(cursor.lastrowid or 0)


def list_reviews(
    conn: sqlite3.Connection, dataset_id: int, status: str | None = "open"
) -> list[sqlite3.Row]:
    if status is None:
        rows = conn.execute(
            "SELECT * FROM review_items WHERE dataset_id = ? ORDER BY id", (dataset_id,)
        )
    else:
        rows = conn.execute(
            "SELECT * FROM review_items WHERE dataset_id = ? AND status = ? ORDER BY id",
            (dataset_id, status),
        )
    return list(rows.fetchall())


def resolve_review(
    conn: sqlite3.Connection, review_id: int, status: str, note: str, clock: float | None = None
) -> sqlite3.Row:
    if status not in ("resolved", "dismissed"):
        raise ValueError("status must be resolved or dismissed")
    row = conn.execute("SELECT * FROM review_items WHERE id = ?", (review_id,)).fetchone()
    if row is None:
        raise KeyError(review_id)
    evidence = json.loads(row["evidence"])
    evidence["resolution"] = {"status": status, "note": note, "at": clock or time.time()}
    conn.execute(
        "UPDATE review_items SET status = ?, evidence = ? WHERE id = ?",
        (status, json.dumps(evidence, ensure_ascii=False, sort_keys=True), review_id),
    )
    updated = conn.execute("SELECT * FROM review_items WHERE id = ?", (review_id,)).fetchone()
    assert isinstance(updated, sqlite3.Row)
    return updated
