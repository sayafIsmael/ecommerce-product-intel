# Handoff (2026-12-31)

## State
Phase 00 and Phase 01 are built; the Phase 01 quality gate is still open (owner gold labels, T01-08).
**Phase 02 is built** (T02-01..04 done) and stops at its gate (T02-05, owner decisions).
Details: [PHASE02.md](PHASE02.md).

**New Mac copy (2026-12-30):** its workspace is empty; the data below is on the earlier computer. New photos
go in `incoming/supplier-01/{Single,multiple}`. Supplier unknown, so `supplier-01` is the default.
Export now needs a fresh store export (`--store-export`) and holds products the store already has.

On the earlier computer, `workspace/exports/enriched_products.csv` holds all 477 variants (423 products) in the owner's exact
40-column template, plus the annotated file, the LLM guide and the report.

| Price basis | Rows |
|---|---|
| Shop price (verified page) | 280 |
| Closest-listing estimate | 86 |
| Comparable-products estimate | 86 |
| Supplier photo price (last resort) | 16 |
| Foreign price converted (FX x 1.15) | 9 |

Photos: 401 of 423 products have a link (237 variants exact page, 195 other pack of the same product,
19 closest page, 26 none). Photo review fixed two names (`config/corrections.yaml`).

**Strict run plus research (2026-12-31).** The owner asked for researched or estimated figures instead
of questions. In `workspace/exports`: `enriched_products.csv` 368 rows (148 marked section C: estimated
price and/or unsure identity), `enriched_products_no_estimates.csv` 220 rows without section C, 103 held
with reasons, `photos.zip`. The store's CSV parser reports no issues on both; the live server validator
was not run. Scripts in `workspace/state/reviewed/`:
`check.py` (export, fields, checks), `third_pass.py` (estimates; run `audit_urls.py` after it). Do not
rerun `make_supplier-01.py`.

**Imported 2026-12-31, four batches, all drafts, stock 10:** 220, 114, 38 and 16 rows (388 of 471).
Then same-product sizes among the drafts were merged as variants (owner rule: one product, sizes as
variants). Store: 792 products, 387 new SKUs; PI-1139 archived (200ml already on PI-0275).
Records: `workspace/exports/imported_2026-12-31*.csv`. Batch 4 (`sixth_pass.py`) released rows the
similarity check had held wrongly (other product or clearly other size). CeraVe cream and lotion
are products with size options. Country of origin is mostly blank; no collections.

## Next (owner)
0. Approve or not: move sizes into live products PI-0375, 0444, 0138, 0453, 0004, 0454, 0163, 0450,
   P0033. The CSV importer replaces their original variant; add the new sizes as `disabled`.
1. Before publishing, check flagged prices. Likely high: PI-1303 (2485), PI-1117 (985). Likely low:
   Simple 1L bath soak, Brut 600ml, Posh. Estimates also: PI-1327, PI-1352. Sizes assumed: PI-1036,
   1446, 1447, 1461, 1463.
2. PI-1046 and PI-1239: main picture replaced, but the variant picture is still the old one (the
   store refused the update: "This product could not be saved"). Change it in the dashboard.
3. 83 rows not imported: 80 matched to a store product or repeated (some store pages state no size),
   PI-1431 (brand unreadable), PI-1002 (sample), PI-1421 (catalogue picture).
4. Wide shelf photos in `multiple/` were not exhaustively read; far-off items may be missing.
5. Older store product PI-0384 (Color Protect) shows a purple shampoo picture.
6. Phase 02 gate T02-05 and Phase 01 gold labels (T01-08) are still open. Back up the originals.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Gate: `uv run python scripts/verify.py`. Backups of the database: `workspace/state/*.bak-*`.
