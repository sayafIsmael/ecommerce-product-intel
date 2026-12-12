# mypy: ignore-errors
"""Classify prepared products against the live Sara Mart export (read-only).

Writes workspace/prod/dedupe_report.csv. Never touches production.
"""

import csv
import difflib
import re
import sys

LIVE = "workspace/prod/export_before.csv"
OURS = "workspace/exports/enriched_products.csv"
OUT = "workspace/prod/dedupe_report.csv"
SAME, MAYBE = 0.90, 0.72


def norm(brand: str, name: str) -> str:
    s = f"{brand} {name}".lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(sorted(set(s.split())))


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def main() -> int:
    live, ours = read(LIVE), read(OURS)
    lk = [(x, norm(x["brand"], x["name"])) for x in live]
    seen, rows = {}, []
    for o in ours:
        key = o.get("handle") or o["name"]
        if key in seen:
            continue
        seen[key] = 1
        on = norm(o["brand"], o["name"])
        best, score = None, 0.0
        for x, n in lk:
            if o.get("barcode") and o["barcode"] == x["barcode"]:
                best, score = x, 1.0
                break
            s = difflib.SequenceMatcher(None, on, n).ratio()
            if s > score:
                best, score = x, s
        cls = "exists" if score >= SAME else "ambiguous" if score >= MAYBE else "new"
        rows.append(
            {
                "our_handle": o.get("handle", ""),
                "our_name": o["name"],
                "our_brand": o["brand"],
                "class": cls,
                "score": round(score, 2),
                "live_sku": best["sku"] if best else "",
                "live_name": best["name"] if best else "",
            }
        )
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    from collections import Counter

    print(Counter(r["class"] for r in rows), len(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
