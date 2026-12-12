# Changelog

## 0.1.0 (Phase 01, in progress)
- Ingest with exact and near-duplicate detection; RapidOCR and zxing-cpp stages; agent packets
  and all-or-nothing `submit`; regions, products, variants, prices; review queue.
- URL verification: robots.txt, rate limit, redirect and private-host checks, identity-based
  page matching; blocked sites go to review. `reconcile`, `backup`/`restore`, `export`.
- Migrations 002 (discovery) and 003 (near-duplicate distance may be 0).
- Base draft came from an earlier OpenCode session and was reviewed, repaired and tested.
- Pilot: 24 images processed; gold labels and the quality gate are pending the owner.
- Full run: all 303 images discovered (423 products, 477 variants, 23 BDT prices, 227 unreadable
  regions). Gold-label measurement still pending.

## 0.0.1 (Phase 00)
- Repository, quality gate, task registry and CI definition.
- Versioned contracts: jobs, agent packets, review items, templates, mappings, configuration.
- SQLite migration 001 and a durable job engine with leases, run lock, retry and invalidation.
- CLI: `init`, `doctor`, `status`, `run`, `resume`, `retry`; later commands are stubs.
- `scripts/migrate_sources.py`: reversible, verified copy of original images.

### Phase 00 audit
- Fixed: job identity ignored the payload; dry run failed on a new dataset; packet paths could
  escape; rollback could delete copies shared between datasets; unsafe dataset names; templates
  accepted unknown encodings and blankable required columns; archive and HEIC files not ignored.
- Added: `--phase`, `--budget` (exits 2 until Phase 01), `retry --dry-run`, run progress,
  per-job packet assets, template quoting, dependency checks, stricter task registry checks.
- URL research: export gains `suggested_url` (search-found, not page-verified); size check accepts a label that prints two units ("75 g (2.6 OZ)"); 10 verified and 68 suggested links added for rows with a size. Second pass (including unsized rows with clear identity): later passes over named brands: 77 verified, 330 suggested, 70 blank (brand check now ignores accents, apostrophes, plurals, descriptor words and bracketed aliases) in total.
