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

**Strict batches 1-2 (2026-12-30, this Mac):** 52 of 399 photos -> 68 variants: 38 ready, 30 held,
in `workspace/exports` (cumulative). Nothing imported. Verdicts and scripts (`make_supplier-01.py`,
`make_photos.py`): `workspace/state/reviewed/`. Where no shop picture matches the pack, a cropped own
photo is used: upload `workspace/exports/photos.zip` contents with the CSV (`image_files`). Other
sizes of store products and single units from multi-packs are new drafts (never add options to a
live product by CSV). Left: 347 photos; batch 3 needs the owner's approval. Shelf photos from
`multiple/0000157` on were skipped for their own batch.

## Next (owner)
1. Confirm photo price = cost or retail; accept or rename the proposed categories (gate T02-05).
2. Review sections B and C of `enriched_products_annotated.csv` (estimated prices, unsure names).
3. Products without photos: provide a public place for the owner's own photos, or more shop pages
   (`urls add` -> `urls verify` -> `enrich run` -> `enrich images` -> `enrich export --store-export <store.csv> --force`).
4. Phase 01 carry-overs: gold-label pilot (T01-08); back up the originals to another drive.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Gate: `uv run python scripts/verify.py`. Backups of the database: `workspace/state/*.bak-*`.
