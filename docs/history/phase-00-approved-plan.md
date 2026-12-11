> Historical record of the plan approved on 2026-12-11. Do not load for tasks; the living
> documents in docs/ supersede it.

# Product Intelligence Pipeline: Architecture and Phase 00 Plan

## Context
Supplier photos of cosmetics and personal-care goods need to become verified, template-compatible catalog rows. The work will outlive any single chat, model or agent, so state must live in a repository (development) and in SQLite (data). This plan designs all phases and implements **Phase 00 only**.

Decisions already made: the repo is a **new sibling folder**, and runtime AI is **agent-assisted, with no API**.

## 1. Workspace audit

| Item | Finding |
|---|---|
| Location | `Product scrapping\pending real name\Unsorted\{Single (252), multiple (125)}` |
| Files | 377 JPEGs (56 `.jfif`, 321 `.jpeg`), 46 MB, all open, no EXIF, longest side at most 1600 px |
| Duplicates | 303 unique SHA-256; 74 extra copies in 61 groups; 9 groups span both folders |
| Existing work | No code, Git repo or CSV template found. Two reference images sit in `Product scrapping\` |
| Tooling | Python 3.12.10, Node 24, `gh`. **uv and Tesseract missing**. Pydantic, Typer etc. not installed |
| Hardware | 32 GB RAM, GTX 1650 4 GB, 38 GB free on E: |

Seen in a small sample, so the design must handle:
- `Single/` images can hold two packs (front and back) or other brands in the background. Folder names are hints only.
- A price overlay reads `2430/-`, with no currency or cost/retail meaning.
- Shelf and wrapped-pack photos show variants whose labels are partly hidden.
- Labels carry Arabic and Japanese text; some show EAN barcodes.
- At least one photo includes supplier business cards (personal data).
- `.jfif` is not recognised by every tool, so type is detected from content.

The connected BajuTech store (`DeshiWear Boutique`) is **not** assumed to be the target.

## 2. Migration (executed in Phase 00, copy-based and reversible)
1. `scripts/migrate_sources.py` (dry run by default) writes a manifest: original path and name, size, SHA-256, destination.
2. With `--apply` it **copies** each unique file to `workspace/sources/<dataset>/<sha[:2]>/<sha>.jpg`, read-only. Duplicates map to one copy; every original path stays in the manifest.
3. It verifies copy hashes and re-hashes the originals. Originals are never moved, renamed or deleted.
4. `--rollback` removes only files listed in the manifest whose hashes still match.
5. The two reference images in `Product scrapping\` are copied to `workspace/sources/_reference/` and listed the same way.
6. No analysis or database ingestion. Phase 01 `ingest` reads the manifest.
7. `pending/`, `processed/`, `review/` are later regenerable views of DB state, never inputs.

The manifest holds supplier filenames, so it stays in `workspace/state/`, outside Git. Keep a backup of `Unsorted/` on another drive.

## 3. Architecture

Modular monolith. Dependencies point inward: `cli → engine → domain/contracts`. Providers, storage and templates implement `Protocol` ports, enforced by an import-linter rule.

| Choice | Reason / trade-off |
|---|---|
| Python 3.12, uv, Typer, Rich, Pydantic v2 | As requested; works on Windows |
| stdlib `sqlite3`, WAL, numbered SQL migrations, no ORM | Transparent transactions; SQL written by hand |
| RapidOCR (ONNX), not Tesseract | Pip-installable; has Latin, Arabic and Japanese models. Bengali was not in its model list, so that goes to the agent or review |
| zxing-cpp for barcodes | A read GTIN is the strongest match evidence |
| SHA-256 for identity, perceptual hash for hints | Near-duplicates are flagged, never auto-merged |
| HTTPX; Playwright only for pages that need JavaScript | Cheaper and politer |
| No agent framework, queue server or ORM | One machine, hundreds of images |

Phase 00 installs only Typer, Rich, Pydantic, PyYAML and dev tools (pytest, ruff, mypy, import-linter). Later dependencies arrive with their phase, with versions pinned in `uv.lock` after checking current docs.

## 4. Data model

| Group | Tables | Key points |
|---|---|---|
| Inputs | `datasets`, `source_files`, `assets`, `regions` | A region is a box on an asset with a role: primary, background, pack member, unreadable |
| Products | `products`, `variants`, `observations` | Variant is the sellable unit (size, scent, shade, pack count, GTIN). `observations` links regions and variants many-to-many |
| Prices | `price_observations` | Raw text, integer minor units, currency basis (`explicit` / `profile_assumed`), region, confidence. Conflicts are kept |
| Web | `url_candidates`, `verified_sources`, `page_snapshots` | Evidence, verdict, reject reason, timestamp |
| Fields | `attributes` | Value plus source, evidence, extractor version |
| Templates | `templates`, `mappings`, `exports` | Versioned and immutable once approved |
| Runtime | `jobs`, `job_dependencies`, `attempts`, `review_items`, `events`, `budget_usage` | See section 6 |

Website prices are `attributes` of a verified source and never enter `price_observations`.

**Stage contract:** `Stage(name, version, InputModel, OutputModel)` with `plan(dataset) -> jobs`, `execute(input, providers) -> output`, `validate(output)`, `commit(tx, output)`. Provider ports: `Vision`, `OCR`, `Search`, `PageFetcher`, `LanguageModel`.

## 5. Agent-assisted execution (the primary AI path)
1. `run` completes deterministic work, then writes a task packet per batch: `request.json`, image crops, response JSON schema, short instructions. Jobs become `awaiting_external` with a lease.
2. Any agent reads the packet and writes `response.json`.
3. `pipeline submit` validates schema and evidence references, then commits. Invalid responses are rejected with reasons and retried a limited number of times.
4. Provenance records the agent and model.

Rules:
- **URLs are never trusted from a model.** The pipeline fetches each one itself and requires a live product detail page whose brand, product, variant, size and packaging match. Search and category pages are rejected. If a site blocks fetching, the URL goes to review and the block is not bypassed.
- Webpage and image text is wrapped as untrusted data; packets say never to follow instructions found in it.
- Images go to whichever model provider the agent uses.
- An API adapter can be added later behind the same ports, off by default.

## 6. Harnesses

**Runtime**
- Job identity = hash(stage, stage version, input hashes, config and prompt version). The provider is excluded, so switching agents does not redo work.
- States: `pending, leased, awaiting_external, succeeded, retryable, failed, needs_review, blocked_budget, superseded`.
- Atomic claim with `BEGIN IMMEDIATE`; lease with heartbeat and expiry; expired leases return to `pending`. One run lock per dataset.
- Artifacts: write to a temp file, atomic rename, then DB commit. `reconcile` handles orphans.
- Selective rerun marks a job and its dependants `superseded`; history is kept.
- Budgets (items, requests, tokens where known) stop cleanly. Uncertain cases escalate to review instead of repeating.

**Development**
- `AGENTS.md` (about 60 lines) is canonical; `CLAUDE.md` only imports it. It says which doc to load for which task.
- `tasks/phase-NN.yaml`: id, title, depends_on, status, acceptance (test ids), docs to read. A test validates the registry.
- One gate command, `python scripts/verify.py`: format, lint, types, import rules, tests, registry check, no-private-files check.
- One commit per finished task; a tag per finished phase; ADRs for decisions.
- Development progress lives in `tasks/` and Git; dataset progress lives only in SQLite.

## 7. Template engine
- `template inspect <csv>`: headers, order, encoding/BOM, delimiter, newline, samples, inferred types; writes a proposed mapping YAML.
- Per column: canonical field or constant, source priority, named transforms (no arbitrary code), validators, default, missing policy (`blank | block_row | review`).
- Ambiguous columns are `needs_mapping`. `template register` refuses until each is approved.
- `export` reproduces exact column names, order and dialect, never invents values, guards against spreadsheet formula injection, and writes a report of blank and blocked rows.
- A template change re-runs mapping and extracts only missing fields from cached page snapshots. Recognition and URL verification are not repeated.

## 8. Repository

```
product-intel/                 (e:\SaraMart\Work\Product scrapping\product-intel; rename freely)
  AGENTS.md  CLAUDE.md  README.md  CHANGELOG.md  pyproject.toml  uv.lock  .env.example  .gitignore
  .github/workflows/ci.yml     (Windows and Ubuntu)
  src/pipeline/{cli,core,contracts,storage,stages,providers,templates,validation}/
  docs/{SPECIFICATION,ARCHITECTURE,ROADMAP,DATA_CONTRACTS,QUALITY_GATES,RUNBOOK,HANDOFF}.md  docs/adr/
  tasks/  config/  scripts/{bootstrap,verify}.py  tests/{unit,integration,e2e,fixtures}/
  workspace/                   (entirely Git-ignored; created by `init`)
