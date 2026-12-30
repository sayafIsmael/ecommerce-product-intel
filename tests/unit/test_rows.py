"""Row building: sourced values only, Bangladeshi price rules, grouping, held-back rows."""

from decimal import Decimal
from pathlib import Path

import yaml

from pipeline.contracts.templates import MappingSpec, TemplateSpec, check_mapping
from pipeline.core.rows import (
    FIELDS,
    PageData,
    Policy,
    VariantInput,
    _correction,
    build_rows,
    check_rows,
    compose_name,
    write_csv,
)

ROOT = Path(__file__).resolve().parents[2]


def load() -> tuple[TemplateSpec, MappingSpec]:
    template = TemplateSpec.model_validate(
        yaml.safe_load((ROOT / "config/templates/type1.template.yaml").read_text("utf-8"))
    )
    mapping = MappingSpec.model_validate(
        yaml.safe_load((ROOT / "config/mappings/type1.mapping.yaml").read_text("utf-8"))
    )
    return template, mapping


def page(price: str, currency: str, status: str = "verified", images: int = 1) -> PageData:
    facts = {"price": [price], "currency": [currency]}
    if images:
        facts["image"] = [f"https://img.test/{i}.jpg" for i in range(images)]
    return PageData(1, f"https://shop.test/{price}{currency}", status, facts)


def item(vid: int, pid: int = 1, **kw: object) -> VariantInput:
    base: dict[str, object] = {
        "variant_id": vid,
        "product_id": pid,
        "brand": "Dove",
        "name": "Soap",
        "label": "",
        "size": "100 g",
        "pack": "",
        "shade": "",
        "gtin": "",
        "confidence": 0.9,
        "photo_prices": [],
        "pages": [],
        "original_paths": "",
    }
    base.update(kw)
    return VariantInput(**base)  # type: ignore[arg-type]


def test_registered_mapping_is_complete_and_uses_known_fields() -> None:
    template, mapping = load()
    assert check_mapping(template, mapping) == []
    assert {c.field for c in mapping.columns if c.field} <= FIELDS


def test_price_is_the_bangladeshi_page_price_and_photo_price_becomes_cost() -> None:
    template, mapping = load()
    (row,) = build_rows(
        [item(1, pages=[page("650", "BDT")], photo_prices=[Decimal("500")])],
        template,
        mapping,
        Policy(),
    )
    assert row.ready and row.values["price"] == "650" and row.values["cost_price"] == "500"
    assert row.values["operation"] == "create" and row.values["status"] == "draft"
    assert row.values["name"] == "Dove Soap 100 g"
    assert row.values["image_urls"] == "https://img.test/0.jpg"


def test_foreign_currency_is_never_used_as_price_and_row_is_held_back() -> None:
    template, mapping = load()
    (row,) = build_rows([item(1, pages=[page("12.99", "GBP")])], template, mapping, Policy())
    assert not row.ready and row.values["price"] == "" and row.values["operation"] == "skip"
    assert "no_bangladeshi_price" in row.reasons
    assert row.report["web_prices_seen"][0]["currency"] == "GBP"


def test_photo_price_as_retail_is_opt_in() -> None:
    template, mapping = load()
    data = [item(1, photo_prices=[Decimal("2430")])]
    (held,) = build_rows(data, template, mapping, Policy(photo_fallback=False))
    (sold,) = build_rows(data, template, mapping, Policy(photo_price_as="retail"))
    assert not held.ready and held.values["cost_price"] == "2430"
    assert sold.ready and sold.values["price"] == "2430" and sold.values["cost_price"] == ""


def test_suggested_pages_are_used_only_on_request_and_are_marked() -> None:
    template, mapping = load()
    data = [item(1, pages=[page("700", "BDT", status="review")])]
    (row,) = build_rows(data, template, mapping, Policy(statuses=("verified", "review")))
    assert row.ready and row.report["url_trust"] == "review"


def test_differing_verified_prices_pick_the_lowest_and_are_flagged() -> None:
    template, mapping = load()
    pages = [page("900", "BDT"), page("800", "BDT")]
    (row,) = build_rows([item(1, pages=pages)], template, mapping, Policy())
    assert row.values["price"] == "800" and "price_sources_differ" in row.report["notes"]


