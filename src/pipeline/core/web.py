"""Fetching and independent verification of product detail URLs.

A URL supplied by a model is only a candidate. The pipeline fetches it itself and accepts it only
when the page is a product detail page whose *identity* (title, headings, structured data)
matches the stored variant. Text elsewhere on the page, such as a size selector or a related
products list, is never enough to accept a URL: it can only send the case to review.
"""

import hashlib
import html
import ipaddress
import json
import re
import socket
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pipeline.contracts.ports import Page

USER_AGENT = "product-intel/0.1 (product page verification)"
MAX_BYTES = 4 * 1024 * 1024
MAX_REDIRECTS = 5
STOPWORDS = {"the", "and", "for", "with", "plus", "new", "pcs", "pack", "of", "in", "by"}
SEARCH_PATHS = {"search", "category", "categories", "collections", "collection", "catalog", "tag"}
SEARCH_QUERY = {"q", "query", "s", "search", "keyword", "keywords", "k"}
UNIT_ALIASES = {
    "gram": "g", "grams": "g", "gm": "g", "gms": "g", "grm": "g",
    "millilitre": "ml", "milliliter": "ml", "mls": "ml",
    "litre": "l", "liter": "l", "ltr": "l",
    "pc": "pcs", "piece": "pcs", "pieces": "pcs",
}  # fmt: skip
SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l|pcs|oz)\b")


class FetchError(RuntimeError):
    pass


class FetchBlocked(FetchError):
    """The site refuses automated access. This is reported for review and never bypassed."""


def _public_host(host: str) -> bool:
    if host in ("localhost", ""):
        return False
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
    except OSError:
        return True
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_reserved or ip.is_link_local:
            return False
    return True


def _check_url(url: str, allow_private: bool) -> urllib.parse.SplitResult:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FetchError("not an absolute http(s) URL")
    if parts.username or parts.password:
        raise FetchError("URL must not contain credentials")
    if not allow_private and not _public_host(parts.hostname):
        raise FetchError("refusing to fetch a private or loopback address")
    return parts


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def __init__(self, allow_private: bool) -> None:
        self.allow_private = allow_private

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str):  # type: ignore[no-untyped-def]
        _check_url(newurl, self.allow_private)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class UrllibFetcher:
    """Polite fetcher: robots.txt, a minimum interval per host, bounded size and redirects."""

    def __init__(
        self,
        *,
        timeout: float = 20.0,
        min_interval: float = 2.0,
        allow_private: bool = False,
        respect_robots: bool = True,
    ) -> None:
        self.timeout = timeout
        self.min_interval = min_interval
        self.allow_private = allow_private
        self.respect_robots = respect_robots
        self._last: dict[str, float] = {}
        self._robots: dict[str, Callable[[str], bool]] = {}
        self._opener = urllib.request.build_opener(_SafeRedirect(allow_private))

    def _wait(self, host: str) -> None:
        wait = self._last.get(host, 0.0) + self.min_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.monotonic()

    def _allowed(self, parts: urllib.parse.SplitResult) -> bool:
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            self._wait(parts.netloc)
            self._robots[origin] = self._read_robots(origin)
        return self._robots[origin](parts.geturl())

    def _read_robots(self, origin: str) -> Callable[[str], bool]:
        """Rule for one site. Unreadable or erroring robots.txt means closed, not open."""
        request = urllib.request.Request(origin + "/robots.txt", headers={"User-Agent": USER_AGENT})
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                lines = response.read(512 * 1024).decode("utf-8", "replace").splitlines()
        except urllib.error.HTTPError as exc:
            allowed = 400 <= exc.code < 500  # 4xx: no restrictions published
            return lambda _url: allowed
        except (urllib.error.URLError, TimeoutError, OSError):
            return lambda _url: False
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(lines)
        return lambda url: parser.can_fetch(USER_AGENT, url)

    def fetch(self, url: str) -> Page:
        parts = _check_url(url, self.allow_private)
        if self.respect_robots and not self._allowed(parts):
            raise FetchBlocked("robots.txt does not allow automated access; not fetched")
        self._wait(parts.netloc)
        request = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                body = response.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise FetchError("page is larger than the 4 MiB limit")
                charset = response.headers.get_content_charset() or "utf-8"
                final, status = response.geturl(), int(response.status)
        except urllib.error.HTTPError as exc:
            return Page(url=url, final_url=exc.geturl(), status=int(exc.code), body="")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise FetchError(f"fetch failed: {exc}") from exc
        return Page(url=url, final_url=final, status=status, body=body.decode(charset, "replace"))


@dataclass
class UrlVerdict:
    status: str  # verified | rejected | review
    verdict: str
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", html.unescape(text)).casefold()
    return " ".join(re.sub(r"[^0-9a-zঀ-৿]+", " ", text).split())