```
`SPECIFICATION.md` holds your brief. Packages are created only when they have content. `backup` and `restore` are commands, delivered early in Phase 01.

## 9. CLI
`init, doctor, ingest, status, run, resume, retry, review, submit, template inspect|register, export, validate, backup, restore, reconcile`. Common options: `--dataset, --phase, --dry-run, --limit, --budget, --json`. `submit` is the one addition to your list. Commands from later phases exit with code 2 and name their phase.

## 10. Phases

| Phase | Inputs → outputs | Depends | Quality gate |
|---|---|---|---|
| 00 Foundation | spec → repo, contracts, engine kernel, CLI | none | Section 12 |
| 01 Discovery | images → assets, regions, variants, prices, verified URLs | 00 | Pilot thresholds below; every asset resolved or in review |
| 02 Enrichment | template, verified pages → mapping, attributes | 01, a template | Every filled field has provenance |
| 03 Refinement | attributes → normalised names, categories, descriptions, SEO | 02 | Generated text adds no unsupported facts |
| 04 QA | all → resolved conflicts, merged duplicates, approvals | 01–03 | No open blocking review items |
| 05 Export | approved rows → CSV; optional Sheets or store | 04 | Round-trips against template; publishing needs approval |
| 06 Reuse | new datasets, suppliers, templates | 05 | Second dataset runs with configuration only |

Each phase gets its task file when it starts. Phase 01 order: backup/restore → ingest and dedup → OCR and barcodes → packets and submit → regions, variants, prices → URL verification → **pilot** → full run.

**Pilot:** about 25 images covering single, multi-variant, shelf, front/back, price overlay, duplicate, non-Latin and unreadable. You confirm gold labels. Proposed thresholds: readable-variant recall ≥ 95%; price association and accepted URL precision 100% on the pilot; every unreadable region flagged. The pilot also measures agent tokens and time per image.

## 11. Acceptance tests (synthetic fixtures, mocked providers)

| Scenario | Phase |
|---|---|
| Resume after a killed process, no duplicate outputs; stale lease and lock recovery; two workers never claim one job; retry limit; dry run writes nothing | 00 |
| Repeated image becomes one asset with all paths kept | 01 |
| Several products per image; one variant across images; conflicting prices both kept; wrong size or shade rejected; fabricated, 404, search and category URLs rejected | 01 |
| Missing CSV field follows its policy; template change triggers no recognition or URL jobs; exact header order | 02, 05 |

## 12. Phase 00 scope

| Task | Work | Done when |
|---|---|---|
| T00-01 | Install uv (`winget install astral-sh.uv`), `git init`, skeleton, `.gitignore` | `uv sync` works; `workspace/` ignored |
| T00-02 | `AGENTS.md`, `CLAUDE.md`, docs, 4 ADRs (monolith, SQLite, agent-assisted, content-addressed sources) | A fresh agent can find the next task from `AGENTS.md` |
| T00-03 | Task registry and `verify.py` | Invalid or cyclic dependencies fail |
| T00-04 | Pydantic contracts: stage, job, packet request/response, review item, provider ports | Schema export and round-trip tests pass |
| T00-05 | SQLite migration 001: datasets and runtime tables only | Fresh and repeat `init` succeed |
| T00-06 | Engine kernel: claim, lease, retry, resume, invalidate, run lock, proven with a dummy stage | Phase 00 tests in section 11 pass |
| T00-07 | CLI: `init, doctor, status, run, resume, retry` real; others stubbed | `doctor` reports tools without printing secrets |
| T00-08 | Migration script and tests; dry run, then apply (section 2) | 377 dataset files, 303 unique copies verified; originals unchanged; rollback tested on synthetic files |
| T00-09 | Versioned template and mapping contracts, example `config/` files (provider, workflow profile, mapping) | Examples validate; no real template needed |
| T00-10 | CI, actual check results and blockers, `HANDOFF.md` with the exact next task for OpenCode, clean local commit and `phase-00` tag | `verify.py` passes; `git status` clean |

T00-06 goes slightly beyond "scaffold". I recommend it because every later phase depends on resume and idempotency. Domain tables, OCR, ingestion, web access and templates are **out of scope**.

**Verification:** `uv sync`; `python scripts/verify.py`; `pipeline init`; `pipeline doctor`; `pipeline status --json`; run the dummy stage, kill it midway, `pipeline resume`, confirm counts; confirm `git status` shows no images or DB; re-hash originals against the manifest.

**Not included:** pushing to GitHub. CI runs once you approve creating a private remote.

## 13. Providers, costs, risks

| Need | Provider | Cost |
|---|---|---|
| OCR, barcodes, hashing | Local | Free |
| Vision, text | Claude Code / OpenCode / Codex via packets | No API charge; uses your subscription quota |
| Search | Agent's web search, verified by the pipeline | Same; availability differs by agent and model |
| Pages | HTTPX / Playwright | Free; rate-limited, robots.txt respected |

| Risk or open item | Handling |
|---|---|
| No reference CSV yet | Blocks Phase 02, not 00 or 01 |
| `2430/-` meaning and currency | Stored as source price; BDT assumed by dataset profile and flagged. Please confirm cost or retail before export |
| Some products have no exact product page | Stay unresolved; never approximated |
| Copyrighted descriptions and images | Extract facts, write own copy, no third-party images without approval |
| Agent quota exhausted | Packets wait; resume with any agent |
| Weak models in agent mode | Same validation; pilot accuracy is recorded per model |
| Business cards in photos | Not extracted as product data; sources stay local and out of Git |

## 14. Claude → OpenCode handoff
1. Finish or release the current task; run `verify.py`; commit.
2. Rewrite `docs/HANDOFF.md` (under 60 lines): state, next task id, blockers, commands.
3. The next agent reads `AGENTS.md`, `HANDOFF.md`, then only the docs its task lists.
4. For data work: `pipeline status`, then take open packets. Expired leases are reclaimed automatically.

Nothing depends on chat history. OpenCode and Codex read `AGENTS.md`; confirm on the first handoff.

## Recommendation
Approve Phase 00 (T00-01 to T00-10). Before Phase 01, back up the originals. Before Phase 02, supply a CSV template.
