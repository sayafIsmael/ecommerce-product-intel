# mypy: ignore-errors
"""Re-map every enriched product to the final SaraMart category tree (read-only on source CSV).

Writes workspace/exports/category_images/category_mapping.csv (one row per product handle).
"""

import csv
import re
import sys

SRC = "workspace/exports/enriched_products.csv"
OUT = "workspace/exports/category_images/category_mapping.csv"
ROOT = "Beauty & Personal Care"
P = {
    "baby": f"{ROOT} > Baby Care",
    "oral": f"{ROOT} > Oral Care",
    "shave": f"{ROOT} > Shaving & Grooming",
    "colour": f"{ROOT} > Hair Care > Hair Colour",
    "shampoo": f"{ROOT} > Hair Care > Shampoo",
    "cond": f"{ROOT} > Hair Care > Conditioner & Treatment",
    "hairoil": f"{ROOT} > Hair Care > Hair Oil & Serum",
    "soap": f"{ROOT} > Bath & Body > Soap",
    "talc": f"{ROOT} > Bath & Body > Talcum & Powder",
    "wash": f"{ROOT} > Bath & Body > Body Wash & Shower Gel",
    "deo": f"{ROOT} > Bath & Body > Deodorant & Body Spray",
    "lotion": f"{ROOT} > Skin Care > Body Lotion & Cream",
    "frag": f"{ROOT} > Fragrance",
}


def decide(name: str, cur: str) -> str:
    n = name.lower().replace("bath & body works", "bbw")
    if re.search(r"body wash|(body|ogx).*scrub", n) and "baby" not in n:
        return P["wash"] if "lotion" not in n else P["lotion"]
    face = "Face" in cur
    if re.search(r"\bbaby\b|little ones|little angels|sebamed baby", n):
        return P["baby"]
    if re.search(r"toothpaste|mouthwash|toothbrush|lozenge|spear ?mint|listerine", n):
        return P["oral"]
    if re.search(r"razor|shav|beard", n):
        return P["shave"]
    if re.search(r"hair (dye|colou?r)|colou?r ?silk|colou?r hair|\bdye\b", n):
        return P["colour"]
    if "shampoo" in n:
        return P["shampoo"]
    if re.search(r"conditioner|hair (mask|treatment)", n):
        return P["cond"]
    if re.search(r"hair (oil|serum)|\bogx\b|oil replacement", n) or (
        "Hair" in cur and re.search(r"\b(oil|serum)\b", n)
    ):
        return P["hairoil"]
    if re.search(r"soap|\bbar\b", n) and not face:
        return P["soap"]
    if re.search(r"talc|powder", n):
        return P["talc"]
    if re.search(r"body wash|shower|bath|hand ?wash", n) and not face:
        return P["wash"]
    if re.search(r"deodorant|roll.?on|body spray|antiperspirant", n):
        return P["deo"]
    if re.search(r"eau de|perfume\b|cologne|body mist|\bedt\b|\bedp\b", n) and "lotion" not in n:
        return P["frag"]
    if re.search(r"lotion|body cream|body butter|jelly|moisturi[sz]ing cream", n) and (
        not face or "body" in n
    ):
        return P["lotion"]
    return cur


def main() -> int:
    rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    seen, out = set(), []
    for r in rows:
        if r["handle"] in seen:
            continue
        seen.add(r["handle"])
        new = decide(r["name"], r["categories"])
        out.append(
            {
                "handle": r["handle"],
                "name": r["name"],
                "brand": r["brand"],
                "old_category": r["categories"],
                "new_category": new,
                "also_in": P["frag"]
                if re.search(r"perfumed|eau de|perfume\b|cologne|body mist", r["name"].lower())
                and new != P["frag"]
                else "",
                "changed": "yes" if new != r["categories"] else "",
                "image_url": r["image_urls"].split("|")[0].split(",")[0].strip(),
            }
        )
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, list(out[0]))
        w.writeheader()
        w.writerows(out)
    ch = [o for o in out if o["changed"]]
    print(len(out), "products,", len(ch), "recategorised")
    for o in ch:
        old = o["old_category"].split(" > ", 1)[-1]
        new = o["new_category"].split(" > ", 1)[-1]
        print(f"{o['name'][:55]:55} {old[:28]:28} -> {new}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
