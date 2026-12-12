import json
import threading
import time
import urllib.error
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from pipeline.contracts.ports import Page
from pipeline.core.web import (
    FetchBlocked,
    FetchError,
    UrllibFetcher,
    _SafeRedirect,
    size_terms,
    verify_page,
)

URL = "https://shop.example/products/elvive-extraordinary-oil-400ml"
WANT = {"brand": "Elvive", "name": "Extraordinary Oil Shampoo", "size": "400ml"}


def html(
    title: str, *, ld: dict | None = None, og: str = "product", body: str = "", h1: str = ""
) -> str:
    ld_tag = f'<script type="application/ld+json">{json.dumps(ld)}</script>' if ld else ""
    og_tag = f'<meta property="og:type" content="{og}">' if og else ""
    return f"<html><head><title>{title}</title>{og_tag}{ld_tag}</head><body><h1>{h1}</h1>{body}</body></html>"


def check(body: str, *, status: int = 200, url: str = URL, **want: str) -> tuple[str, str]:
    page = Page(url=url, final_url=url, status=status, body=body)
    verdict = verify_page(url=url, page=page, **(WANT | want))
    return verdict.status, verdict.verdict


def test_exact_match_on_page_identity() -> None:
    assert check(html("Elvive Extraordinary Oil Shampoo 400ml")) == ("verified", "exact_match")


def test_structured_data_counts_as_identity() -> None:
    ld = {
        "@type": "Product",
        "name": "Extraordinary Oil Shampoo",
        "brand": {"name": "Elvive"},
        "size": "400 ml",
    }
    assert check(html("Buy now", ld=ld, og="")) == ("verified", "exact_match")


def test_a_different_size_in_the_title_is_rejected() -> None:
    assert check(html("Elvive Extraordinary Oil Shampoo 200ml")) == ("rejected", "wrong_size")


def test_size_only_in_a_selector_is_not_enough() -> None:
    body = "<select><option>200ml</option><option>400ml</option><option>700ml</option></select>"
    assert check(html("Elvive Extraordinary Oil Shampoo", body=body)) == (
        "review",
        "ambiguous_variant",
    )


def test_size_nowhere_on_the_page_is_rejected() -> None:
    assert check(html("Elvive Extraordinary Oil Shampoo", body="no sizes here")) == (
        "rejected",
        "wrong_size",
    )


def test_units_are_not_silently_converted() -> None:
    assert size_terms("1 L") != size_terms("1000ml")
    assert size_terms("200 ml") == size_terms("200ML") == size_terms("200 Millilitre")
    assert check(html("Elvive Extraordinary Oil Shampoo 1 L"), size="1000ml") == (
        "rejected",
        "wrong_size",
    )


def test_a_label_printing_two_units_matches_on_either() -> None:
    page = html("Elvive Extraordinary Oil Shampoo 400ml")
    assert check(page, size="400 ml (13.5 FL OZ)") == ("verified", "exact_match")
    assert check(page, size="200 ml (6.7 FL OZ)") == ("rejected", "wrong_size")


def test_brand_only_in_related_products_is_rejected() -> None:
    body = "<ul><li>Related: Elvive Extraordinary Oil Shampoo 400ml</li></ul>"
    assert check(html("Garnier Ultra Doux Shampoo 400ml", body=body)) == ("rejected", "wrong_brand")


def test_other_product_of_the_same_brand_is_rejected() -> None:
    assert check(html("Elvive Total Repair 5 Shampoo 400ml")) == ("rejected", "wrong_product")


@pytest.mark.parametrize(
    "url",
    [
        "https://shop.example/category/shampoo",
        "https://shop.example/collections/hair-care",
        "https://shop.example/search?q=elvive",
        "https://shop.example/s?k=elvive",
        "https://shop.example/",
    ],
)
def test_search_category_and_home_pages_are_rejected(url: str) -> None:
    body = html("Elvive Extraordinary Oil Shampoo 400ml")
    assert check(body, url=url) == ("rejected", "search_or_category")


def test_page_without_a_product_marker_is_rejected() -> None:
    assert check(html("Elvive Extraordinary Oil Shampoo 400ml review", og="article")) == (
        "rejected",
        "not_product_detail",
    )


def test_http_errors() -> None:
    assert check("", status=404) == ("rejected", "not_found")
    assert check("", status=403) == ("review", "blocked")
    assert check("", status=429) == ("review", "blocked")
    assert check("", status=500) == ("rejected", "bad_status")