def test_low_confidence_and_doubtful_names_are_held_back_even_with_a_price() -> None:
    template, mapping = load()
    pages = [page("650", "BDT", status="review")]
    rows = build_rows(
        [
            item(1, pid=1, confidence=0.4, pages=pages),
            item(2, pid=2, name="Serum (name partly hidden by sticker)", pages=pages),
        ],
        template,
        mapping,
        Policy(statuses=("verified", "review")),
    )
    assert [r.ready for r in rows] == [False, False]
    assert "low_confidence_identity" in rows[0].reasons
    assert "name_marked_doubtful" in rows[1].reasons


def test_variants_of_one_product_share_a_handle_and_get_unique_options() -> None:
    template, mapping = load()
    pages = [page("650", "BDT", images=2)]
    rows = build_rows(
        [
            item(1, size="200 ml", pages=pages),
            item(2, size="400 ml", pages=pages),
            item(3, pid=2, name="Other", pages=pages),
        ],
        template,
        mapping,
        Policy(),
    )
    first, second, other = (r.values for r in rows)
    assert first["handle"] == second["handle"] != other["handle"]
    assert (first["option1_name"], first["option1_value"]) == ("Size", "200 ml")
    assert second["option1_value"] == "400 ml"
    assert first["name"] == "Dove Soap" and other["option1_name"] == ""
    assert first["image_urls"] and second["image_urls"] == ""  # photos once per product
    assert check_rows(template, rows) == []


def test_ambiguous_option_values_are_made_unique() -> None:
    template, mapping = load()
    pages = [page("650", "BDT")]
    rows = build_rows(
        [item(1, size="", pages=pages), item(2, size="", pages=pages)], template, mapping, Policy()
    )
    values = {r.values["option1_value"] for r in rows}
    assert len(values) == 2 and check_rows(template, rows) == []


def test_name_does_not_repeat_brand_or_size() -> None:
    assert compose_name(
        "L'Oréal Paris Elvive", "Elvive Hyaluron Shampoo", "400 ml", with_size=True
    ) == ("L'Oréal Paris Elvive Hyaluron Shampoo 400 ml")
    assert compose_name("Dove", "Dove Soap 100g", "100 g", with_size=True) == "Dove Soap 100g"
    assert len(compose_name("A", "x" * 500, "", with_size=False)) == 200


def test_check_rows_catches_import_breaking_values_and_csv_matches_template(tmp_path: Path) -> None:
    template, mapping = load()
    (row,) = build_rows([item(1, pages=[page("650", "BDT")])], template, mapping, Policy())
    row.values["price"] = "1,200"
    row.values["handle"] = "Bad Handle"
    problems = check_rows(template, [row])
    assert any("price" in p for p in problems) and any("handle" in p for p in problems)
    row.values["price"], row.values["handle"] = "650", "dove-soap"
    out = tmp_path / "x.csv"
    write_csv(template, [row], out)
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf" + b'"schema_version","operation"')
    assert b"\r\n" in raw


def test_a_verified_page_confirms_a_low_confidence_photo_reading() -> None:
    template, mapping = load()
    (row,) = build_rows(
        [item(1, confidence=0.4, pages=[page("650", "BDT")])], template, mapping, Policy()
    )
    assert row.ready


FX = {"AED": Decimal("33.97"), "GBP": Decimal("162.85")}


def test_foreign_price_becomes_a_flagged_estimate_only_when_no_bdt_price_exists() -> None:
    template, mapping = load()
    policy = Policy(fx=FX, uplift=Decimal("1.15"))
    (est,) = build_rows([item(1, pages=[page("30", "AED")])], template, mapping, policy)
    assert est.ready and est.values["price"] == "1170"  # 30 x 33.97 x 1.15 = 1171.9 -> 1170
    assert est.report["price_kind"] == "estimated_from_foreign_price"
    assert "price_is_an_estimate" in est.report["notes"]
    (real,) = build_rows(
        [item(1, pages=[page("30", "AED"), page("999", "BDT")])], template, mapping, policy
    )
    assert real.values["price"] == "999" and real.report["price_kind"] == "page_bdt"


