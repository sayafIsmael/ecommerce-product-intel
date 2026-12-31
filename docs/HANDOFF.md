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

**Imported 2026-12-31** (drafts, stock 10), then sizes merged into variants. Store: 784 products,
826 variants, all stock 10 or more; 386 new codes checked. Eight live products got extra sizes,
added `disabled`. PI-1139 and PI-1246 retired (the store already had those sizes).
Records: `workspace/exports/imported_2026-12-31*.csv`.
**Photos of this batch moved** to `workspace/originals-archive/2026-12-31/` (399 files, SHA256.txt).
`incoming/supplier-01/` is empty, ready for new photos. Database paths still name the old place.

## Next (owner)
1. Check prices, then switch on the new sizes on PI-0375, 0444, 0138, 0453, 0004, 0454, 0163, 0450.
2. Check flagged prices: high PI-1303, PI-1117; low Simple 1L bath soak, Brut 600ml, Posh;
   estimates PI-1327, PI-1352. Sizes assumed: PI-1036, 1446, 1447, 1461, 1463.
3. Replace variant pictures of PI-1046 and PI-1239 in the dashboard.
4. Wrong pictures on older products: PI-0138 (Radiant Rose), PI-0384 (purple shampoo).
5. Not imported: 83 rows (in store, repeats, PI-1002/1421/1431); PI-1270 kept as a draft, it may
   copy a PI-0118 size. Wide shelf photos were not exhaustively read.
6. Phase 02 gate T02-05 and Phase 01 gold labels (T01-08) are still open. Back up the originals.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Gate: `uv run python scripts/verify.py`. Backups of the database: `workspace/state/*.bak-*`.
