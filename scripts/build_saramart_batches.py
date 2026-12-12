# mypy: ignore-errors
"""Build the Sara Mart import batches (read-only on inputs, writes workspace/prod).

Steps: drop products the store already has, merge our own near-duplicates, map
categories onto the store's existing tree, split into batches.
"""

import csv
import difflib
import re
from collections import defaultdict

P = "workspace/prod/"
EXTRA_DUP = {
    "garnier-ultra-doux-ultra-nourishing-shampoo-avocado-oil-shea-butter"
}  # same product as PI-0018
RELEASE = {  # held rows that are judged different from the live product
    "a-bonne-miracle-white-c-body-lotion",
    "sunsilk-strength-shine-shampoo",
    "dove-5-oils-nourishing-care-damage-expert-shampoo",
    "pantene-pro-v-daily-care-2-in-1-shampoo",
}
BB = "Beauty & Personal Care"
CATMAP = {
    f"{BB} > Hair Care > Hair Oil & Serum": f"{BB} > Hair Care > Hair Serum",
    f"{BB} > Skin Care > Body Lotion & Cream": f"{BB} > Body Care > Body Lotion",
    f"{BB} > Oral Care": "Personal Care > Oral Care",
    f"{BB} > Shaving & Grooming": "Personal Care > Shaving",
    f"{BB} > Baby Care": "Baby Care",
    f"{BB} > Bath & Body > Soap": f"{BB} > Body Care > Soap",
    f"{BB} > Bath & Body > Body Wash & Shower Gel": f"{BB} > Body Care > Body Wash & Shower Gel",
    f"{BB} > Bath & Body > Deodorant & Body Spray": f"{BB} > Body Care > Deodorant & Body Spray",
    f"{BB} > Bath & Body > Talcum & Powder": f"{BB} > Body Care > Talcum & Powder",
}


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def norm(r):
    s = (r["brand"] + " " + r["name"]).lower().replace("é", "e")
    return " ".join(sorted(set(re.sub(r"[^a-z0-9 ]", " ", s).split())))


def price(g):
    return float(g[0]["price"] or 0)


JUNK = re.compile(r"legible|hidden|cut off|same product|unknown|partly visible|second bottle")


def _tok(v):
    return set(re.sub(r"[^a-z0-9#]+", " ", v.lower()).split())


def _clean(v):
    """Drop the photo-label codes (#148) the pipeline appended to values."""
    return re.sub(r"\s*#\d+", "", v).strip(" ,;")


def _same(a, b, equal_price):
    ta, tb = _tok(_clean(a)), _tok(_clean(b))
    if not ta or not tb:
        return False
    nums_a = {t for t in ta if t.isdigit()}
    nums_b = {t for t in tb if t.isdigit()}
    if nums_a != nums_b and not (nums_a <= nums_b or nums_b <= nums_a):
        return False  # different shade number or pack size
    if equal_price:
        return True
    return ta <= tb or tb <= ta or len(ta & tb) / len(ta | tb) >= 0.6


def collapse_variants(g):
    """One photo seen twice is not two variants: merge them, keep real ones."""
    if len(g) < 2:
        return g
    kept = []
    for r in sorted(
        g,
        key=lambda r: (
            bool(JUNK.search(r["option1_value"].lower())),
            -bool(r["image_urls"]),
            len(r["option1_value"]),
        ),
    ):
        v = r["option1_value"]
        twin = next(
            (k for k in kept if _same(v, k["option1_value"], r["price"] == k["price"])), None
        )
        if JUNK.search(v.lower()) and kept:
            twin = twin or kept[0]
        if twin is None:
            kept.append(dict(r))
        elif not twin["image_urls"] and r["image_urls"]:
            twin["image_urls"] = r["image_urls"]
    if len(kept) == 1:
        for c in ("option1_name", "option1_value", "variant_image"):
            kept[0][c] = ""
    else:
        for k in kept:
            k["option1_value"] = _clean(k["option1_value"])
    return kept


def main():
    ours = read("workspace/exports/enriched_products.csv")
    cols = list(ours[0])
    cls = {r["our_handle"]: r["class"] for r in read(P + "dedupe_report.csv")}
    groups = defaultdict(list)
    for r in ours:
        h = r["handle"]
        if h in EXTRA_DUP:
            continue
        if cls.get(h, "new") == "new" or h in RELEASE:
            groups[h].append(r)
    keep = {}
    dropped = []
    for h, g in groups.items():
        dup = next(
            (
                k
                for k in keep
                if difflib.SequenceMatcher(None, norm(g[0]), norm(keep[k][0])).ratio() > 0.93
                and abs(price(g) - price(keep[k])) <= 0.08 * max(price(g), price(keep[k]), 1)
            ),
            None,
        )
        if dup is None:
            keep[h] = g
            continue
        has = lambda x: any(r["image_urls"] for r in x)  # noqa: E731
        if has(g) and not has(keep[dup]):
            dropped.append((dup, h))
            del keep[dup]
            keep[h] = g
        else:
            dropped.append((h, dup))
    n = 0
    out = []
    for g in keep.values():
        for r in collapse_variants(g):
            r = dict(r, operation="create")
            r["categories"] = CATMAP.get(r["categories"], r["categories"])
            out.append(r)
    handles = list(keep)
    for i in range(0, len(handles), 110):
        s = set(handles[i : i + 110])
        n += 1
        with open(f"{P}import_batch_{n:02d}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, cols, quoting=csv.QUOTE_ALL)
            w.writeheader()
            w.writerows(r for r in out if r["handle"] in s)
    print(
        len(handles), "products,", len(out), "rows,", n, "batches; merged duplicates:", len(dropped)
    )
    for a, b in dropped:
        print("  dropped", a, "(kept", b + ")")


main()