def test_gtin() -> None:
    ld = {
        "@type": "Product",
        "name": "Extraordinary Oil Shampoo",
        "brand": "Elvive",
        "gtin13": "111",
    }
    assert check(html("Elvive Extraordinary Oil Shampoo 400ml", ld=ld), gtin="222") == (
        "rejected",
        "wrong_gtin",
    )
    assert check(html("Elvive Extraordinary Oil Shampoo 400ml", ld=ld), gtin="111") == (
        "verified",
        "exact_match",
    )


def test_shade_only_in_the_body_goes_to_review() -> None:
    page = html("Acme Lipstick 4g", body="shades: ruby rose")
    got = check(page, brand="Acme", name="Lipstick", size="4g", shade="ruby")
    assert got == ("review", "ambiguous_variant")
    assert check(
        html("Acme Lipstick 4g"), brand="Acme", name="Lipstick", size="4g", shade="ruby"
    ) == ("rejected", "wrong_shade")


class Site(BaseHTTPRequestHandler):
    routes: dict[str, tuple[int, str]] = {}

    def do_GET(self) -> None:
        status, body = self.routes.get(self.path, (404, ""))
        self.send_response(status)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args: object) -> None:
        return None


@pytest.fixture
def site() -> Iterator[tuple[str, dict[str, tuple[int, str]]]]:
    routes: dict[str, tuple[int, str]] = {}
    handler = type("H", (Site,), {"routes": routes})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", routes
    server.shutdown()


def test_robots_txt_is_respected_and_never_bypassed(site: tuple[str, dict]) -> None:
    base, routes = site
    routes["/robots.txt"] = (200, "User-agent: *\nDisallow: /private/\n")
    routes["/private/p"] = (200, "secret")
    routes["/open/p"] = (200, "hello")
    fetcher = UrllibFetcher(allow_private=True, min_interval=0)
    with pytest.raises(FetchBlocked):
        fetcher.fetch(f"{base}/private/p")
    assert fetcher.fetch(f"{base}/open/p").body == "hello"


def test_missing_robots_allows_but_a_server_error_closes_the_site(site: tuple[str, dict]) -> None:
    base, routes = site
    routes["/p"] = (200, "ok")
    assert UrllibFetcher(allow_private=True, min_interval=0).fetch(f"{base}/p").status == 200
    routes["/robots.txt"] = (503, "")
    with pytest.raises(FetchBlocked):
        UrllibFetcher(allow_private=True, min_interval=0).fetch(f"{base}/p")


def test_minimum_interval_between_requests_to_one_host(site: tuple[str, dict]) -> None:
    base, routes = site
    routes["/a"] = routes["/b"] = (200, "ok")
    fetcher = UrllibFetcher(allow_private=True, min_interval=0.3, respect_robots=False)
    fetcher.fetch(f"{base}/a")
    start = time.monotonic()
    fetcher.fetch(f"{base}/b")
    assert time.monotonic() - start >= 0.25


def test_private_and_unsafe_addresses_are_refused() -> None:
    fetcher = UrllibFetcher(min_interval=0)
    for url in (
        "http://127.0.0.1/x",
        "http://localhost/x",
        "file:///etc/passwd",
        "ftp://a.b/c",
        "https://user:pw@shop.example/x",
        "/relative",
    ):
        with pytest.raises(FetchError):
            fetcher.fetch(url)


def test_redirect_to_a_private_address_is_refused() -> None:
    handler = _SafeRedirect(allow_private=False)
    with pytest.raises(FetchError):
        handler.redirect_request(None, None, 302, "Found", {}, "http://127.0.0.1/admin")  # type: ignore[arg-type]


def test_http_errors_are_returned_as_pages(site: tuple[str, dict]) -> None:
    base, _ = site
    page = UrllibFetcher(allow_private=True, min_interval=0, respect_robots=False).fetch(
        f"{base}/missing"
    )
    assert page.status == 404
    assert urllib.error.HTTPError is not None


def test_brand_matches_across_accents_apostrophes_and_a_lost_character():
    from pipeline.core.web import brand_in

    page = {"Loreal", "Paris", "Elvive", "Tresemme", "Shampoo"}
    assert brand_in("L'Oréal Paris Elvive", page)
    assert brand_in("L'Or\ufffdal Paris", page)
    assert brand_in("TRESemm\ufffd", page)
    assert not brand_in("Garnier", page)


def test_brand_tolerates_plurals_descriptors_and_a_bracketed_alias():
    from pipeline.core.web import brand_in

    assert brand_in("Herbal Essences bio:renew", {"Herbal", "Essence", "Curl"})
    assert brand_in("Dunhill London", {"Dunhill", "Desire", "Blue"})
    assert brand_in("XHC (Xpel Hair Care)", {"XHC", "Ginger", "Shampoo"})
    assert not brand_in("Dunhill London", {"London", "Desire"})
    assert not brand_in("Garnier Paris", {"Paris", "Shampoo"})