def test_closest_listing_estimate_is_flagged_and_loses_to_a_real_price() -> None:
    template, mapping = load()
    policy = Policy()
    est_page = page("500", "BDT", status="search_estimate", images=0)
    (est,) = build_rows([item(1, pages=[est_page])], template, mapping, policy)
    assert est.ready and est.values["price"] == "500"
    assert est.report["price_kind"] == "estimated_from_similar_listing"
    assert "price_is_an_estimate" in est.report["notes"]
    (real,) = build_rows([item(1, pages=[est_page, page("450", "BDT")])], template, mapping, policy)
    assert real.values["price"] == "450" and real.report["price_kind"] == "page_bdt"


def test_release_doubtful_keeps_low_confidence_rows_flagged_and_cleans_the_name() -> None:
    template, mapping = load()
    shaky = item(
        1,
        name="Protex Soap (variant not legible)",
        confidence=0.2,
        pages=[
            PageData(
                0,
                "estimate:comparable-products",
                "search_estimate",
                {"price": ["80"], "currency": ["BDT"]},
            )
        ],
    )
    (held,) = build_rows([shaky], template, mapping, Policy())
    assert not held.ready
    (kept,) = build_rows([shaky], template, mapping, Policy(release_doubtful=True))
    assert kept.ready and "legible" not in kept.values["name"]
    assert kept.report["price_kind"] == "estimated_from_comparable_products"
    assert "released_low_confidence_reading" in kept.report["notes"]


def test_unknown_currency_is_never_guessed() -> None:
    template, mapping = load()
    policy = Policy(fx=FX)
    (row,) = build_rows([item(1, pages=[page("30", "XYZ")])], template, mapping, policy)
    assert not row.ready and row.values["price"] == ""


def test_photo_price_is_the_last_resort_and_flagged() -> None:
    template, mapping = load()
    (row,) = build_rows([item(1, photo_prices=[Decimal("2430")])], template, mapping, Policy(fx=FX))
    assert row.ready and row.values["price"] == "2430" and row.values["cost_price"] == ""
    assert row.report["price_kind"] == "supplier_photo"
    assert "price_is_the_photo_price" in row.report["notes"]
    (off,) = build_rows(
        [item(1, photo_prices=[Decimal("2430")])], template, mapping, Policy(photo_fallback=False)
    )
    assert not off.ready


def test_two_pages_quoting_the_same_price_do_not_break_the_export() -> None:
    template, mapping = load()
    pages = [
        page("650", "BDT"),
        PageData(2, "https://other.test/p", "verified", {"price": ["650"], "currency": ["BDT"]}),
    ]
    (row,) = build_rows([item(1, pages=pages)], template, mapping, Policy())
    assert (
        row.ready
        and row.values["price"] == "650"
        and "price_sources_differ" not in row.report["notes"]
    )


def test_other_pack_page_supplies_photos_only_never_a_price() -> None:
    template, mapping = load()
    other = PageData(
        7, "https://shop.test/other-pack", "similar_image", {"image": ["https://img.test/o.jpg"]}
    )
    built = build_rows(
        [item(1, photo_prices=[Decimal("120")], pages=[other])], template, mapping, Policy()
    )[0]
    assert built.values["image_urls"] == "https://img.test/o.jpg"
    assert built.report["image_basis"] == "other_pack_same_product"
    assert built.report["price_kind"] == "supplier_photo"
    assert built.values["price"] == "120"


def test_exact_page_photos_win_over_other_pack_photos() -> None:
    template, mapping = load()
    exact = page("150", "BDT")
    other = PageData(
        7, "https://shop.test/o", "similar_image", {"image": ["https://img.test/o.jpg"]}
    )
    built = build_rows([item(1, pages=[exact, other])], template, mapping, Policy())[0]
    assert built.values["image_urls"].startswith("https://img.test/0.jpg")
    assert built.report["image_basis"] == "exact_product_page"


def test_a_photo_review_correction_is_noted_in_the_report() -> None:
    template, mapping = load()
    built = build_rows(
        [item(1, brand="Vatiny", corrected=True, pages=[page("150", "BDT")])],
        template,
        mapping,
        Policy(),
    )[0]
    assert "name_corrected_after_photo_review" in built.report["notes"]
    assert built.values["name"].startswith("Vatiny")


