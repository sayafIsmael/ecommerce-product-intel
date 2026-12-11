# Changelog

## 0.0.1 (Phase 00)
- Repository, quality gate, task registry and CI definition.
- Versioned contracts: jobs, agent packets, review items, templates, mappings, configuration.
- SQLite migration 001 and a durable job engine with leases, run lock, retry and invalidation.
- CLI: `init`, `doctor`, `status`, `run`, `resume`, `retry`; later commands are stubs.
- `scripts/migrate_sources.py`: reversible, verified copy of original images.
