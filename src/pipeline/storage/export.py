"""Export discovered products. Only committed rows are exported; nothing is inferred here."""

import csv
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

COLUMNS = (
    "product_id",
    "variant_id",
    "brand",
    "product_name",
    "variant_label",
    "size",
    "pack",
    "shade",
    "gtin",
    "price_bdt",
    "price_raw",
    "price_basis",
    "price_status",
    "exact_url",
    "suggested_url",
    "url_status",
    "source_images",
    "original_paths",
    "evidence_regions",
    "review_open",
    "confidence",
)


@dataclass
class ExportReport:
    out: Path
    rows: int
    unresolved_urls: int
    price_conflicts: int
    review_open: int


def _safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _rows(conn: sqlite3.Connection, dataset_id: int) -> list[dict[str, Any]]:
    variants = conn.execute(
        "SELECT v.*, p.brand, p.name, p.category FROM variants v "
        "JOIN products p ON p.id = v.product_id WHERE p.dataset_id = ? ORDER BY p.id, v.id",
        (dataset_id,),
    ).fetchall()
    result: list[dict[str, Any]] = []
    for variant in variants:
        variant_id = int(variant["id"])
        images = conn.execute(
            "SELECT DISTINCT a.sha256, a.path, r.x, r.y, r.width, r.height, r.role "
            "FROM observations o JOIN regions r ON r.id = o.region_id "
            "JOIN assets a ON a.id = r.asset_id "
            "WHERE o.variant_id = ? ORDER BY a.sha256, r.id",
            (variant_id,),
        ).fetchall()
        originals: list[str] = []
        for image in images:
            paths = conn.execute(
                "SELECT original_path FROM source_files s JOIN assets a ON a.id = s.asset_id "
                "WHERE a.sha256 = ? ORDER BY original_path",
                (image["sha256"],),
            ).fetchall()
            originals.extend(str(row[0]) for row in paths)
        prices = conn.execute(
            "SELECT raw_text, amount_minor, basis, status FROM price_observations "
            "WHERE variant_id = ? ORDER BY id",
            (variant_id,),
        ).fetchall()
        accepted = {int(price["amount_minor"]) for price in prices if price["status"] == "accepted"}
        if any(price["status"] == "conflict" for price in prices) or len(accepted) > 1:
            price_bdt, price_status = "", "conflict"
        elif len(accepted) == 1:
            price_bdt, price_status = f"{next(iter(accepted)) / 100:.2f}", "accepted"
        elif prices:
            price_bdt, price_status = "", "review"
        else:
            price_bdt, price_status = "", ""
        verified = conn.execute(
            "SELECT url, final_url FROM verified_sources WHERE variant_id = ? "
            "ORDER BY verified_at DESC, id DESC LIMIT 1",
            (variant_id,),
        ).fetchone()
        candidates = conn.execute(
            "SELECT url, status, verdict FROM url_candidates WHERE variant_id = ? ORDER BY id",
            (variant_id,),
        ).fetchall()
        # Unverified but plausible: fetch blocked, or brand/product/size matched but the
        # free-text variant label (a photo tagline) is not on the page.
        suggested_url = next(
            (
                str(row["url"])
                for row in candidates
                if row["verdict"] in ("blocked", "ambiguous_variant", "wrong_variant", "wrong_pack")
            ),
            "",
        )
        if verified is not None:
            suggested_url = ""
        if verified is not None:
            exact_url, url_status = str(verified["url"]), "verified"
        elif candidates:
            statuses = {str(row["status"]) for row in candidates}
            exact_url = ""
            url_status = (
                "review"
                if "review" in statuses
                else ("rejected" if statuses <= {"rejected"} else "candidate")
            )
        else:
            exact_url, url_status = "", "unresolved"
        reviews = conn.execute(
            "SELECT COUNT(*) FROM review_items r WHERE r.dataset_id = ? AND r.status = 'open' "
            "AND r.blocking = 1 AND (json_extract(r.evidence, '$.variant_id') = ? OR EXISTS ("
            "SELECT 1 FROM observations o JOIN regions g ON g.id = o.region_id "
            "JOIN assets a ON a.id = g.asset_id WHERE o.variant_id = ? AND a.sha256 = "
            "json_extract(r.evidence, '$.asset')))",
            (dataset_id, variant_id, variant_id),
        ).fetchone()
        confidence = conn.execute(
            "SELECT COALESCE(MAX(confidence), 0) FROM observations WHERE variant_id = ?",
            (variant_id,),
        ).fetchone()
        result.append(
            {
                "product_id": int(variant["product_id"]),
                "variant_id": variant_id,
                "brand": variant["brand"],
                "product_name": variant["name"],
                "variant_label": variant["label"],
                "size": variant["size"],
                "pack": variant["pack"],
                "shade": variant["shade"],
                "gtin": variant["gtin"] or "",
                "price_bdt": price_bdt,
                "price_raw": "; ".join(str(price["raw_text"]) for price in prices),
                "price_basis": "; ".join(sorted({str(price["basis"]) for price in prices})),
                "price_status": price_status,
                "exact_url": exact_url,
                "suggested_url": suggested_url,
                "url_status": url_status,
                "source_images": "; ".join(sorted({str(image["sha256"]) for image in images})),
                "original_paths": "; ".join(sorted(set(originals))),
                "evidence_regions": "; ".join(
                    f"{image['sha256']}:{image['x']},{image['y']},{image['width']},"
                    f"{image['height']}:{image['role']}"
                    for image in images
                ),
                "review_open": int(reviews[0] if reviews else 0),
                "confidence": f"{float(confidence[0] if confidence else 0):.3f}",
            }
        )
    return result


def export_discoveries(
    conn: sqlite3.Connection,
    *,
    dataset_id: int,
    out: Path,
    force: bool = False,
) -> ExportReport:
    if out.exists() and not force:
        raise FileExistsError(f"refusing to overwrite {out} (use --force)")
    rows = _rows(conn, dataset_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_name(out.name + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: _safe(row[name]) for name in COLUMNS})
    os.replace(temp, out)
    return ExportReport(
        out=out,
        rows=len(rows),
        unresolved_urls=sum(1 for row in rows if row["url_status"] == "unresolved"),
        price_conflicts=sum(1 for row in rows if row["price_status"] == "conflict"),
        review_open=sum(int(row["review_open"]) for row in rows),
    )