def test_store_category_paths_replace_the_proposed_ones() -> None:
    template, mapping = load()
    data = yaml.safe_load((ROOT / "config/store_categories.yaml").read_text("utf-8"))
    policy = Policy(category_map=data["categories"])
    (row,) = build_rows([item(1, pages=[page("650", "BDT")])], template, mapping, policy)
    assert row.values["categories"] == "Beauty & Personal Care > Body Care > Soap"
    assert "Category: Soap" in row.values["description"]


def test_a_correction_needs_the_original_text_not_only_the_id() -> None:
    fix = {7: {"only_if": "ultra white", "brand": "Fiorae"}}
    policy = Policy(corrections=fix)
    mine = {"product_id": 7, "brand": "", "name": "Ultra White Soap"}
    other = {"product_id": 7, "brand": "Dove", "name": "Soap"}
    assert _correction(policy, mine) == fix[7]  # type: ignore[arg-type]
    assert _correction(policy, other) == {}  # type: ignore[arg-type]


def reviewed_policy(**entry: object) -> Policy:
    base: dict[str, object] = {
        "price": "700",
        "price_url": "https://shop.test/p",
        "images": ["https://img.test/a.jpg"],
        "confidence": 95,
    }
    base.update(entry)
    return Policy(reviewed={1: base}, fx={"GBP": Decimal("150")})


def test_strict_mode_uses_only_the_reviewed_price_and_photo() -> None:
    template, mapping = load()
    (row,) = build_rows(
        [item(1, pages=[page("650", "BDT")], photo_prices=[Decimal("500")])],
        template,
        mapping,
        reviewed_policy(),
    )
    assert row.ready and row.values["price"] == "700" and row.values["cost_price"] == "500"
    assert row.values["image_urls"] == "https://img.test/a.jpg"


def test_strict_mode_never_falls_back_to_a_photo_foreign_or_page_price() -> None:
    template, mapping = load()
    items = [item(1, pages=[page("9", "GBP")], photo_prices=[Decimal("500")])]
    (row,) = build_rows(items, template, mapping, reviewed_policy(price=""))
    assert not row.ready and row.values["price"] == "" and row.values["cost_price"] == "500"


def test_strict_mode_accepts_a_price_the_owner_gave() -> None:
    template, mapping = load()
    (row,) = build_rows([item(1)], template, mapping, reviewed_policy(price_url="owner"))
    assert row.ready and row.values["price"] == "700"
    assert row.report["price_kind"] == "owner" and row.report["source_url"] == ""


def test_strict_mode_labels_a_reviewed_estimate() -> None:
    template, mapping = load()
    (near,) = build_rows([item(1)], template, mapping, reviewed_policy(basis="closest"))
    assert near.ready and near.report["price_kind"] == "estimated_from_similar_listing"
    (rough,) = build_rows([item(1)], template, mapping, reviewed_policy(price_url="estimate"))
    assert rough.ready and rough.report["price_kind"] == "estimated_from_comparable_products"
    assert rough.report["source_url"] == ""


def test_strict_mode_holds_unlisted_mismatched_and_held_variants() -> None:
    template, mapping = load()
    (unlisted,) = build_rows([item(2)], template, mapping, reviewed_policy())
    assert unlisted.reasons[0] in ("missing:price", "not_reviewed") and not unlisted.ready
    (wrong,) = build_rows([item(1)], template, mapping, reviewed_policy(only_if="shampoo"))
    assert "not_reviewed" in wrong.reasons and wrong.values["price"] == ""
    (held,) = build_rows([item(1)], template, mapping, reviewed_policy(hold="sample tube"))
    assert "sample tube" in held.reasons and not held.ready


def test_strict_mode_can_list_a_pack_as_single_units() -> None:
    template, mapping = load()
    single = reviewed_policy(name="Single Wash", size="88ml")
    (row,) = build_rows([item(1)], template, mapping, single)
    assert "Single Wash" in row.values["name"] and "88ml" in row.values["name"]


def test_strict_mode_accepts_an_uploaded_photo_file_but_no_path() -> None:
    template, mapping = load()
    policy = reviewed_policy(images=["PI-1001.jpg", "/etc/a.jpg", "http://x/a.jpg"])
    (row,) = build_rows([item(1)], template, mapping, policy)
    assert row.values["image_files"] == "PI-1001.jpg" and row.values["image_urls"] == ""
    assert row.report["image_basis"] == "own_photo_file"
