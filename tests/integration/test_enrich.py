"""Phase 02 flow on a synthetic dataset: fetch facts once, resume, export without inventing."""

from pathlib import Path

import yaml
from conftest import Dataset
from test_urls import GOOD, WRONG, Fetcher, seed

from pipeline.contracts.ports import Page
from pipeline.contracts.templates import MappingSpec, TemplateSpec
from pipeline.core.enrich import enrich_pending
from pipeline.core.images import check_images
from pipeline.core.rows import Policy, build_rows, check_rows, gather
from pipeline.core.urls import verify_pending
from pipeline.core.web import FetchBlocked

ROOT = Path(__file__).resolve().parents[2]
LD = (
    "<html><head><title>Elvive Extraordinary Oil Shampoo 400ml</title>"
    '<meta property="og:type" content="product"><script type="application/ld+json">'
    '{"@type":"Product","name":"Elvive Extraordinary Oil Shampoo 400ml",'
    '"image":"https://img.example/e.jpg","offers":{"price":"980","priceCurrency":"BDT"}}'
    "</script></head></html>"
)


class PriceFetcher(Fetcher):
    def __init__(self) -> None:
        super().__init__()
        self.pages = {**Fetcher.pages, GOOD: (200, LD)}

    def fetch(self, url: str) -> Page:
        if url.startswith("https://wall"):
            raise FetchBlocked("robots")
        return super().fetch(url)


def spec() -> tuple[TemplateSpec, MappingSpec]:
    load = lambda p: yaml.safe_load((ROOT / p).read_text("utf-8"))  # noqa: E731
    return (
        TemplateSpec.model_validate(load("config/templates/type1.template.yaml")),
        MappingSpec.model_validate(load("config/mappings/type1.mapping.yaml")),
    )


def test_facts_are_read_once_only_from_verified_pages_and_resume_skips_done(
    dataset: Dataset,
) -> None:
    seed(dataset, [GOOD, WRONG])
    verify_pending(dataset.conn, PriceFetcher(), dataset.dataset_id)
    fetcher = PriceFetcher()
    first = enrich_pending(dataset.conn, fetcher, dataset.dataset_id)
    assert first == {"done": 1, "blocked": 0, "failed": 0}
    assert fetcher.calls == [GOOD]  # the rejected page is never read
    again = PriceFetcher()
    assert enrich_pending(dataset.conn, again, dataset.dataset_id) == {
        "done": 0,
        "blocked": 0,
        "failed": 0,
    }
    assert again.calls == []
    facts = {
        (r["field"], r["value"])
        for r in dataset.conn.execute("SELECT field, value FROM page_facts")
    }
    assert {("price", "980"), ("currency", "BDT"), ("image", "https://img.example/e.jpg")} <= facts


def test_export_row_carries_page_price_images_and_no_invented_fields(dataset: Dataset) -> None:
    seed(dataset, [GOOD])
    verify_pending(dataset.conn, PriceFetcher(), dataset.dataset_id)
    enrich_pending(dataset.conn, PriceFetcher(), dataset.dataset_id)
    template, mapping = spec()
    check_images(dataset.conn, lambda url: (200, "image/jpeg", ""))
    policy = Policy(min_confidence=0.0)  # synthetic observations carry no confidence
    items = gather(dataset.conn, dataset.dataset_id, policy)
    (row,) = build_rows(items, template, mapping, policy)
    assert row.ready, row.reasons
    assert check_rows(template, [row]) == []
    values = row.values
    assert values["price"] == "980" and values["image_urls"] == "https://img.example/e.jpg"
    assert values["name"] == "Elvive Extraordinary Oil Shampoo 400ml"
    assert values["sku"].startswith("PI-") and values["categories"].endswith("Shampoo")
    assert values["description"].startswith("Elvive Extraordinary Oil Shampoo 400ml.")
    for blank in ("stock_quantity", "country_of_origin", "collections", "vendor"):
        assert values[blank] == ""


def test_blocked_page_is_recorded_and_the_variant_stays_held_back(dataset: Dataset) -> None:
    seed(dataset, [GOOD])
    verify_pending(dataset.conn, PriceFetcher(), dataset.dataset_id)

    class Closed(PriceFetcher):
        def fetch(self, url: str) -> Page:
            raise FetchBlocked("robots")

    counts = enrich_pending(dataset.conn, Closed(), dataset.dataset_id)
    assert counts["blocked"] == 1
    template, mapping = spec()
    policy = Policy(statuses=("verified", "review"))
    (row,) = build_rows(gather(dataset.conn, dataset.dataset_id, policy), template, mapping, policy)
    assert not row.ready and "no_bangladeshi_price" in row.reasons


def test_a_photo_link_that_does_not_answer_as_an_image_is_left_out(dataset: Dataset) -> None:
    seed(dataset, [GOOD])
    verify_pending(dataset.conn, PriceFetcher(), dataset.dataset_id)
    enrich_pending(dataset.conn, PriceFetcher(), dataset.dataset_id)
    assert check_images(dataset.conn, lambda url: (403, "", "")) == {"ok": 0, "bad": 1}
    assert check_images(dataset.conn, lambda url: (403, "", "")) == {"ok": 0, "bad": 0}  # cached
    template, mapping = spec()
    policy = Policy(min_confidence=0.0)
    (row,) = build_rows(gather(dataset.conn, dataset.dataset_id, policy), template, mapping, policy)
    assert row.ready and row.values["image_urls"] == ""  # still importable, without that photo
    assert "review:image_urls" in row.report["notes"]
