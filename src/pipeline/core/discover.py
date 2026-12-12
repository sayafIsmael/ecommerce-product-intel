"""Find candidate product pages on Bangladeshi shops from their published sitemaps.

The sitemap only suggests a page: every candidate still goes through `urls verify`, which
fetches it and accepts it only if brand, product, size and variant match the page itself.
"""

import re
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from pipeline.core.web import BRAND_DESCRIPTORS, brand_in, size_terms, tokens

PRODUCT_PATH = re.compile(r"^/(?:en/)?(?:product|personal-care/[a-z-]+)/(?:\d+/)?([^/]+)/?$")
LOC = re.compile(r"<loc>([^<]+)</loc>")


@dataclass(frozen=True)
class Entry:
    url: str
    text: str
    words: frozenset[str]
    sizes: frozenset[tuple[str, str]]


def read_sitemap(text: str) -> list[Entry]:
    """Product entries of one sitemap file (other pages are ignored)."""
    entries: list[Entry] = []
    for loc in LOC.findall(text):
        match = PRODUCT_PATH.match(urllib.parse.urlsplit(loc).path)
        if not match:
            continue
        slug = match.group(1).replace("-", " ")
        entries.append(Entry(loc, slug, frozenset(tokens(slug)), frozenset(size_terms(slug))))
    return entries


def load_folder(folder: Path) -> list[Entry]:
    entries: list[Entry] = []
    for path in sorted(folder.glob("*.xml")):
        entries += read_sitemap(path.read_text(encoding="utf-8", errors="replace"))
    return entries


def candidates(
    index: list[Entry],
    *,
    brand: str,
    name: str,
    size: str,
    limit: int = 3,
    minimum: float = 0.7,
    require_size: bool = True,
) -> list[str]:
    """Best pages whose slug carries the brand, most of the product name and the size."""
    wanted = tokens(name)
    wanted_sizes = size_terms(size)
    if not wanted:
        return []
    keys = [w for w in tokens(brand) if len(w) >= 3 and w not in BRAND_DESCRIPTORS]
    scored: list[tuple[float, int, str]] = []
    for entry in index:
        if keys and not any(k[:5] in entry.text for k in keys):
            continue  # cheap pre-filter before the exact brand test
        if brand and not brand_in(brand, set(entry.words)):
            continue
        if require_size and wanted_sizes and not wanted_sizes <= entry.sizes:
            continue
        coverage = len(wanted & entry.words) / len(wanted)
        if coverage >= minimum:
            scored.append((-coverage, len(entry.words - wanted), entry.url))
    return [url for _, _, url in sorted(scored)[:limit]]
