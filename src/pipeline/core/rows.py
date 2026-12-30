"""Build template rows from committed discovery results and page facts.

The mapping file decides which canonical field fills which template column. This module
supplies the canonical values and never invents one: a value without a source stays blank, and
a row whose required values are missing is held back with the reason written down.
"""

import csv
import json
import os
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from pipeline.contracts.templates import (
    ColumnMapping,
    MappingSpec,
    MissingPolicy,
    TemplateSpec,
    Transform,
)
from pipeline.core.listing import (
    category_for,
    description_for,
    seo_description_for,
    seo_title_for,
    sku_for,
)

PhotoPrice = Literal["cost", "retail", "ignore"]
VARIANT_ONLY = "variant."
DOUBTFUL_NAME = re.compile(r"hidden|unreadable|unclear|unknown|illegible|partly|obscured", re.I)
HANDLE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_IMAGES = 10

FIELDS = frozenset(
    {
        "row.operation",
        "product.handle",
        "product.name",
        "product.brand",
        "product.images",
        "variant.option1_name",
        "variant.option1_value",
        "variant.barcode",
        "variant.price",
        "variant.cost_price",
        "variant.status",
        "variant.image",
        "product.categories",
        "product.description",
        "product.seo_title",
        "product.seo_description",
        "variant.sku",
    }
)


@dataclass
class Policy:
    photo_price_as: PhotoPrice = "cost"
    statuses: tuple[str, ...] = ("verified",)
    min_confidence: float = 0.6
    currency: str = "BDT"
    fx: dict[str, Decimal] = field(default_factory=dict)
    """Taka per foreign unit. Empty means foreign prices are not converted."""
    uplift: Decimal = Decimal("1.15")
    photo_fallback: bool = True
    reviewed: dict[int, dict[str, Any]] | None = None
    """Strict mode. A person or agent checked each variant: only that price and photo count."""
    """When nothing else quotes a price, the supplier photo price fills `price` (and is flagged)."""
    checked_images_only: bool = True
    release_doubtful: bool = False
    similar_images: bool = True
    sku_offset: int = 0
    """Added to the variant id in a product code; see migration 007."""
    category_map: dict[str, str] = field(default_factory=dict)
    """Proposed category path -> the path the store already uses."""
    corrections: dict[int, dict[str, str]] = field(default_factory=dict)
    """products.id -> {brand, name}: fixes found by photo review, applied at export time."""
    """Owner-approved: a same-product page of another pack size may supply photos only."""
    """Owner-approved: keep low-confidence or partly legible products, flagged in the report."""
    """Export a photo link only after `enrich images` saw it answer as an image."""


@dataclass
class PageData:
    candidate_id: int
    url: str
    status: str
    facts: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class VariantInput:
    variant_id: int
    product_id: int
    brand: str
    name: str
    label: str
    size: str
    pack: str
    shade: str
    gtin: str
    confidence: float
    photo_prices: list[Decimal]
    pages: list[PageData]
    original_paths: str
    corrected: bool = False


@dataclass
class BuiltRow:
    variant_id: int
    product_id: int
    values: dict[str, str]
    ready: bool
    reasons: list[str]
    report: dict[str, Any]


def _correction(policy: Policy, variant: sqlite3.Row) -> dict[str, str]:
    """The fix for this product. Ids restart in a new database, so the text read must match too."""
    fix = policy.corrections.get(int(variant["product_id"]), {})
    read = f"{variant['brand']} {variant['name']}".lower()
    return fix if fix and fix.get("only_if", "").lower() in read else {}


