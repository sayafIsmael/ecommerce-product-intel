"""URL candidate storage and independent verification results."""

import json
import sqlite3
import time
from collections.abc import Callable

from pipeline.contracts.ports import PageFetcher
from pipeline.core.web import FetchBlocked, FetchError, UrlVerdict, verify_page
from pipeline.storage.db import transaction
from pipeline.storage.reviews import add_review

CandidateRow = sqlite3.Row


def add_candidate(
    conn: sqlite3.Connection,
    *,
    variant_id: int,
    url: str,
    source: str = "agent",
    note: str = "",
    clock: float | None = None,
) -> int:
    now = clock or time.time()
    conn.execute(
        "INSERT OR IGNORE INTO url_candidates(variant_id, url, source, note, status, created_at) "
        "VALUES (?, ?, ?, ?, 'candidate', ?)",
        (variant_id, url, source, note, now),
    )
    row = conn.execute(
        "SELECT id FROM url_candidates WHERE variant_id = ? AND url = ?", (variant_id, url)
    ).fetchone()
    if row is None:
        raise ValueError(f"variant {variant_id} does not exist")
    return int(row[0])


def pending_candidates(conn: sqlite3.Connection, dataset_id: int, limit: int) -> list[CandidateRow]:
    rows = conn.execute(
        "SELECT c.*, v.label, v.size, v.pack, v.shade, v.gtin, p.brand, p.name "
        "FROM url_candidates c JOIN variants v ON v.id = c.variant_id "
        "JOIN products p ON p.id = v.product_id "
        "WHERE p.dataset_id = ? AND c.status = 'candidate' ORDER BY c.id LIMIT ?",
        (dataset_id, limit),
    ).fetchall()
    return list(rows)


def _resolve(conn: sqlite3.Connection, variant_id: int, note: str, now: float) -> None:
    rows = conn.execute(
        "SELECT id, evidence FROM review_items WHERE status = 'open' "
        "AND kind IN ('url_unresolved', 'url_rejected', 'url_blocked') "
        "AND json_extract(evidence, '$.variant_id') = ?",
        (variant_id,),
    ).fetchall()
    for row in rows:
        evidence = json.loads(row["evidence"])
        evidence["resolution"] = {"status": "resolved", "note": note, "at": now}
        conn.execute(
            "UPDATE review_items SET status = 'resolved', evidence = ? WHERE id = ?",
            (json.dumps(evidence, ensure_ascii=False, sort_keys=True), row["id"]),
        )


def verify_pending(
    conn: sqlite3.Connection,
    fetcher: PageFetcher,
    dataset_id: int,
    *,
    limit: int = 10,
    dry_run: bool = False,
    delay: float = 0.0,
    clock: float | None = None,
    on_result: Callable[[str, UrlVerdict], None] | None = None,
) -> dict[str, int]:
    now = clock or time.time()
    candidates = pending_candidates(conn, dataset_id, limit)
    counts = {"verified": 0, "rejected": 0, "review": 0}
    for index, candidate in enumerate(candidates):
        if index and delay > 0:
            time.sleep(delay)
        url = str(candidate["url"])
        try:
            page = fetcher.fetch(url)
            verdict = verify_page(
                url=url,
                page=page,
                brand=str(candidate["brand"]),
                name=str(candidate["name"]),
                variant=str(candidate["label"]),
                size=str(candidate["size"]),
                pack=str(candidate["pack"]),
                shade=str(candidate["shade"]),
                gtin=candidate["gtin"],
            )
        except FetchBlocked as exc:
            verdict = UrlVerdict("review", "blocked", str(exc), {"requested_url": url})
        except FetchError as exc:
            verdict = UrlVerdict("rejected", "unreachable", str(exc), {"requested_url": url})
        verdict.evidence["checked_at"] = now
        counts[verdict.status] += 1
        if on_result is not None:
            on_result(url, verdict)
        if dry_run:
            continue
        with transaction(conn):
            conn.execute(
                "INSERT INTO budget_usage(dataset_id, kind, amount, at) "
                "VALUES (?, 'http_fetch', 1, ?)",
                (dataset_id, now),
            )
            conn.execute(
                "UPDATE url_candidates SET status = ?, verdict = ?, reason = ?, evidence = ?, "
                "verified_at = ? WHERE id = ?",
                (
                    verdict.status,
                    verdict.verdict,
                    verdict.reason,
                    json.dumps(verdict.evidence, ensure_ascii=False, sort_keys=True),
                    now,
                    candidate["id"],
                ),
            )
            if "http_status" in verdict.evidence:
                conn.execute(
                    "INSERT INTO page_snapshots(candidate_id, url, final_url, status, title, "
                    "body_sha256, snippet, fetched_at, evidence) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        candidate["id"],
                        url,
                        verdict.evidence.get("final_url", url),
                        int(verdict.evidence.get("http_status", 0)),
                        verdict.evidence.get("title", ""),
                        verdict.evidence.get("body_sha256", ""),
                        verdict.evidence.get("snippet", ""),
                        now,
                        json.dumps(verdict.evidence, ensure_ascii=False, sort_keys=True),
                    ),
                )
            if verdict.status == "verified":
                conn.execute(
                    "INSERT OR REPLACE INTO verified_sources(variant_id, candidate_id, url, "
                    "final_url, title, evidence, verified_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        candidate["variant_id"],
                        candidate["id"],
                        url,
                        verdict.evidence.get("final_url", url),
                        verdict.evidence.get("title", ""),
                        json.dumps(verdict.evidence, ensure_ascii=False, sort_keys=True),
                        now,
                    ),
                )
                _resolve(conn, int(candidate["variant_id"]), "an exact URL was verified", now)
            else:
                kind = "url_blocked" if verdict.status == "review" else "url_rejected"
                add_review(
                    conn,
                    dataset_id,
                    kind=kind,
                    reason=verdict.reason,
                    evidence={
                        "variant_id": int(candidate["variant_id"]),
                        "url": url,
                        "verdict": verdict.verdict,
                    },
                    blocking=True,
                    clock=now,
                )
    return counts
