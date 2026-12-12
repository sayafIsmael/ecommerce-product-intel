"""Read price, photos and codes from a product page. Pure: no network, no database.

Only structured data is read (JSON-LD Product, product meta tags). Page prose is not copied.
"""

import base64
import html
import json
import re
import urllib.parse
from dataclasses import dataclass
from typing import Any

from pipeline.core.web import _meta, _product_nodes

EXTRACTOR_VERSION = 2
MAX_IMAGES = 10
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")


@dataclass(frozen=True)
class Fact:
    field: str
    value: str
    source: str
    position: int = 0


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def clean_image_url(url: str) -> str:
    """Drop a shop's watermark overlay when the image address spells it out.

    Arogga serves images through a resizer whose address is base64 JSON with an `overlayWith`
    edit (its logo). Removing that one edit gives the plain product photo.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.netloc.endswith("cdn2.arogga.com") and len(parts.path) > 20:
        token = parts.path.lstrip("/")
        try:
            data = json.loads(base64.b64decode(token + "=" * (-len(token) % 4)))
            edits = data.get("edits")
            if isinstance(edits, dict) and "overlayWith" in edits:
                edits.pop("overlayWith")
                packed = base64.b64encode(json.dumps(data, separators=(",", ":")).encode())
                return urllib.parse.urlunsplit(
                    (parts.scheme, parts.netloc, "/" + packed.decode(), "", "")
                )
        except (ValueError, UnicodeDecodeError):
            return url
    return url


def _image_values(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, list):
        return [url for item in node for url in _image_values(item)]
    if isinstance(node, dict):
        return _image_values(node.get("url") or node.get("contentUrl"))
    return []


def _offers(node: Any) -> list[dict[str, Any]]:
    if isinstance(node, list):
        return [offer for item in node for offer in _offers(item)]
    if isinstance(node, dict):
        nested = node.get("offers")
        return [node, *_offers(nested)] if nested else [node]
    return []


def _price(text: str) -> str:
    cleaned = text.replace(",", "").strip()
    return cleaned if re.fullmatch(r"\d+(?:\.\d{1,2})?", cleaned) and float(cleaned) > 0 else ""


def extract_facts(page: str, base_url: str) -> list[Fact]:
    """Facts in a fixed order. The first JSON-LD Product with an offer wins; meta tags fill gaps."""
    facts: list[Fact] = []
    nodes: list[dict[str, Any]] = []
    for block in re.findall(
        r"<script\b[^>]*ld\+json[^>]*>(.*?)</script>", page, re.IGNORECASE | re.DOTALL
    ):
        try:
            _product_nodes(json.loads(html.unescape(block).strip()), nodes)
        except ValueError:
            continue
    node = nodes[0] if nodes else {}
    price = currency = availability = ""
    for offer in _offers(node.get("offers")):
        candidate = _price(_text(offer.get("price") or offer.get("lowPrice")))
        if candidate:
            price, currency = candidate, _text(offer.get("priceCurrency")).upper()
            availability = _text(offer.get("availability")).rsplit("/", 1)[-1]
            break
    source = "json-ld"
    if not price:
        price = _price(_meta(page, "product:price:amount") or _meta(page, "og:price:amount"))
        currency = (
            _meta(page, "product:price:currency") or _meta(page, "og:price:currency")
        ).upper()
        source = "meta"
    if price and currency:
        facts += [Fact("price", price, source), Fact("currency", currency, source)]
        if availability:
            facts.append(Fact("availability", availability, source))
    raw_images = _image_values(node.get("image")) if node else []
    image_source = "json-ld"
    if not raw_images:
        raw_images, image_source = [_meta(page, "og:image")], "meta"
    seen: list[str] = []
    for raw in raw_images:
        absolute = urllib.parse.urljoin(base_url, html.unescape(raw.strip()))
        scheme = urllib.parse.urlsplit(absolute).scheme
        path = urllib.parse.urlsplit(absolute).path.lower()
        if scheme not in ("http", "https") or path.endswith(".svg"):
            continue
        cleaned = urllib.parse.quote(clean_image_url(absolute), safe=":/?&=%+@,;~!$'()*#[]")
        if cleaned not in seen:
            seen.append(cleaned)
    facts += [Fact("image", url, image_source, i) for i, url in enumerate(seen[:MAX_IMAGES])]
    for key in ("gtin", "sku"):
        value = next(
            (_text(node[k]) for k in node if str(k).startswith(key) and _text(node[k])), ""
        )
        if value:
            facts.append(Fact(key, value, "json-ld"))
    brand = node.get("brand")
    name = _text(brand.get("name") if isinstance(brand, dict) else brand)
    if name:
        facts.append(Fact("brand", name, "json-ld"))
    return facts