def _brand_words(text: str) -> list[str]:
    """Accent- and apostrophe-insensitive words; a U+FFFD (a lost character) becomes a wildcard."""
    text = html.unescape(text).replace("\ufffd", "\x00")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    text = re.sub(r"['\u2019`]", "", text)
    return re.sub(r"[^0-9a-z\x00\u0980-\u09ff]+", " ", text).split()


# Words that describe a brand rather than name it: a shop may drop them.
BRAND_DESCRIPTORS = frozenset(
    "london paris professionnel professional laboratory laboratories hair care bio renew "
    "biorenew naturals natural collection beaute".split()
)


def brand_in(brand: str, words: set[str]) -> bool:
    """The brand's distinctive words all appear among `words`.

    Shops spell L'Oréal as "Loreal", write "Essence" for "Essences", and drop descriptors
    such as "London". A brand read from a photo can carry a lost character, or a
    bracketed alias ("XHC (Xpel Hair Care)"). The comparison ignores accents, apostrophes
    and a plural s, lets a lost character stand for one letter, skips descriptor words,
    and accepts the main name or the bracketed alias on its own.
    """
    seen = {w.removesuffix("s") for text in words for w in _brand_words(text)}

    def matches(text: str) -> bool:
        needed = [
            w
            for w in _brand_words(text)
            if len(w) >= 2 and w not in STOPWORDS and w not in BRAND_DESCRIPTORS
        ]
        if not needed:
            return False
        for word in needed:
            stem = word.removesuffix("s")
            pattern = re.compile("".join("." if c == "\x00" else re.escape(c) for c in stem))
            if not any(pattern.fullmatch(s) for s in seen):
                return False
        return True

    main = re.sub(r"\(.*?\)", " ", brand)
    aliases = re.findall(r"\((.*?)\)", brand)
    return matches(main) or any(matches(alias) for alias in aliases)


def tokens(text: str) -> set[str]:
    return {word for word in normalize(text).split() if len(word) >= 2 and word not in STOPWORDS}


def size_terms(size: str) -> set[tuple[str, str]]:
    """(number, unit) pairs such as ('200', 'ml'). '1 L' and '1000 ml' stay different on purpose."""
    words = [UNIT_ALIASES.get(w, w) for w in normalize(size).split()]
    text = " ".join(words)
    return {(n.rstrip("0").rstrip(".") if "." in n else n, u) for n, u in SIZE_RE.findall(text)}


def _tags(page: str, name: str) -> list[str]:
    return re.findall(rf"<{name}\b[^>]*>(.*?)</{name}>", page, re.IGNORECASE | re.DOTALL)


