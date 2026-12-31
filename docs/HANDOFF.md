# Handoff (2026-12-31)

## State
Phase 00 and Phase 01 are built; the Phase 01 quality gate is still open (owner gold labels, T01-08).
**Phase 02 is built** (T02-01..04 done) and stops at its gate (T02-05, owner decisions).
Details: [PHASE02.md](PHASE02.md).

New photos go in `incoming/supplier-01/{Single,multiple}`; `supplier-01` is a label, supplier unknown.
Export needs a fresh store export (`--store-export`) and holds products the store already has.
The earlier computer keeps the first strict run (423 products, `workspace/exports/enriched_products*.csv`,
scripts in `workspace/state/reviewed/`). Do not rerun `make_supplier-01.py`.

**Imported 2026-12-31** in several batches (drafts, stock 10, sizes as variants). Final export:
795 products, 838 rows, no duplicate SKU, no zero price, no stock under 10. Batch 5 is PI-1472 to
PI-1484. Records: `workspace/exports/`. Originals: `workspace/originals-archive/2026-12-31*/`, zip
copies in the owner's iCloud Drive. `incoming/` is empty.

**Pictures, 2026-12-31.** Real web pictures replaced supplier crops and wrong variants. 779 of 795
products now show a picture. Rules: [CATALOG_RULES.md](CATALOG_RULES.md).

**Published 2026-12-31** on the owner's instruction: all 795 products, stock 10 on all 838 rows.
Counts of "drafts" and "published" below date from before this.

## Open
- 16 products show no picture, all now published. List: `workspace/exports/needs_picture_2026-12-31.csv`.
  Generic names (e.g. PI-0111, 0121, 0424) need the owner's own photo of the pack.
- About 348 products (38 published) hold a hidden variant picture that differs from the shown one;
  those checked are supplier crops. Pages and cart show the right picture; a catalogue feed might
  not. CSV, editor and connector cannot clear it: ask BajuTech. List:
  `workspace/exports/hidden_variant_pictures_2026-12-31.csv`. Recreating drafts would also work,
  only with the owner's approval.
- Older duplicate listings to merge (PI-0070/0262 and others that share a picture). Owner decides.
- No brand: PI-0039, 0111, 0121, 0122, 0130, 0131, 0234. No country of origin on most products and
  no collections in the store: not invented.
- Some older pictures are clean but under 450 px (no larger copy of the same pack found), and
  some extra gallery graphics fail `check_images.py`. PI-0429's picture may not match its name.
- Estimated prices (batch 5): PI-1474, 1475, 1477, 1478, 1479, 1480, 1483, 1484. PI-1478's
  estimate (877) is barely above cost (850): owner to check.
- Sizes assumed: PI-1036, 1461, 1463, 1476, 1478, 1479, 1481, 1482. PI-1180 says 375ml but the
  photo is a pump bottle: check the size.
- No Bangladeshi price (estimates stand): PI-1303, 1327, 1352, Brut 600ml, Posh.
- Not listed, need a close-up: Cetaphil Cream tubs (weight), Cathy Doll pouches (scent, size).
- PI-0384: purple shampoo picture; confirm which shampoo is stocked.
- Phase 02 gate T02-05 and Phase 01 gold labels (T01-08) need the owner's judgement.
Do not start Phase 03 before the Phase 02 gate is accepted.

## Saved for later: automation
A local WhatsApp-to-store app is designed but not approved or built. Start from
[AUTOMATION_PLAN.md](AUTOMATION_PLAN.md), section 0.

## Commands
`uv` PATH: open a new terminal after winget install. Phase 01 flow in RUNBOOK.md, Phase 02 in PHASE02.md.
Gate: `uv run python scripts/verify.py`. Backups of the database: `workspace/state/*.bak-*`.
