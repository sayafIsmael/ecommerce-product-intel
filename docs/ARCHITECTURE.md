# Architecture

A modular monolith. Dependencies point inward and are enforced by import-linter:
`cli > stages > core > storage > contracts`. Provider and template adapters get their own
packages when first implemented, behind the Protocols in `contracts/ports.py`.

## Data model
Built (migration 001): `datasets, jobs, job_dependencies, attempts, review_items, events,
run_locks, budget_usage`.

Planned, each added by its phase's migration:

| Group | Tables | Notes |
|---|---|---|
| Inputs | source_files, assets, regions | Region roles: primary, background, pack member, unreadable |
| Products | products, variants, observations | Variant is the sellable unit (size, scent, shade, pack, GTIN); observations are many-to-many with regions |
| Prices | price_observations | Raw text, integer minor units, currency basis `explicit` or `profile_assumed`; conflicts kept |
| Web | url_candidates, verified_sources, page_snapshots | Verdict, reason, evidence, time |
| Fields | attributes | Value, source, evidence, extractor version |
| Templates | templates, mappings, exports | Immutable once approved |

## Runtime harness
Implemented in `core/`:
- Job identity: stage, stage version, input hashes, payload, config fingerprint. The provider is
  excluded, so changing agent or model does not redo work. Enqueue is idempotent.
- Dependencies must be live jobs of the same dataset.
- Claims use `BEGIN IMMEDIATE`. Leases expire; expired work is requeued until its attempt limit.
- A result is accepted only from the current lease owner, and commits with the stage's rows.
- One runner per dataset. After a crash: `resume --force-unlock`, or wait for expiry (5 minutes).
- `invalidate` supersedes a job and its dependants and keeps history.

Designed, not yet implemented:
- Heartbeat during long stages (Phase 01): today a stage must finish within its lease or call
  `Engine.heartbeat`.
- Parking jobs as `awaiting_external` for agent packets (T01-04).
- Budgets (`budget_usage`, `blocked_budget`), rate limits and provider caching (Phase 01).
- Artifact writes: temp file, atomic rename, then DB commit; `reconcile` removes orphans.

## Agent-assisted execution
See [ADR 0003](adr/0003-agent-assisted-ai.md).

## Template engine (Phase 02)
`inspect` reads headers, order, encoding, BOM, delimiter, newline and samples and proposes a
mapping. `register` refuses while any column is `needs_mapping` (`check_mapping`). Transforms are a
closed list, so a mapping cannot run code. Mapping reads canonical fields only; recognition and
URL verification never depend on a template, so a new template reuses them. `export` keeps exact
names, order and dialect, never invents values, guards against spreadsheet formula injection and
reports blank and blocked rows.

## Source store
`workspace/sources/<dataset>/<sha[:2]>/<sha>.<ext>`, read-only, listed in
`workspace/state/migrations/<dataset>.json`. `pending/`, `processed/` and `review/` are
regenerable views of database state, never inputs.

## Technology
Python 3.12, uv, Typer, Rich, Pydantic, stdlib `sqlite3` without an ORM. Phase 01 adds Pillow,
RapidOCR (Bengali was not in its model list, so verify and route to agent or review), zxing-cpp,
and a stdlib `urllib` page fetcher (robots.txt, per-host interval, redirect re-checks, 4 MiB cap;
this replaces the planned HTTPX). Playwright only where a page needs JavaScript. No agent framework, queue server or microservices.

## Phase 01 flow
`ingest` -> assets, `source_files`, exact and near duplicates (migrations 002, 003).
`run` -> OCR and barcode stages (cached by asset and stage version). `packets` parks `discover`
jobs as `awaiting_external` and writes a folder per image; `submit` validates a whole response,
then `commit_discovery` writes regions, products, variants, prices and review items in one
transaction. Product URLs are candidates until `core/urls.py` fetches and verifies them.
`--budget` caps agent packets or fetches per command (calls, not money). Reference images
(role `reference`) never get jobs.