def gather(conn: sqlite3.Connection, dataset_id: int, policy: Policy) -> list[VariantInput]:
    result: list[VariantInput] = []
    variants = conn.execute(
        "SELECT v.*, p.brand, p.name FROM variants v JOIN products p ON p.id = v.product_id "
        "WHERE p.dataset_id = ? ORDER BY p.id, v.id",
        (dataset_id,),
    ).fetchall()
    for variant in variants:
        vid = int(variant["id"])
        fix = _correction(policy, variant)
        confidence = conn.execute(
            "SELECT COALESCE(MAX(confidence), 0) FROM observations WHERE variant_id = ?", (vid,)
        ).fetchone()[0]
        photo = conn.execute(
            "SELECT amount_minor FROM price_observations WHERE variant_id = ? "
            "AND status = 'accepted' AND currency = ?",
            (vid, policy.currency),
        ).fetchall()
        prices = sorted({Decimal(int(r[0])) / 100 for r in photo})
        marks = ",".join("?" for _ in policy.statuses)
        pages: list[PageData] = []
        for cand in conn.execute(
            "SELECT id, url, status FROM url_candidates WHERE variant_id = ? "
            f"AND status IN ({marks}) AND (status = 'verified' OR verdict IN "
            "('ambiguous_variant', 'wrong_variant', 'wrong_pack')) "
            "ORDER BY CASE status WHEN 'verified' THEN 0 ELSE 1 END, id",
            (vid, *policy.statuses),
        ).fetchall():
            data = PageData(int(cand["id"]), str(cand["url"]), str(cand["status"]))
            for fact in conn.execute(
                "SELECT field, value FROM page_facts WHERE candidate_id = ? "
                "ORDER BY field, position",
                (data.candidate_id,),
            ).fetchall():
                data.facts.setdefault(str(fact["field"]), []).append(str(fact["value"]))
            if policy.checked_images_only and data.facts.get("image"):
                good = {
                    str(r[0])
                    for r in conn.execute(
                        "SELECT url FROM image_checks WHERE http_status IN (200, 206) "
                        "AND lower(content_type) LIKE 'image/%'"
                    )
                }
                data.facts["image"] = [u for u in data.facts["image"] if u in good]
            pages.append(data)
        if policy.similar_images:
            have = {p.candidate_id for p in pages}
            good_images = {
                str(r[0])
                for r in conn.execute(
                    "SELECT url FROM image_checks WHERE http_status IN (200, 206) "
                    "AND lower(content_type) LIKE 'image/%'"
                )
            }
            for cand in conn.execute(
                "SELECT id, url, verdict FROM url_candidates WHERE variant_id = ? "
                "AND status IN ('rejected', 'review') AND (verdict IN ('wrong_size', 'wrong_pack', "
                "'wrong_variant', 'ambiguous_variant') OR (verdict = 'wrong_product' "
                "AND source = 'web-search')) ORDER BY "
                "CASE verdict WHEN 'wrong_size' THEN 0 WHEN 'wrong_pack' THEN 1 "
                "WHEN 'wrong_product' THEN 3 ELSE 2 END, id",
                (vid,),
            ).fetchall():
                if int(cand["id"]) in have:
                    continue
                shots = [
                    str(r[0])
                    for r in conn.execute(
                        "SELECT value FROM page_facts WHERE candidate_id = ? AND field = 'image' "
                        "ORDER BY position",
                        (int(cand["id"]),),
                    )
                    if str(r[0]) in good_images
                ]
                if shots:
                    pages.append(
                        PageData(
                            int(cand["id"]),
                            str(cand["url"]),
                            "closest_image"
                            if cand["verdict"] == "wrong_product"
                            else "similar_image",
                            {"image": shots},
                        )
                    )
        for manual in conn.execute(
            "SELECT url, amount, currency, note FROM manual_prices "
            "WHERE variant_id = ? ORDER BY id",
            (vid,),
        ).fetchall():
            pages.append(
                PageData(
                    0,
                    str(manual["url"]),
                    "search_estimate"
                    if str(manual["note"] or "").upper().startswith("ESTIMATE")
                    else "search",
                    {"price": [str(manual["amount"])], "currency": [str(manual["currency"])]},
                )
            )
        paths = conn.execute(
            "SELECT DISTINCT s.original_path FROM observations o "
            "JOIN regions r ON r.id = o.region_id "
            "JOIN source_files s ON s.asset_id = r.asset_id WHERE o.variant_id = ? "
            "ORDER BY s.original_path",
            (vid,),
        ).fetchall()
        result.append(
            VariantInput(
                variant_id=vid,
                product_id=int(variant["product_id"]),
                brand=fix.get("brand", str(variant["brand"])),
                name=fix.get("name", str(variant["name"])),
                corrected=bool(fix),
                label=str(variant["label"]),
                size=str(variant["size"]),
                pack=str(variant["pack"]),
                shade=str(variant["shade"]),
                gtin=str(variant["gtin"] or ""),
                confidence=float(confidence or 0),
                photo_prices=prices,
                pages=pages,
                original_paths="; ".join(str(p[0]) for p in paths),
            )
        )
    return result


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def compose_name(brand: str, name: str, size: str, *, with_size: bool) -> str:
    """Brand + product (+ size for a single-variant product), each part added only if missing."""
    words = brand.split()
    prefix = words
    lowered = name.lower()
    for keep in range(len(words), 0, -1):
        tail = " ".join(words[len(words) - keep :]).lower()
        if lowered == tail or lowered.startswith(tail + " "):
            prefix = words[: len(words) - keep]
            break
    if brand and brand.lower() in lowered:
        prefix = []
    text = " ".join([*prefix, name]).strip()
    squashed = re.sub(r"\s+", "", text.lower())
    if with_size and size and re.sub(r"\s+", "", size.lower()) not in squashed:
        text = f"{text} {size}"
    return re.sub(r"\s+", " ", text).strip()[:200]


