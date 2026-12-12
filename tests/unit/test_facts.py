"""Page facts: structured data only, shop currency kept, watermark address cleaned."""

import base64
import json

from pipeline.core.facts import clean_image_url, extract_facts

LD = """<html><head><script type="application/ld+json">
{"@type":"Product","name":"Soap","image":["/a.jpg","https://x.test/b.png","data:image/gif;base64,AA"],
 "brand":{"@type":"Brand","name":"Dove"},"gtin13":"1234567890123",
 "offers":{"@type":"Offer","price":"1,250.50","priceCurrency":"bdt",
 "availability":"https://schema.org/InStock"}}</script></head></html>"""


def test_json_ld_price_currency_images_and_codes() -> None:
    facts = {(f.field, f.position): f.value for f in extract_facts(LD, "https://shop.test/p/1")}
    assert facts[("price", 0)] == "1250.50"
    assert facts[("currency", 0)] == "BDT"
    assert facts[("availability", 0)] == "InStock"
    assert facts[("image", 0)] == "https://shop.test/a.jpg"
    assert facts[("image", 1)] == "https://x.test/b.png"
    assert ("image", 2) not in facts  # data: links are not photos
    assert facts[("gtin", 0)] == "1234567890123"
    assert facts[("brand", 0)] == "Dove"


def test_meta_tags_fill_in_when_there_is_no_structured_offer() -> None:
    page = (
        '<meta property="product:price:amount" content="650"/>'
        '<meta property="product:price:currency" content="BDT"/>'
        '<meta property="og:image" content="https://cdn.test/i.webp"/>'
    )
    facts = {f.field: f.value for f in extract_facts(page, "https://shop.test/")}
    assert (facts["price"], facts["currency"], facts["image"]) == (
        "650",
        "BDT",
        "https://cdn.test/i.webp",
    )


def test_no_price_means_no_price_or_currency_fact() -> None:
    fields = {f.field for f in extract_facts("<html><title>x</title></html>", "https://a.test/")}
    assert not fields & {"price", "currency"}


def test_zero_or_text_prices_are_ignored() -> None:
    page = '<script type="application/ld+json">{"@type":"Product","offers":{"price":"0","priceCurrency":"BDT"}}</script>'
    assert not [f for f in extract_facts(page, "https://a.test/") if f.field == "price"]


def test_arogga_watermark_edit_is_removed_and_other_urls_are_untouched() -> None:
    edits = {
        "bucket": "b",
        "key": "k.webp",
        "edits": {"resize": {"width": 1000}, "overlayWith": {"key": "wm.png"}},
    }
    token = base64.b64encode(json.dumps(edits).encode()).decode()
    cleaned = clean_image_url(f"https://cdn2.arogga.com/{token}")
    payload = cleaned.rsplit("/", 1)[1]
    data = json.loads(base64.b64decode(payload + "=" * (-len(payload) % 4)))
    assert "overlayWith" not in data["edits"] and data["edits"]["resize"] == {"width": 1000}
    assert clean_image_url("https://other.test/a.jpg") == "https://other.test/a.jpg"
    assert clean_image_url("https://cdn2.arogga.com/not-base64-at-all!!") == (
        "https://cdn2.arogga.com/not-base64-at-all!!"
    )
