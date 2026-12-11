"""Persist a validated discovery result. All rows commit with the job transaction."""

import json
import re
import sqlite3
import time
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from pipeline.contracts.discovery import DiscoveryOutput, RegionRecord
from pipeline.storage.reviews import add_review

SIMILAR_PRODUCT = 0.9


def key(*parts: str | None) -> str:
    """Casefolded, punctuation-free identity. Empty parts are ignored, never guessed."""
    text = " | ".join(part.strip() for part in parts if part and part.strip())
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[^0-9a-z\u0980-\u09ff]+", " ", text)
    return " ".join(text.split()) or "default"


def _region_id(
    conn: sqlite3.Connection,
    asset_id: int,
    region_index: int,
    region: RegionRecord,
    asset_sha: str,
    job_id: int,
    now: float,
) -> int:
    evidence = json.dumps(
        {"asset": asset_sha, "job": job_id, "region_index": region_index, "note": region.note},
        ensure_ascii=False,
        sort_keys=True,
    )
    conn.execute(
        "INSERT OR IGNORE INTO regions(asset_id, x, y, width, height, role, label, confidence, "
        "note, evidence, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            asset_id,
            region.x,
            region.y,
            region.width,
            region.height,
            region.role,
            region.label,
            region.confidence,
            region.note,
            evidence,
            now,
        ),
    )
    row = conn.execute(
        "SELECT id FROM regions WHERE asset_id = ? AND x = ? AND y = ? AND width = ? "
        "AND height = ? AND role = ?",
        (asset_id, region.x, region.y, region.width, region.height, region.role),
    ).fetchone()
    assert row is not None
    return int(row[0])


def _upsert_product(conn: sqlite3.Connection, dataset_id: int, output: Any, now: float) -> int:
    identity = key(output.brand, output.name)
    row = conn.execute(
        "SELECT id FROM products WHERE dataset_id = ? AND identity_key = ?",
        (dataset_id, identity),
    ).fetchone()
    if row is not None:
        conn.execute(
            "UPDATE products SET category = CASE WHEN category = '' THEN ? ELSE category END "
            "WHERE id = ?",
            (output.category, row[0]),
        )
        return int(row[0])
    cursor = conn.execute(
        "INSERT INTO products(dataset_id, brand, name, category, identity_key, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (dataset_id, output.brand, output.name, output.category, identity, now),
    )
    product_id = int(cursor.lastrowid or 0)
    for other_id, other_key in conn.execute(
        "SELECT id, identity_key FROM products WHERE dataset_id = ? AND id <> ?",
        (dataset_id, product_id),
    ).fetchall():
        if SequenceMatcher(None, identity, other_key).ratio() >= SIMILAR_PRODUCT:
            add_review(
                conn,
                dataset_id,
                kind="possible_duplicate_product",
                reason="two products have very similar names; merge only after a human check",
                evidence={"product_ids": sorted([product_id, int(other_id)])},
                blocking=False,
                clock=now,
            )
    return product_id


def _upsert_variant(conn: sqlite3.Connection, product_id: int, output: Any, now: float) -> int:
    identity = key(output.label, output.size, output.pack, output.shade, output.gtin)
    row = conn.execute(
        "SELECT id FROM variants WHERE product_id = ? AND identity_key = ?",
        (product_id, identity),
    ).fetchone()
    if row is not None:
        return int(row[0])
    cursor = conn.execute(
        "INSERT INTO variants(product_id, label, size, pack, shade, gtin, identity_key, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            product_id,
            output.label,
            output.size,
            output.pack,
            output.shade,
            output.gtin,
            identity,
            now,
        ),
    )
    return int(cursor.lastrowid or 0)