def _money(value: Decimal) -> str:
    return str(int(value)) if value == value.to_integral() else f"{value:.2f}"


def _web_price(
    pages: list[PageData], currency: str
) -> tuple[Decimal | None, PageData | None, list[dict[str, str]], list[str]]:
    """Lowest price among the best-trusted pages that quote the shop currency."""
    seen: list[dict[str, str]] = []
    quotes: list[tuple[int, Decimal, PageData]] = []
    for page in pages:
        price = (page.facts.get("price") or [""])[0]
        cur = (page.facts.get("currency") or [""])[0]
        if not price:
            continue
        seen.append({"url": page.url, "price": price, "currency": cur, "trust": page.status})
        if cur == currency:
            try:
                quotes.append(
                    ({"verified": 0, "review": 1}.get(page.status, 2), Decimal(price), page)
                )
            except InvalidOperation:
                continue
    if not quotes:
        return None, None, seen, []
    best = min(rank for rank, _, _ in quotes)
    top = sorted(((p, page) for rank, p, page in quotes if rank == best), key=lambda t: t[0])
    notes = ["price_sources_differ"] if len({p for p, _ in top}) > 1 else []
    return top[0][0], top[0][1], seen, notes


def _estimate(pages: list[PageData], policy: Policy) -> tuple[Decimal | None, PageData | None, str]:
    """Lowest converted foreign price, rounded to 5 taka. Never used when a BDT price exists."""
    best: tuple[Decimal, PageData, str] | None = None
    for page in pages:
        price = (page.facts.get("price") or [""])[0]
        cur = (page.facts.get("currency") or [""])[0]
        rate = policy.fx.get(cur)
        if not price or rate is None or cur == policy.currency:
            continue
        try:
            taka = Decimal(price) * rate * policy.uplift
        except InvalidOperation:
            continue
        taka = (taka / 5).to_integral_value() * 5
        if taka > 0 and (best is None or taka < best[0]):
            best = (taka, page, f"{price} {cur} x {rate} x {policy.uplift}")
    return (best[0], best[1], best[2]) if best else (None, None, "")


def _images(pages: list[PageData]) -> tuple[list[str], str]:
    for page in pages:
        secure = [u for u in page.facts.get("image", []) if u.startswith("https://")]
        if secure:
            return secure[:MAX_IMAGES], page.url
    return [], ""


