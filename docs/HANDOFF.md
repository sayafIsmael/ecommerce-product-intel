# Handoff (2026-12-12)

## State
Phase 00 audited. Phase 01 code is built, tested and gated (121 tests, `scripts/verify.py` green)
but the **Phase 01 quality gate is NOT passed**: it needs owner-confirmed pilot gold labels.
The Phase 01 base draft came from an earlier OpenCode session; it was reviewed, repaired, tested.
Real workspace: DB at schema v3, OCR and barcode done for all 303 dataset assets, 24-image pilot
committed (33 products, 35 variants, 2 prices), 279 `discover` jobs still pending.
Backup of the pre-migration DB: `workspace/state/pipeline.db.bak-pre003`.

## Next (owner decisions needed, then T01-08 / T01-09 in `tasks/phase-01.yaml`)
1. Owner reviews `workspace/exports/discovered_products.csv` and confirms or corrects the 24 pilot
   rows (gold labels). Then measure recall, price and URL precision (thresholds: QUALITY_GATES).
2. Owner decides an agent quota or budget for the other 279 images (`packets` makes 8 per call;
   use `--budget`). Full run only after step 1 passes.
3. URL research: 5 candidates tried, 0 verified (4 sites refused with 403/429, 1 wrong size).
   Blocked pages go to `review`; do not bypass. A manual `urls add` of reachable pages is allowed.
Do not start Phase 02.

## Commands
See `docs/RUNBOOK.md` (Phase 01 flow). `uv` PATH: open a new terminal after winget install.

## Open items
- Owner: is `650/-` or `2430/-` cost or retail, and BDT? Stored as `profile_assumed`, flagged.
- Owner: reference CSV template (Phase 02); back up originals to another drive.
- 112 open review items (mostly `url_unresolved`); shelf photos give brand-level results only.
- Some photos contain supplier business cards. Do not extract personal data.
- An `opencode-cli` process was running during this work; recheck `git status` before committing.

## Data locations
Originals (read only): `..\pending real name\Unsorted`. Copies, manifest, DB, exports: `workspace/`.
