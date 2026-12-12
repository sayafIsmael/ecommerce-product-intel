"""Fetch product pages once and store the facts read from them. Resumable per candidate."""

import sqlite3
import time
from collections.abc import Callable

from pipeline.contracts.ports import PageFetcher
from pipeline.core.facts import EXTRACTOR_VERSION, extract_facts
from pipeline.core.web import FetchBlocked, FetchError
from pipeline.storage.db import transaction

# Pages the verifier accepted, plus pages whose product matched but the free-text variant label
# was not on the page (or the fetch was blocked). The second group is only used on request.
TRUSTED = ("verified",)
PROVISIONAL = ("review",)
# Pages for the same brand and product whose pack size or variant differs. Owner-approved: their
# photos may illustrate a product that has no exact page. They never supply a price.
SIMILAR_VERDICTS = ("wrong_size", "wrong_pack", "wrong_variant", "ambiguous_variant")


def pending(
    conn: sqlite3.Connection,
    dataset_id: int,
    *,
    statuses: tuple[str, ...],
    limit: int,
    similar: bool = False,
) -> list[sqlite3.Row]:
    marks = ",".join("?" for _ in statuses)
    extra = (
        "OR (c.status IN ('rejected', 'review') AND c.verdict IN "
        "('wrong_size', 'wrong_pack', 'wrong_variant', 'ambiguous_variant') "
        "OR (c.verdict = 'wrong_product' AND c.source = 'web-search'))"
        if similar
        else ""
    )
    return list(
        conn.execute(
            "SELECT c.id, c.variant_id, c.url FROM url_candidates c "
            "JOIN variants v ON v.id = c.variant_id JOIN products p ON p.id = v.product_id "
            f"WHERE p.dataset_id = ? AND ((c.status IN ({marks}) "
            "AND (c.status = 'verified' OR c.verdict IN ('ambiguous_variant', 'wrong_variant', "
            f"'wrong_pack'))) {extra}) AND NOT EXISTS (SELECT 1 FROM enrichment_fetches f "
            "WHERE f.candidate_id = c.id AND f.extractor_version = ?) ORDER BY c.id LIMIT ?",
            (dataset_id, *statuses, EXTRACTOR_VERSION, limit),
        ).fetchall()
    )


def enrich_pending(
    conn: sqlite3.Connection,
    fetcher: PageFetcher,
    dataset_id: int,
    *,
    statuses: tuple[str, ...] = TRUSTED,
    limit: int = 20,
    similar: bool = False,
    on_result: Callable[[str, str], None] | None = None,
) -> dict[str, int]:
    """Fetch up to `limit` pages. Each page commits on its own, so a stop loses nothing."""
    counts = {"done": 0, "blocked": 0, "failed": 0}
    for row in pending(conn, dataset_id, statuses=statuses, limit=limit, similar=similar):
        candidate_id, variant_id, url = int(row["id"]), int(row["variant_id"]), str(row["url"])
        now = time.time()
        status, http_status, detail, facts = "done", None, "", []
        try:
            page = fetcher.fetch(url)
            http_status = page.status
            if page.status != 200:
                status, detail = "failed", f"HTTP {page.status}"
            else:
                facts = extract_facts(page.body, page.final_url)
        except FetchBlocked as exc:
            status, detail = "blocked", str(exc)
        except FetchError as exc:
            status, detail = "failed", str(exc)
        with transaction(conn):
            conn.execute("DELETE FROM page_facts WHERE candidate_id = ?", (candidate_id,))
            for fact in facts:
                conn.execute(
                    "INSERT INTO page_facts(candidate_id, variant_id, field, position, value, "
                    "source, url, extractor_version, fetched_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        candidate_id,
                        variant_id,
                        fact.field,
                        fact.position,
                        fact.value,
                        fact.source,
                        url,
                        EXTRACTOR_VERSION,
                        now,
                    ),
                )
            conn.execute(
                "INSERT OR REPLACE INTO enrichment_fetches(candidate_id, status, http_status, "
                "detail, extractor_version, fetched_at) VALUES (?,?,?,?,?,?)",
                (candidate_id, status, http_status, detail, EXTRACTOR_VERSION, now),
            )
        counts[status] += 1
        if on_result:
            on_result(url, f"{status} facts={len(facts)}")
    return counts
