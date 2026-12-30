# Handoff (2026-12-30)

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

**Strict run (2026-12-30, this Mac): all 399 photos processed.** 222 rows (208 products) ready, 249 held with reasons,
in `workspace/exports` (CSV, annotated, held-back, report, `photos.zip`). The store's CSV parser reports
no errors; the live server validator was not run. **Nothing imported; the owner's approval is needed.**
3 photos give no product of their own (date stamp, box back, carton stack). Verdicts and scripts:
`workspace/state/reviewed/` (`apply_batch.py`, `check.py`, which runs `fields.py`; second price search:
`sitemaps.py`, `match.py`, `second_pass.py`; do not rerun `make_supplier-01.py`).
Own-photo crops fill in where no shop picture matches: upload `photos.zip` with the CSV. Other sizes of
store products and single units from multi-packs are new drafts (never add options by CSV).

## Next (owner)
1. Review rows marked B in `enriched_products_annotated.csv` (under 90%) and price notes; then import.
2. Fill `workspace/exports/to_fill.csv`, then run `workspace/state/reviewed/apply_filled.py`: give prices and sizes, say which Olay creams. Confirm the new categories (Home Care,
   Health Care). Country of origin is filled only where a label in a photo says "Made in".
3. Check whitening products may be sold (ingredients not verified).
4. Phase 02 gate T02-05 and Phase 01 gold labels (T01-08) are still open. Back up the originals.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Gate: `uv run python scripts/verify.py`. Backups of the database: `workspace/state/*.bak-*`.
