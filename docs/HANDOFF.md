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

**Imported 2026-12-31** (drafts, stock 10), sizes merged into variants, then a cleanup pass.
Store: 783 products, all stock 10 or more. New sizes on live products are `active`, except
PI-1327 (no Bangladeshi price). PI-1139, 1246, 1270 retired (store already had those sizes).
PI-1046 and 1239 were recreated to fix their pictures.
Records: `workspace/exports/imported_2026-12-31*.csv`, `finish_*.csv`, `re_*.csv`.
Photos: `workspace/originals-archive/2026-12-31/`, zip copy in the owner's iCloud Drive
(`SaraMart-photo-backup-2026-12-31.zip`). `incoming/supplier-01/` is empty.

## Open (needs information not available here)
- Need a close-up photo: Cetaphil Moisturising Cream tub and Cream Ultimate tub (weight unreadable),
  Cathy Doll perfume lotion pouches (scent and size unreadable). Not listed.
- No Bangladeshi price found (estimates stand): PI-1303, PI-1327, PI-1352, Brut 600ml, Posh.
  PI-1083 price copied from its sister soaks. Sizes assumed: PI-1036, 1461, 1463.
- PI-0384 (older product): purple shampoo picture; confirm which shampoo is stocked.
- Phase 02 gate T02-05 and Phase 01 gold labels (T01-08) need the owner's judgement.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Gate: `uv run python scripts/verify.py`. Backups of the database: `workspace/state/*.bak-*`.
