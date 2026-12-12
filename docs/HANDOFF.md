# Handoff (2026-12-12)

## State
Phase 00 audited. Phase 01 code is built, tested and gated (`scripts/verify.py`). The **full
discovery run is complete**: all 303 dataset images are in the DB (423 products, 477 variants,
23 BDT prices, 227 unreadable regions) and exported to `workspace/exports/discovered_products.csv`.
The Phase 01 **quality gate is still open**: recall and precision need owner gold labels; all
labels so far are the agent's own reading. Details: `docs/QUALITY_GATES.md` (full-run result).
Backups: `workspace/state/pipeline.db.bak-pre003`, `.bak-pre-fix12`, `.bak-pre-price-accept`.

## Next
1. Owner spot-checks `discovered_products.csv` (start with rows with prices, GTINs and the
   low-confidence shelf items) so recall and price precision can be measured (T01-08).
2. Phase 02: map to the owner template in `workspace/templates/type1` (`products-blank-en.csv`,
   `products-dictionary-en.csv`). The template requires `name` and `price` to create a product.
   Only 23 variants have a photo price and its cost-vs-retail meaning is unconfirmed, so the
   price policy must be decided first. Use the `TemplateSpec`/`MappingSpec` contracts.
3. URL research (2026-12-12, two passes): about 250 variants searched, including unsized rows whose
   brand, product and variant were clear. 55 `exact_url` (page-verified), 235 `suggested_url` (found by
   search; fetch blocked or the free-text variant label is not on the page), 187 blank. Blank rows are
   mostly unreadable names/variants (confidence < 0.6) or products with no web listing found.
   Next: owner spot-check of `suggested_url`; remaining named products (Colgate, Blends, Parachute, TRESemme masks,
   Sunsilk, Garnier Papaya/Rice, Vaseline Gluta) can be researched the same way: `urls add`, `urls verify`, `export --force`.
   Blocked pages stay in review; never bypass.
Do not start Phase 02 code before the price decision.

## Commands
See `docs/RUNBOOK.md` (Phase 01 flow). `uv` PATH: open a new terminal after winget install.

## Open items
- Owner: are the 23 photo prices cost or retail? (BDT is confirmed.)
- Owner: back up originals to another drive.
- 753 open review items; 725 are blocking (`unreadable_region`, `url_unresolved`).
- Some photos contain supplier business cards; personal data is deliberately not extracted.
- Check `git status` for `opencode-cli` interference before committing.

## Data locations
Originals (read only): `..\pending real name\Unsorted`. Copies, manifest, DB, exports: `workspace/`.