def _strip(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _meta(page: str, key: str) -> str:
    for tag in re.findall(r"<meta\b[^>]*>", page, re.IGNORECASE):
        if re.search(rf"""(?:property|name)\s*=\s*["']{re.escape(key)}["']""", tag, re.IGNORECASE):
            match = re.search(r"""content\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag, re.IGNORECASE)
            if match:
                return html.unescape(match.group(1) or match.group(2) or "")
    return ""


def _product_nodes(node: Any, found: list[dict[str, Any]]) -> None:
    if isinstance(node, list):
        for item in node:
            _product_nodes(item, found)
    elif isinstance(node, dict):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if any(str(k).lower() in ("product", "productgroup") for k in kinds):
            found.append(node)
        for value in node.values():
            if isinstance(value, list | dict):
                _product_nodes(value, found)


def structured_products(page: str) -> list[dict[str, str]]:
    """Name, brand, gtin, size and weight of every JSON-LD Product on the page."""
    nodes: list[dict[str, Any]] = []
    for block in re.findall(
        r"<script\b[^>]*ld\+json[^>]*>(.*?)</script>", page, re.IGNORECASE | re.DOTALL
    ):
        try:
            _product_nodes(json.loads(html.unescape(block).strip()), nodes)
        except ValueError:
            continue
    products: list[dict[str, str]] = []
    for node in nodes:
        brand = node.get("brand")
        weight = node.get("weight")
        products.append(
            {
                "name": str(node.get("name") or ""),
                "brand": str(brand.get("name") if isinstance(brand, dict) else brand or ""),
                "gtin": str(
                    next((node[k] for k in node if str(k).startswith("gtin") and node[k]), "")
                ),
                "size": str(node.get("size") or ""),
                "weight": (
                    f"{weight.get('value', '')} {weight.get('unitText', '')}"
                    if isinstance(weight, dict)
                    else str(weight or "")
                ),
            }
        )
    return products


def _search_or_category(url: str) -> str | None:
    parts = urllib.parse.urlsplit(url)
    path = [chunk for chunk in parts.path.lower().split("/") if chunk]
    if any(chunk in SEARCH_PATHS for chunk in path):
        return "URL path is a search, category or collection page"
    if SEARCH_QUERY & {key.lower() for key in urllib.parse.parse_qs(parts.query)}:
        return "URL query is a search page"
    if not path:
        return "URL points at the site root, not a product page"
    return None


def verify_page(
    *,
    url: str,
    page: Page,
    brand: str,
    name: str,
    variant: str = "",
    size: str = "",
    pack: str = "",
    shade: str = "",
    gtin: str | None = None,
) -> UrlVerdict:
    evidence: dict[str, Any] = {
        "requested_url": url,
        "final_url": page.final_url,
        "http_status": page.status,
        "checked_at": None,
    }
    if page.status == 404 or page.status == 410:
        return UrlVerdict("rejected", "not_found", f"page returned {page.status}", evidence)
    if page.status in (401, 403, 429):
        reason = f"site refused the fetch with HTTP {page.status}; not bypassed"
        return UrlVerdict("review", "blocked", reason, evidence)
    if page.status != 200:
        return UrlVerdict("rejected", "bad_status", f"unexpected HTTP {page.status}", evidence)
    bad_path = _search_or_category(page.final_url) or _search_or_category(url)
    if bad_path:
        return UrlVerdict("rejected", "search_or_category", bad_path, evidence)

    body = page.body
    products = structured_products(body)
    og_type = _meta(body, "og:type").casefold()
    if not products and og_type != "product":
        return UrlVerdict(
            "rejected",
            "not_product_detail",
            "page has no product detail marker (JSON-LD Product or og:type=product)",
            evidence,
        )
    title = _strip(next(iter(_tags(body, "title")), ""))
    headings = [_strip(h) for h in _tags(body, "h1")]
    identity_parts = [
        title,
        _meta(body, "og:title"),
        *headings,
        *(f"{p['name']} {p['brand']} {p['size']} {p['weight']}" for p in products),
    ]
    identity = " ".join(identity_parts)
    id_words = set(normalize(identity).split())
    body_words = set(
        normalize(_strip(re.sub(r"<(script|style).*?</\1>", " ", body, flags=re.I | re.S))).split()
    )
    evidence.update(
        title=title,
        product_marker="json-ld" if products else "og:type",
        body_sha256=hashlib.sha256(body.encode("utf-8", "replace")).hexdigest(),
        snippet=identity[:500],
        structured_products=products[:3],
    )

    def where(words: set[str]) -> str:
        """identity, body or none: where all of `words` appear."""
        if words <= id_words:
            return "identity"
        return "body" if words <= body_words else "none"

    if tokens(brand) and not brand_in(brand, set(identity.split())):
        return UrlVerdict("rejected", "wrong_brand", "brand is not in the page identity", evidence)
    name_words = tokens(name)
    if name_words:
        matched = name_words & id_words
        evidence["matched_name_tokens"] = sorted(matched)
        if len(matched) / len(name_words) < 0.6:
            return UrlVerdict("rejected", "wrong_product", "product name does not match", evidence)

    doubts: list[str] = []
    wanted_size = size_terms(size) if size else set()
    if wanted_size:
        shown = size_terms(identity.casefold())
        shown |= {s for p in products for s in size_terms(f"{p['size']} {p['weight']}")}
        evidence["identity_sizes"] = sorted(shown)
        # A label may print the same size in two units ("75 g (2.6 OZ)"); one shared measure
        # is enough, but a page that shows only different measures is wrong.
        if shown and not wanted_size & shown:
            return UrlVerdict("rejected", "wrong_size", f"page is for {sorted(shown)}", evidence)
        if not shown:
            in_body = bool(wanted_size & size_terms(" ".join(sorted(body_words))))
            if not in_body and not _size_in_text(wanted_size, _strip(body)):
                return UrlVerdict("rejected", "wrong_size", "size is not on the page", evidence)
            doubts.append("size appears only outside the page identity")
    for label, value in (("variant", variant), ("shade", shade), ("pack", pack)):
        words = tokens(value)
        if words:
            found = where(words)
            if found == "none":
                return UrlVerdict(
                    "rejected", f"wrong_{label}", f"{label} is not on the page", evidence
                )
            if found == "body":
                doubts.append(f"{label} appears only outside the page identity")
    if gtin:
        page_gtins = {p["gtin"] for p in products if p["gtin"]}
        if page_gtins and gtin not in page_gtins:
            return UrlVerdict("rejected", "wrong_gtin", "page lists a different GTIN", evidence)
        if not page_gtins and gtin not in re.sub(r"\D+", " ", body).split():
            doubts.append("GTIN is not on the page")
    if doubts:
        evidence["doubts"] = doubts
        return UrlVerdict("review", "ambiguous_variant", "; ".join(doubts), evidence)
    return UrlVerdict(
        "verified", "exact_match", "page identity matches brand, product and variant", evidence
    )


def _size_in_text(wanted: set[tuple[str, str]], text: str) -> bool:
    found = {(n, u) for n, u in SIZE_RE.findall(normalize(text))}
    return bool(wanted & found)