def candidate_values(item: VariantInput, policy: Policy) -> tuple[dict[str, str], dict[str, Any]]:
    """Per-variant canonical values and the report that explains them."""
    web, web_page, seen, notes = _web_price(item.pages, policy.currency)
    photo = item.photo_prices[0] if len(item.photo_prices) == 1 else None
    if len(item.photo_prices) > 1:
        notes.append("photo_price_conflict")
    price: Decimal | None = web
    price_kind = "page_bdt" if web is not None else ""
    if web is not None and web_page is not None and web_page.status == "search_estimate":
        price_kind = (
            "estimated_from_comparable_products"
            if web_page.url.startswith("estimate:")
            else "estimated_from_similar_listing"
        )
        notes.append("price_is_an_estimate")
    price_source = (
        f"{'search result' if web_page.status.startswith('search') else 'page'} {web_page.url}"
        if web_page
        else ""
    )
    if web is None:
        estimate, est_page, working = _estimate(item.pages, policy)
        if estimate is not None and est_page is not None:
            price, price_kind = estimate, "estimated_from_foreign_price"
            price_source = f"estimate {working} ({est_page.url})"
            notes.append("price_is_an_estimate")
    cost: Decimal | None = None
    if photo is not None and policy.photo_price_as == "cost":
        cost = photo
    elif photo is not None and policy.photo_price_as == "retail":
        price, price_kind = photo, "supplier_photo"
        price_source = "supplier photo price (treated as retail)"
    if price is None and photo is not None and policy.photo_fallback:
        price, price_kind, cost = photo, "supplier_photo", None
        price_source = "supplier photo price (cost or retail not confirmed)"
        notes.append("price_is_the_photo_price")
    if item.corrected:
        notes.append("name_corrected_after_photo_review")
    images, image_url = _images(item.pages)
    barcode = item.gtin
    if not barcode:
        for page in item.pages:
            value = (page.facts.get("gtin") or [""])[0]
            if re.fullmatch(r"\d{8,14}", value):
                barcode = value
                break
    values = {
        "variant.barcode": barcode,
        "variant.price": _money(price) if price is not None else "",
        "variant.cost_price": _money(cost) if cost is not None else "",
        "variant.status": "active",
        "variant.image": images[0] if images else "",
        "product.images": " | ".join(images),
        "product.brand": item.brand,
    }
    report = {
        "price_source": price_source,
        "price_kind": price_kind,
        "web_prices_seen": seen,
        "photo_price_bdt": ";".join(_money(p) for p in item.photo_prices),
        "photo_price_use": policy.photo_price_as if photo is not None else "",
        "image_count": len(images),
        "image_page": image_url,
        "image_basis": (
            "none"
            if not images
            else "closest_product_page"
            if any(p.url == image_url and p.status == "closest_image" for p in item.pages)
            else "other_pack_same_product"
            if any(p.url == image_url and p.status == "similar_image" for p in item.pages)
            else "exact_product_page"
        ),
        "url_trust": item.pages[0].status if item.pages else "none",
        "source_url": item.pages[0].url if item.pages else "",
        "identity_confidence": f"{item.confidence:.2f}",
        "notes": notes,
    }
    return values, report


def _options(group: list[VariantInput]) -> dict[int, tuple[str, str]]:
    """Option name and a value that is unique inside the product, for every variant."""
    for name, attr in (("Size", "size"), ("Shade", "shade"), ("Variant", "label")):
        values = [getattr(v, attr).strip() for v in group]
        if all(values) and len({x.lower() for x in values}) == len(values):
            return {v.variant_id: (name, x) for v, x in zip(group, values, strict=True)}
    return {
        v.variant_id: (
            "Variant",
            f"{(v.label or v.size or v.shade or 'Option').strip()} #{v.variant_id}",
        )
        for v in group
    }


def _transform(value: str, steps: tuple[Transform, ...]) -> str:
    for step in steps:
        if step is Transform.TRIM:
            value = value.strip()
        elif step is Transform.UPPER:
            value = value.upper()
        elif step is Transform.LOWER:
            value = value.lower()
        elif step is Transform.TITLE:
            value = value.title()
        elif step is Transform.DECIMAL_2 and value:
            value = f"{Decimal(value):.2f}"
    return value


def _guard(value: str) -> str:
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


DOUBT_NOTE = re.compile(
    r"\s*\([^)]*(?:hidden|unreadable|unclear|unknown|illegible|legible|partly|obscured|"
    r"not fully visible)[^)]*\)",
    re.I,
)


def clean_doubtful(name: str) -> str:
    """Drop parenthetical reading notes such as "(variant not legible)" from a name."""
    return DOUBT_NOTE.sub("", name).strip()


# A link, or the name of a photo file that is uploaded to the store together with the CSV.
IMAGE_REF = re.compile(r"(?i)^(https://\S+|[\w.-]+\.(jpe?g|png|webp))$")


ESTIMATES = {
    "closest": "estimated_from_similar_listing",
    "comparable": "estimated_from_comparable_products",
}


def _image_basis(images: list[str]) -> str:
    if not images:
        return "none"
    return "exact_product_page" if images[0].startswith("https://") else "own_photo_file"