def commit_discovery(
    conn: sqlite3.Connection,
    *,
    dataset_id: int,
    asset_id: int,
    asset_sha: str,
    job_id: int,
    output: DiscoveryOutput,
    producer: dict[str, str] | None = None,
    clock: float | None = None,
) -> dict[str, int]:
    now = clock or time.time()
    counts = {"regions": 0, "products": 0, "variants": 0, "prices": 0, "urls": 0, "reviews": 0}
    region_ids: list[int] = []
    for index, region in enumerate(output.regions):
        region_ids.append(_region_id(conn, asset_id, index, region, asset_sha, job_id, now))
        counts["regions"] += 1
        if region.role == "unreadable":
            new = add_review(
                conn,
                dataset_id,
                kind="unreadable_region",
                reason="a region could not be read and must be inspected by a human",
                evidence={"asset": asset_sha, "region_index": index, "label": region.label},
                blocking=True,
                job_id=job_id,
                clock=now,
            )
            counts["reviews"] += int(new is not None)

    touched: set[int] = set()
    for product in output.products:
        product_id = _upsert_product(conn, dataset_id, product, now)
        counts["products"] += 1
        for variant in product.variants:
            variant_id = _upsert_variant(conn, product_id, variant, now)
            counts["variants"] += 1
            region_id = region_ids[variant.region_index]
            evidence = json.dumps(
                {
                    "asset": asset_sha,
                    "job": job_id,
                    "product": product.name,
                    "variant": variant.label or variant.size,
                    "confidence": variant.confidence,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            conn.execute(
                "INSERT OR IGNORE INTO observations(variant_id, region_id, confidence, evidence, "
                "created_at) VALUES (?, ?, ?, ?, ?)",
                (variant_id, region_id, variant.confidence, evidence, now),
            )
            touched.add(variant_id)
            for price in variant.prices:
                price_region = (
                    region_ids[price.region_index] if price.region_index is not None else region_id
                )
                status = (
                    "review"
                    if price.basis == "profile_assumed" or price.confidence < 0.5
                    else "accepted"
                )
                if price.basis == "profile_assumed":
                    new = add_review(
                        conn,
                        dataset_id,
                        kind="price_currency_assumed",
                        reason="photo price did not show a currency; profile currency was assumed",
                        evidence={
                            "variant_id": variant_id,
                            "raw_text": price.raw_text,
                            "amount_minor": price.amount_minor,
                        },
                        blocking=False,
                        job_id=job_id,
                        clock=now,
                    )
                    counts["reviews"] += int(new is not None)
                conn.execute(
                    "INSERT INTO price_observations(variant_id, region_id, raw_text, amount_minor, "
                    "currency, basis, confidence, status, evidence, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        variant_id,
                        price_region,
                        price.raw_text,
                        price.amount_minor,
                        price.currency,
                        price.basis,
                        price.confidence,
                        status,
                        json.dumps(
                            {"asset": asset_sha, "job": job_id, "note": price.note},
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                        now,
                    ),
                )
                counts["prices"] += 1
            for candidate in variant.urls:
                before = conn.total_changes
                conn.execute(
                    "INSERT OR IGNORE INTO url_candidates(variant_id, url, source, note, status, "
                    "created_at) VALUES (?, ?, ?, ?, 'candidate', ?)",
                    (variant_id, candidate.url, candidate.source, candidate.note, now),
                )
                if conn.total_changes > before:
                    counts["urls"] += 1
            has_url = conn.execute(
                "SELECT COUNT(*) FROM url_candidates WHERE variant_id = ?", (variant_id,)
            ).fetchone()
            if not has_url or not has_url[0]:
                new = add_review(
                    conn,
                    dataset_id,
                    kind="url_unresolved",
                    reason="no exact product detail URL has been found for this variant",
                    evidence={"variant_id": variant_id, "asset": asset_sha},
                    blocking=True,
                    job_id=job_id,
                    clock=now,
                )
                counts["reviews"] += int(new is not None)
    for variant_id in sorted(touched):
        amounts = {
            int(row[0])
            for row in conn.execute(
                "SELECT DISTINCT amount_minor FROM price_observations WHERE variant_id = ? "
                "AND status IN ('accepted', 'review', 'conflict')",
                (variant_id,),
            )
        }
        if len(amounts) > 1:
            group = f"variant:{variant_id}"
            conn.execute(
                "UPDATE price_observations SET status = 'conflict', conflict_group = ? "
                "WHERE variant_id = ? AND status <> 'conflict'",
                (group, variant_id),
            )
            new = add_review(
                conn,
                dataset_id,
                kind="price_conflict",
                reason="several different prices are visible for one variant; all are kept",
                evidence={
                    "variant_id": variant_id,
                    "amounts_minor": sorted(amounts),
                    "group": group,
                },
                blocking=True,
                job_id=job_id,
                clock=now,
            )
            counts["reviews"] += int(new is not None)
    if producer:
        conn.execute(
            "UPDATE attempts SET producer_agent = ?, producer_model = ? "
            "WHERE job_id = ? AND finished_at IS NULL",
            (producer.get("agent"), producer.get("model"), job_id),
        )
    return counts
