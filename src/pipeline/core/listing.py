"""Listing text built only from facts the pipeline already holds (brand, name, size, variant)."""

from __future__ import annotations

import re

HAIR_BRANDS = ("tresemme", "matrix", "professionnel", "lolane", "xhc", "xpel", "ogx", "vatika")

_RULES: tuple[tuple[str, str], ...] = (
    (r"perfume|eau de|toilette|cologne", "Fragrance"),
    (r"toothpaste|toothbrush|mouthwash|lozenge|spear ?mint|fresh breath", "Oral Care"),
    (r"razor|blades?\b|beard|shaving", "Shaving & Grooming"),
    (
        r"baby.*(wash|bath|oil|lotion|cream)|head.to.toe|little ones|gentle wash|bath bottles",
        "Baby Care",
    ),
    (r"hair (dye|colou?r)|colou?r hair|hair dye", "Hair Care > Hair Colour"),
    (
        r"hair (food|drink|treatment|mask)|moisturi[sz]ing mask|ultimate blends|smoothing mask",
        "Hair Care > Conditioner & Treatment",
    ),
    (
        r"scrub|exfoliant|cleansing oil|face wash|facial|cleanser|wipes|pads",
        "Skin Care > Face Cleanser",
    ),
    (
        r"deodorant|roll-?on|body spray|antiperspirant|anti-perspirant",
        "Bath & Body > Deodorant & Body Spray",
    ),
    (r"shower|body wash|bagnodoccia", "Bath & Body > Body Wash & Shower Gel"),
    (r"talc|powder", "Bath & Body > Talcum & Powder"),
    (r"\bsoap\b|\bbar\b", "Bath & Body > Soap"),
    (r"shampoo", "Hair Care > Shampoo"),
    (r"conditioner|hair mask|smoothing mask", "Hair Care > Conditioner & Treatment"),
    (r"hair tonic|hair oil|hair serum|hair treatment|hair cream", "Hair Care > Hair Oil & Serum"),
    (r"foam", "Skin Care > Face Cleanser"),
    (
        r"lotion|body cream|body milk|moisturi[sz]er|jelly|talcum|butter",
        "Skin Care > Body Lotion & Cream",
    ),
    (
        r"sunscreen|spf|serum|booster|essence|toner|gel|cream|creme|cr.me|balm|mask|ampoule|capsule|"
        r"sun\b|baume|hydra|hydratant|lait|essential oil|whitening|hand protector|skincare|"
        r"moisturizing product|brightening",
        "Skin Care > Face Care",
    ),
    (r"pantene|ogx|garnier|tresemm|oil replacement", "Hair Care"),
)
ROOT = "Beauty & Personal Care"


def category_for(brand: str, name: str) -> str:
    """A proposed category path. It is a suggestion: the store's own names are not known."""
    text = f"{brand} {name}".lower()
    if re.search(r"\bserum\b", text) and any(b in text for b in HAIR_BRANDS):
        return f"{ROOT} > Hair Care > Hair Oil & Serum"
    for pattern, path in _RULES:
        if re.search(pattern, text):
            return f"{ROOT} > {path}"
    return ROOT


def sku_for(variant_id: int, offset: int = 0) -> str:
    return f"PI-{variant_id + offset:04d}"


def description_for(
    name: str, brand: str, category: str, size: str, variants: list[str] | None = None
) -> str:
    lines = [name + "."]
    if brand:
        lines.append(f"Brand: {brand}")
    lines.append(f"Category: {category.split(' > ')[-1]}")
    if variants:
        lines.append("Available options: " + ", ".join(variants))
    elif size:
        lines.append(f"Size: {size}")
    return "\n".join(lines)[:20000]


def seo_title_for(name: str) -> str:
    return f"{name} | Buy online in Bangladesh"[:120]


def seo_description_for(name: str, category: str) -> str:
    leaf = category.split(" > ")[-1]
    return f"Buy {name} online in Bangladesh. Category: {leaf}. Price in BDT."[:320]
