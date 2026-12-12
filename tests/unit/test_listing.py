from pipeline.core.listing import category_for, description_for, seo_title_for, sku_for


def test_category_rules_and_generated_text_use_only_known_facts() -> None:
    assert category_for("Dove", "Beauty Bar Soap").endswith("Bath & Body > Soap")
    assert category_for("Sunsilk", "Stunning Black Shine Shampoo").endswith("Hair Care > Shampoo")
    assert category_for("Boots", "Baby Head to Toe Wash").endswith("Baby Care")
    assert category_for("Unknown", "Mystery thing") == "Beauty & Personal Care"
    text = description_for(
        "Dove Soap 100 g", "Dove", "Beauty & Personal Care > Bath & Body > Soap", "100 g"
    )
    assert text.splitlines() == ["Dove Soap 100 g.", "Brand: Dove", "Category: Soap", "Size: 100 g"]
    assert sku_for(7) == "PI-0007" and len(seo_title_for("x" * 300)) == 120
