# Quality gates

## Every commit
`uv run python scripts/verify.py`: format, lint, types, import layering, tests, task registry,
schema drift, no private files visible to Git.

A task is done when its `acceptance` entries hold. Tests use synthetic fixtures and mocked
providers only: no network, no supplier data.

## Phase completion
All tasks `done`, the gate passes on Windows and Linux, originals match the migration manifest,
and the Git tree is clean. Hosted CI becomes mandatory once a remote exists.

## Required scenarios
| Scenario | Phase | State |
|---|---|---|
| Killed run resumes without duplicates; stale lease and lock; two workers; retry limit; dry run | 00 | covered |
| Repeated image becomes one asset with all paths | 01 | passing (tests/integration/test_ingest.py) |
| Several products per image; one variant across images; conflicting prices both kept | 01 | passing (test_discovery.py) |
| Wrong size or shade, fabricated, 404, search and category URLs rejected | 01 | passing (test_web.py, test_urls.py) |
| Missing field follows its policy; template change triggers no recognition or URL jobs; header order | 02, 05 | passing (tests/unit/test_rows.py, test_template.py, integration/test_enrich.py); owner sample review open |

## Pilot before the full run (Phase 01)
About 25 real images: single, multi-variant, shelf, front and back, price overlay, duplicate,
non-Latin, unreadable. The owner confirms gold labels. Proposed thresholds:
- Readable-variant recall at least 95%.
- Price association and accepted URL precision 100%.
- Every unreadable region flagged.
Record agent, model, tokens and time per image. Accuracy is judged per model.

### Phase 01 pilot result (2026-12-12, 24 images, agent claude-code / claude-sonnet-5-5)
Local OCR and barcode ran on all 303 dataset assets (about 8 minutes, no errors). 24 images
(about 10 single, 9 multi, 4 with barcodes, 1 low-OCR, 1 near-duplicate pair) went through
packets and submit: 33 products, 35 variants, 2 prices, 64 regions, 14 unreadable regions flagged.
- Prices: both are `650/-` and `1100/-` overlays, stored as `profile_assumed` BDT and flagged.
- URLs: 5 candidates from web search. 0 verified, 1 rejected (`wrong_size`, official page lacks
  the 237 mL size), 4 sent to review because the sites refused the fetch (HTTP 403/429; not bypassed).
- NOT measured: recall and precision. They need owner-confirmed gold labels. The gate stays open.
- Not measured: tokens and time per image (no figures available to the agent).
- Shelf photos with small labels yielded brand-level or unreadable regions, not variants.

### Phase 01 full-run result (2026-12-12, all 303 dataset images, agent claude-code / claude-sonnet-5-5)
The owner confirmed the photo prices are BDT and asked the agent to take the recommended
decisions, so the full run went ahead before gold labels existed (the pilot gate stays open).
- 303 of 303 `discover` jobs succeeded in 38 batches of 8; `reconcile` reports no missing,
  corrupt or orphan files. Every dataset image has at least one non-background region.
- 423 products, 477 variants, 23 price observations, 227 `unreadable` regions flagged.
- Prices: all 23 are `profile_assumed` BDT. After the owner's BDT confirmation they were set to
  `accepted` and their `price_currency_assumed` reviews resolved. Cost vs retail is still
  unconfirmed. 454 variants have no photo price.
- GTINs: 8 variants, each read from printed digits with a verified check digit (not scanner decoded).
  Case, bundle and carton codes are deliberately not stored as unit GTINs.
- URLs: 474 variants unresolved, 3 in review, 0 verified. No bulk web research was done.
- Open reviews: 227 `unreadable_region` and 498 `url_unresolved` (both blocking), 4 `url_blocked`,
  1 `url_rejected`, 22 `possible_duplicate_product`, 1 `near_duplicate`.
- Shelf and wall photos yield a few low-confidence items plus unreadable regions, not full variants.
- A mis-mapped batch 12 was found, purged and resubmitted correctly (backup `pipeline.db.bak-pre-fix12`).
- NOT measured: recall and precision (no owner gold labels). All labels are the agent's own reading.
