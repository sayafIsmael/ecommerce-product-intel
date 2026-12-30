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

**Imported 2026-12-31.** The owner approved; the 220 rows (206 products) without section C went into
the live store as drafts through the dashboard. Checked with a fresh store export: 427 to 633 products,
no duplicate SKU, no existing row changed. Record: `workspace/exports/imported_2026-12-31.csv`.
The 148 section C rows and 103 held rows were not imported.

## Next (owner)
1. Stock set to 10 on all 220 imported rows (2026-12-31). Publish after checking the 81 marked rows.
2. Pending: 8 rows needing a pack check (in the held file) and the 148 estimated or unsure rows (`enriched_products.csv`); export again against a fresh
   store export before importing any, so the imported ones are not repeated.
3. Phase 02 gate T02-05 and Phase 01 gold labels (T01-08) are still open. Back up the originals.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Gate: `uv run python scripts/verify.py`. Backups of the database: `workspace/state/*.bak-*`.
