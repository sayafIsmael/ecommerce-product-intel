# Handoff (2026-12-12)

## State
Phase 00 audited. Phase 01 discovery is complete (303 images, 423 products, 477 variants, 23 BDT photo
prices); its quality gate is still open (needs owner gold labels, T01-08).
**Phase 02 is built** (T02-01..04 done): the owner template `type1` is described and mapped, page
facts are read from verified product pages, and `enriched_products.csv` is exported. It stops at the
Phase 02 gate (T02-05, owner decisions). Details and decisions: [PHASE02.md](PHASE02.md).

Numbers (workspace/exports, regenerate with `pipeline enrich export --force`):
| Setting | Ready to import | Held back |
|---|---|---|
| default (verified pages, photo price = cost) | 58 | 419 |
| `--include-suggested` | 100 | 377 |
| `--photo-price-as retail` | 81 | 396 |
| both | 121 | 356 |
Main hold-back reason (about 360 rows): no Bangladeshi page price. 57 more are unreadable photos.

## Next
1. Owner reviews `enriched_sample.csv` / `enrichment_report.csv` and decides (PHASE02.md, gate T02-05):
   photo price = cost or retail; may suggested pages supply price and photos; categories; photo rights.
2. To raise coverage: find a Bangladeshi shop page (Arogga, Othoba, Rokomari, Shajgoj, Chaldal) for
   each held-back product: `urls add` -> `urls verify` -> `enrich run` -> `enrich images` -> `enrich export`.
3. Phase 01 carry-overs: owner spot-check of `suggested_url` rows; read the 51 unreadable photos;
   back up the originals to another drive.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Backups: `workspace/state/pipeline.db.bak-pre-enrich` (before migration 004).

## Open items
- Owner: photo price meaning; back up originals; some photos hold supplier business cards (personal
  data is deliberately not extracted).
- 753 open review items; 725 are blocking (`unreadable_region`, `url_unresolved`).
- Check `git status` for `opencode-cli` interference before committing.

## Data locations
Originals (read only): `..\pending real name\Unsorted`. Copies, manifest, DB, exports: `workspace/`.