def apply_review(
    item: VariantInput, values: dict[str, str], report: dict[str, Any], entry: dict[str, Any]
) -> list[str]:
    """Replace every guessed value with the reviewed one. Returns the reasons to hold the row."""
    if entry.get("only_if", "").lower() not in f"{item.brand} {item.name} {item.size}".lower():
        entry = {}
    if not entry:
        return ["not_reviewed"]
    price, url = str(entry.get("price", "")), str(entry.get("price_url", ""))
    owner = url == "owner"  # the owner gave this price, so there is no web page to cite
    basis = "comparable" if url == "estimate" else str(entry.get("basis", ""))
    if not owner and url != "estimate" and not url.startswith("https://"):
        price = url = ""
    kind = ESTIMATES.get(basis) or ("owner" if owner else "page_bdt")
    if owner or url == "estimate":
        url = ""
    images = [u for u in entry.get("images", []) if IMAGE_REF.match(u)][:MAX_IMAGES]
    photo = item.photo_prices[0] if len(item.photo_prices) == 1 else None
    values["variant.price"] = price
    if not entry.get("cost", True):
        photo = None  # a shared price sticker: whose cost it is, is not known
    values["variant.cost_price"] = str(entry.get("cost_price", "")) or (
        _money(photo) if photo is not None else ""
    )
    if entry.get("sticker"):
        report["photo_price_bdt"] = str(entry["sticker"])
    values["product.images"] = " | ".join(images)
    values["variant.image"] = images[0] if images else ""
    confidence = int(entry.get("confidence", 0))
    report.update(
        price_source=url or ("estimate" if basis else ""),
        price_kind=kind if price else "",
        web_prices_seen=entry.get("seen", []),
        photo_price_use="cost" if values["variant.cost_price"] else "",
        image_count=len(images),
        image_page=str(entry.get("image_page", "")),
        image_basis=_image_basis(images),
        source_url=url,
        url_trust="reviewed" if url else "none",
        review_confidence=confidence,
        review_note=str(entry.get("note", "")),
        release=bool(entry.get("release")),
        hold=str(entry.get("hold", "")),
        notes=[f"confidence:{confidence}"] + ([str(entry["note"])] if entry.get("note") else []),
    )
    return [str(entry["hold"])] if entry.get("hold") else []


def _renamed(item: VariantInput, entry: dict[str, Any]) -> VariantInput:
    """The reviewer's name and size, for a pack that is sold as single units."""
    size = str(entry.get("size", "")) or item.size
    pack = "" if entry.get("size") else item.pack
    return replace(item, name=str(entry.get("name", "")) or item.name, size=size, pack=pack)


def _split_photo_files(row: dict[str, str]) -> None:
    """The store reads links from `image_urls` and uploaded file names from `image_files`."""
    refs = [u for u in row.get("image_urls", "").split(" | ") if u]
    files = [u for u in refs if not u.startswith("https://")]
    if files and "image_files" in row:
        row["image_urls"] = " | ".join(u for u in refs if u not in files)
        row["image_files"] = " | ".join(files)


