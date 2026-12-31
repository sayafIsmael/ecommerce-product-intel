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

**Imported 2026-12-31** in several batches (drafts, stock 10, sizes as variants). Final export:
795 products, 838 rows, no duplicate SKU, no zero price, no stock under 10. Batch 5 is PI-1472 to
PI-1484. Records: `workspace/exports/`. Originals: `workspace/originals-archive/2026-12-31*/`, zip
copies in the owner's iCloud Drive. `incoming/` is empty.

**Pictures fixed 2026-12-31.** Supplier-photo crops replaced with real web pictures on 305 products;
removed where no correct one was found (56). Rules: [CATALOG_RULES.md](CATALOG_RULES.md).

## Open
- 69 products have no picture, 13 of them published (PI-0016, 0070, 0111, 0121, 0122, 0235, 0252,
  0262, 0310, 0330, 0424, 0430, 0431). List: `workspace/exports/needs_picture_2026-12-31.csv`.
- 20 older products keep extra gallery graphics or small pictures that fail `check_images.py`.
- 53 removed crops remain as hidden variant picture links (CSV cannot clear them; PI-0122 is the
  only published one and shows none). Recheck before publishing the drafts.
- Estimated prices (batch 5): PI-1474, 1475, 1477, 1478, 1479, 1480, 1483, 1484. PI-1478's
  estimate (877) is above the Thai retail equivalent and barely above cost (850): owner to check.
- Sizes assumed: PI-1036, 1461, 1463, 1476, 1478, 1479, 1481, 1482.
- No Bangladeshi price (estimates stand): PI-1303, 1327, 1352, Brut 600ml, Posh.
- Not listed, need a close-up: Cetaphil Cream tubs (weight), Cathy Doll pouches (scent, size).
- PI-0384: purple shampoo picture; confirm which shampoo is stocked.
- Phase 02 gate T02-05 and Phase 01 gold labels (T01-08) need the owner's judgement.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Gate: `uv run python scripts/verify.py`. Backups of the database: `workspace/state/*.bak-*`.
