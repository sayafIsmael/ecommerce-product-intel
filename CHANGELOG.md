# Changelog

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