def build_rows(
    items: list[VariantInput], template: TemplateSpec, mapping: MappingSpec, policy: Policy
) -> list[BuiltRow]:
    if policy.release_doubtful:
        items = [replace(it, name=clean_doubtful(it.name)) for it in items]
    by_column = {c.column: c for c in mapping.columns}
    prepared: dict[int, tuple[dict[str, str], dict[str, Any], list[str]]] = {}
    items = list(items)
    for index, item in enumerate(items):
        values, report = candidate_values(item, policy)
        reasons: list[str] = []
        entry: dict[str, Any] = {}
        if policy.reviewed is not None:
            entry = policy.reviewed.get(item.variant_id, {})
            reasons += apply_review(item, values, report, entry)
            if "not_reviewed" not in reasons:
                item = items[index] = _renamed(item, entry)
        page_confirmed = any(page.status == "verified" for page in item.pages)
        if (
            policy.reviewed is None
            and item.confidence < policy.min_confidence
            and not page_confirmed
        ):
            # A verified page already matched the name, brand and size read from the photo.
            if policy.release_doubtful:
                report["notes"].append("released_low_confidence_reading")
            else:
                reasons.append("low_confidence_identity")
        if DOUBTFUL_NAME.search(item.name) or DOUBTFUL_NAME.search(item.brand):
            reasons.append("name_marked_doubtful")
        if not values["variant.price"]:
            reasons.append("no_bangladeshi_price")
        report["category"] = str(entry.get("category", ""))
        report["description"] = str(entry.get("description", ""))
        prepared[item.variant_id] = (values, report, reasons)
    groups: dict[int, list[VariantInput]] = {}
    for item in items:
        if not prepared[item.variant_id][2]:
            groups.setdefault(item.product_id, []).append(item)
    handles: dict[int, str] = {}
    taken: set[str] = set()
    for item in items:
        if item.product_id not in handles:
            base = slug(compose_name(item.brand, item.name, "", with_size=False)) or "product"
            handle = base if base not in taken else f"{base}-{item.product_id}"
            handles[item.product_id] = handle
            taken.add(handle)
    options = {k: _options(g) for k, g in groups.items() if len(g) > 1}
    first_of = {k: g[0].variant_id for k, g in groups.items()}
    rows: list[BuiltRow] = []
    for item in items:
        values, report, reasons = prepared[item.variant_id]
        ready_group = groups.get(item.product_id, [])
        multi = len(ready_group) > 1 and not reasons
        canonical = dict(values)
        canonical["product.handle"] = handles[item.product_id]
        canonical["product.name"] = compose_name(
            item.brand, item.name, item.size, with_size=not multi
        )
        category = category_for(item.brand, item.name)
        category = report["category"] or policy.category_map.get(category, category)
        canonical["product.categories"] = category
        canonical["variant.sku"] = sku_for(item.variant_id, policy.sku_offset)
        canonical["product.seo_title"] = seo_title_for(canonical["product.name"])
        canonical["product.seo_description"] = seo_description_for(
            canonical["product.name"], category
        )
        canonical["product.description"] = description_for(
            canonical["product.name"],
            item.brand,
            category,
            item.size,
            [options[item.product_id][m.variant_id][1] for m in ready_group] if multi else None,
        )
        if report["description"]:
            canonical["product.description"] += "\n" + report["description"]
        if multi:
            name, value = options[item.product_id][item.variant_id]
            canonical["variant.option1_name"], canonical["variant.option1_value"] = name, value
            if first_of[item.product_id] != item.variant_id:
                canonical["product.images"] = ""
            else:
                merged: list[str] = []
                for member in ready_group:
                    merged += [
                        u
                        for u in prepared[member.variant_id][0]["product.images"].split(" | ")
                        if u
                    ]
                canonical["product.images"] = " | ".join(dict.fromkeys(merged))
                canonical["product.images"] = " | ".join(
                    canonical["product.images"].split(" | ")[:MAX_IMAGES]
                )
        row: dict[str, str] = {}
        reasons = list(reasons)
        for column in template.columns:
            spec: ColumnMapping | None = by_column.get(column.name)
            if spec is None:
                row[column.name] = ""
                continue
            value = spec.constant if spec.constant is not None else ""
            computed = spec.field == "row.operation"
            if spec.field is not None and not computed:
                value = canonical.get(spec.field, "")
            value = _transform(value, spec.transforms) or (spec.default or "")
            if (
                not value
                and spec.missing is MissingPolicy.BLOCK_ROW
                and spec.field
                and not computed
            ):
                reasons.append(f"missing:{column.name}")
            if not value and spec.missing is MissingPolicy.REVIEW and spec.field and not computed:
                report.setdefault("notes", []).append(f"review:{column.name}")
            row[column.name] = value
        _split_photo_files(row)
        ready = not reasons
        if report.get("hold"):
            # The written reason says why; "no price" beside it would only be noise.
            reasons = [r for r in reasons if r not in ("missing:price", "no_bangladeshi_price")]
        for column in template.columns:
            spec = by_column.get(column.name)
            if spec is not None and spec.field == "row.operation":
                row[column.name] = "create" if ready else "skip"
            elif column.name in ("name", "handle", "brand", "option1_value") and row[column.name]:
                row[column.name] = _guard(row[column.name])
        rows.append(
            BuiltRow(item.variant_id, item.product_id, row, ready, sorted(set(reasons)), report)
        )
    return rows


def check_rows(template: TemplateSpec, rows: list[BuiltRow]) -> list[str]:
    """Problems an importer would hit. Empty means the file is safe to import."""
    problems: list[str] = []
    handle_owner: dict[str, int] = {}
    option_seen: set[tuple[str, str]] = set()
    for built in rows:
        row, tag = built.values, f"variant {built.variant_id}"
        if list(row) != [c.name for c in template.columns]:
            problems.append(f"{tag}: columns differ from the template")
            continue
        if row.get("operation") != "create":
            continue
        for column in template.columns:
            value = row[column.name]
            if column.required and not value:
                problems.append(f"{tag}: required {column.name} is empty")
            if column.max_length and len(value) > column.max_length:
                problems.append(f"{tag}: {column.name} is longer than {column.max_length}")
        handle = row.get("handle", "")
        if not HANDLE_RE.match(handle):
            problems.append(f"{tag}: handle {handle!r} is not lowercase-with-hyphens")
        if handle_owner.setdefault(handle, built.product_id) != built.product_id:
            problems.append(f"{tag}: handle {handle!r} belongs to two products")
        for number in ("price", "cost_price", "sale_price"):
            if row.get(number) and not re.fullmatch(r"\d+(?:\.\d{2})?", row[number]):
                problems.append(f"{tag}: {number} {row[number]!r} is not a plain number")
        urls = [u for u in row.get("image_urls", "").split(" | ") if u]
        if len(urls) > MAX_IMAGES or any(not u.startswith("https://") for u in urls):
            problems.append(f"{tag}: image_urls must be at most 10 https links")
        key = (handle, row.get("option1_value", ""))
        if row.get("option1_name") and key in option_seen:
            problems.append(f"{tag}: option value repeats inside {handle}")
        option_seen.add(key)
    return problems


def write_csv(template: TemplateSpec, rows: list[BuiltRow], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_name(out.name + ".tmp")
    with temp.open(
        "w", encoding="utf-8-sig" if template.bom else template.encoding, newline=""
    ) as handle:
        writer = csv.writer(
            handle,
            delimiter=template.delimiter,
            quotechar=template.quotechar,
            lineterminator=template.newline,
            quoting=csv.QUOTE_ALL if template.quoting == "all" else csv.QUOTE_MINIMAL,
        )
        writer.writerow([c.name for c in template.columns])
        for built in rows:
            writer.writerow([built.values[c.name] for c in template.columns])
    os.replace(temp, out)


def write_held(template: TemplateSpec, rows: list[BuiltRow], out: Path) -> None:
    """The held rows with their code and why, for a person. Not an import file."""
    out.parent.mkdir(parents=True, exist_ok=True)
    columns = [c.name for c in template.columns]
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\r\n")
        writer.writerow(["x_code", "x_reasons", *columns])
        for built in rows:
            values = [built.values[c] for c in columns]
            writer.writerow([built.values.get("sku", ""), "; ".join(built.reasons), *values])


REPORT_COLUMNS = (
    "variant_id",
    "product_id",
    "operation",
    "reasons",
    "handle",
    "name",
    "price",
    "price_source",
    "price_kind",
    "photo_price_bdt",
    "photo_price_use",
    "cost_price",
    "web_prices_seen",
    "image_count",
    "image_page",
    "image_basis",
    "url_trust",
    "source_url",
    "notes",
    "original_paths",
)


def write_report(rows: list[BuiltRow], originals: dict[int, str], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_name(out.name + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REPORT_COLUMNS)
        writer.writeheader()
        for built in rows:
            report = built.report
            writer.writerow(
                {
                    "variant_id": built.variant_id,
                    "product_id": built.product_id,
                    "operation": built.values.get("operation", ""),
                    "reasons": "; ".join(built.reasons),
                    "handle": built.values.get("handle", ""),
                    "name": _guard(built.values.get("name", "")),
                    "price": built.values.get("price", ""),
                    "price_source": report["price_source"],
                    "price_kind": report["price_kind"],
                    "photo_price_bdt": report["photo_price_bdt"],
                    "photo_price_use": report["photo_price_use"],
                    "cost_price": built.values.get("cost_price", ""),
                    "web_prices_seen": json.dumps(report["web_prices_seen"]),
                    "image_count": report["image_count"],
                    "image_page": report["image_page"],
                    "image_basis": report["image_basis"],
                    "url_trust": report["url_trust"],
                    "source_url": report["source_url"],
                    "notes": "; ".join(report["notes"]),
                    "original_paths": originals.get(built.variant_id, ""),
                }
            )
    os.replace(temp, out)
