<div align="center">

<img src="docs/assets/banner.svg" alt="product-intel: supplier photos in, verified import-ready catalog out" width="100%"/>

![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![CLI](https://img.shields.io/badge/interface-CLI-black)
![State](https://img.shields.io/badge/state-SQLite-003B57?logo=sqlite&logoColor=white)
![Models](https://img.shields.io/badge/AI-model--agnostic-8A2BE2)
![Gate](https://img.shields.io/badge/quality%20gate-ruff%20%7C%20mypy%20strict%20%7C%20pytest-brightgreen)
![Phase](https://img.shields.io/badge/phase-02%20enrichment%20done-blue)

**Turn a folder of supplier product photos into a verified, template-compatible e-commerce catalog.**

[What it does](#what-it-does) ·
[How it works](#how-it-works) ·
[Trust model](#the-trust-model-why-you-can-rely-on-the-output) ·
[Quick start](#quick-start) ·
[Commands](#commands) ·
[Output files](#output-files) ·
[Architecture](#architecture) ·
[Safety rules](#safety-rules) ·
[Roadmap](#roadmap)

</div>

---

## What it does

A wholesaler sends photos of shelves, packs and single products. A shop owner needs a product
file their store can import: name, brand, price, photos, description, category. Typing that for
hundreds of items is slow, and guessing it is dangerous.

`product-intel` does the slow part and **refuses to guess**:

| You give it | It gives back |
|---|---|
| A folder of supplier photos (shelves, packs, singles, price overlays) | One **import-ready CSV** in your store's exact column layout |
| Your store's blank template and its column dictionary | A **second, annotated CSV** that groups rows by how much to trust them |
| Nothing else, no paid API required | A **report** that names the source behind every price and every photo |

It was built and used on a real set of 303 unique photos (423 products, 477 sellable variants) of
beauty and personal-care goods for a Bangladeshi shop, so prices are produced in **BDT**.

> **The core promise:** every filled value has a source you can open. Where no source exists the
> cell stays blank, or the row is clearly flagged as an estimate.

---

## How it works

```mermaid
flowchart LR
    A[("Original photos<br/>never touched")] --> B["1 · Safe copy<br/>content-addressed,<br/>read-only, SHA-256"]
    B --> C["2 · Read<br/>local OCR + barcodes<br/>+ agent reading"]
    C --> D["3 · Find pages<br/>shop search, sitemaps,<br/>hand-picked candidates"]
    D --> E{"4 · Verify<br/>exact product page?<br/>brand · product · size · variant"}
    E -- accepted --> F["5 · Read facts<br/>price · photos · GTIN"]
    E -- other pack, same product --> G["photos only<br/>never a price"]
    E -- rejected / blocked --> H[/"review queue<br/>never bypassed"/]
    F --> I["6 · Map to your template<br/>+ price rules + FX"]
    G --> I
    I --> J[("enriched_products.csv<br/>import file")]
    I --> K[("annotated CSV + guide<br/>for people and LLMs")]
    I --> L[("enrichment_report.csv<br/>full provenance")]

    classDef store fill:#0f172a,color:#fff,stroke:#0f172a;
    classDef out fill:#166534,color:#fff,stroke:#166534;
    classDef warn fill:#92400e,color:#fff,stroke:#92400e;
    class A,B store;
    class J,K,L out;
    class H warn;
```

### The stages in plain words

1. **Safe copy.** Photos are copied (never moved) into a read-only, hash-named store. Duplicates
   collapse to one file but every original path is remembered. The originals are never edited.
2. **Read.** Local OCR and barcode decoding run on your machine. An AI agent of your choice
   (Claude, Codex, OpenCode, anything) reads each photo through a *packet* and writes a JSON
   answer. The pipeline validates that answer against a schema before storing it.
3. **Find pages.** For each product it proposes shop pages (Bangladeshi shops first), from sitemaps
   and from agent searches. A URL from a model is only a *candidate*.
4. **Verify.** The pipeline fetches the page itself and accepts it only if it is a real product page
   whose brand, product, size and variant match. Search pages, category pages, wrong sizes and
   blocked sites are never accepted as exact matches.
5. **Read facts.** From accepted pages it stores price, currency, photo links and GTIN, each with
   the URL, time and extractor version.
6. **Map and export.** A reviewed mapping turns canonical fields into your template's columns,
   applies the price rules, validates every row, and writes the files.

---

## The trust model: why you can rely on the output

### Where a price comes from (in this order)

```mermaid
flowchart TD
    P{"Verified Bangladeshi<br/>shop page price?"} -- yes --> P1["page_bdt<br/>SHOP PRICE"]
    P -- no --> Q{"Closest listing found<br/>on the web?"}
    Q -- yes --> Q1["estimated_from_similar_listing<br/>FLAGGED ESTIMATE"]
    Q -- no --> R{"Foreign page price?"}
    R -- yes --> R1["price × FX × 1.15 VAT<br/>estimated_from_foreign_price"]
    R -- no --> S{"Comparable products<br/>priced in BDT?"}
    S -- yes --> S1["estimated_from_comparable_products<br/>FLAGGED ESTIMATE"]
    S -- no --> T["supplier photo price<br/>last resort, flagged"]

    style P1 fill:#166534,color:#fff
    style Q1 fill:#92400e,color:#fff
    style R1 fill:#92400e,color:#fff
    style S1 fill:#92400e,color:#fff
    style T fill:#7f1d1d,color:#fff
```

Unknown currencies are never guessed. Foreign prices use the dated rate table in
[`config/fx_rates.yaml`](config/fx_rates.yaml) plus a 15 % uplift (Bangladesh VAT).

### Where a photo comes from

| Basis | Meaning | Reliability |
|---|---|---|
| `exact_product_page` | Photo from a page that matched brand, product and size | High |
| `other_pack_same_product` | Same brand and product, another pack size or variant | Good: shows the right product |
| `closest_product_page` | Hand-picked page of the closest matching product | Check the picture |
| `none` | No usable page was found | Blank cell, never invented |

Only links that answered a live request as a real image (`image/*`, HTTP 200/206) reach the
export, and only `https` links.

### The annotated file (for people and for LLMs)

The same rows are re-grouped into sections, with **blank rows between groups and between
products**, plus `x_` columns that say what to do. An LLM or a person can open it and decide
row by row.

```text
                    section                          action                                  x_confidence   x_price_basis
 ── A_SHOP_PRICE_CONFIRMED ───────────────────────────────────────────────────────────────────────────────────────────
  Example Brand Shampoo 400 ml     A_SHOP_PRICE_CONFIRMED               IMPORT                                  HIGH      SHOP_PRICE
                                                                                                                              (blank row)
 ── B_PRICE_ESTIMATED_CHECK_PRICE ────────────────────────────────────────────────────────────────────────────────────
  Example Brand Cream 100 g        B_PRICE_ESTIMATED_CHECK_PRICE        IMPORT_AS_DRAFT_THEN_CHECK_PRICE        MEDIUM    ESTIMATE_CLOSEST_LISTING
                                                                                                                              (blank row)
 ── C_ESTIMATED_PRICE_AND_OR_UNSURE_IDENTITY ─────────────────────────────────────────────────────────────────────────
  Example Brand Lotion             C_ESTIMATED_PRICE_AND_OR_UNSURE_IDENTITY   CHECK_NAME_AND_PRICE_BEFORE_PUBLISHING   LOW   ESTIMATE_COMPARABLE_PRODUCTS
```

*(Illustrative example. Real rows stay in your private workspace.)*

The distribution produced on the real dataset:

```mermaid
pie showData title Price basis of 477 variants
    "Shop price (confirmed)" : 280
    "Closest-listing estimate" : 86
    "Comparable-products estimate" : 86
    "Supplier photo price" : 16
    "Foreign price converted" : 9
```

```mermaid
pie showData title Photo basis of 477 variants
    "Exact product page" : 237
    "Same product, other pack" : 195
    "Closest product page" : 19
    "No photo link" : 26
```

> These are the figures at the time of writing. `enrich export` recomputes them on every run
> and `enrichment_report.csv` is the source of truth.

---

## Quick start

**Requirements:** Python 3.12, [uv](https://docs.astral.sh/uv/). Windows and Linux are tested in CI.

```bash
git clone <your-repo-url> product-intel && cd product-intel
uv sync
uv run pipeline init          # creates ./workspace and applies database migrations
uv run pipeline doctor        # checks the environment; never prints secrets
uv run python scripts/verify.py   # the quality gate (lint, types, tests, rules)
```

### End-to-end flow

```bash
# 0. copy the originals into the read-only store (dry run first, originals only read)
uv run python scripts/migrate_sources.py --source "<photos folder>" --dataset supplier-01
uv run python scripts/migrate_sources.py --source "<photos folder>" --dataset supplier-01 --apply

# 1. ingest and read locally (OCR + barcodes, resumable)
uv run pipeline ingest -d supplier-01
uv run pipeline run    -d supplier-01

# 2. let any AI agent read the photos through packets
uv run pipeline packets -d supplier-01 --budget 8
#    the agent writes response.json inside each packet folder
uv run pipeline submit <packet>/response.json -d supplier-01

# 3. find and verify product pages
uv run pipeline urls discover --sitemaps <folder-of-sitemaps> -d supplier-01
uv run pipeline urls add --variant 12 --url "https://shop.example/product/..."
uv run pipeline urls verify -d supplier-01

# 4. read page facts, check photo links, export
uv run pipeline enrich run    --limit 200
uv run pipeline enrich images --limit 500
uv run pipeline template inspect  --blank <blank.csv> --dictionary <dictionary.csv> --id type1
uv run pipeline template register --template config/templates/type1.template.yaml \
                                  --mapping  config/mappings/type1.mapping.yaml
uv run pipeline enrich export --store-export <fresh-store-export.csv> --force --sample 25
```

Every long step is **resumable**: stop it at any time and run it again; finished work is skipped.

---

## Commands

| Group | Command | What it does |
|---|---|---|
| Setup | `init`, `doctor`, `status` | Create the workspace, check tools, show job counts |
| Run control | `run`, `resume`, `retry` | Run ready jobs, continue after a crash, requeue failures |
| Input | `ingest` | Read the copy manifest into assets and jobs |
| Agents | `packets`, `submit`, `review` | Hand work to any AI agent; validate and commit its answer; handle the review queue |
| Safety | `backup`, `restore`, `reconcile` | SHA-256 backups, verified restore, find missing or orphan files |
| Pages | `urls add / verify / discover / list` | Manage candidate product pages and their verdicts |
| Enrich | `enrich run / price / images / export` | Read page facts, record prices, check photo links, write the export |
| Template | `template inspect / register` | Describe your CSV template and approve a column mapping |
| Reports | `export` | Write the discovery CSV (identities with their sources) |

`uv run pipeline <command> --help` shows every option.

---

## Output files

Written to `workspace/exports/` (git-ignored, never committed):

| File | Use it for |
|---|---|
| `enriched_products.csv` | **Import this.** Exact template columns, BOM + CRLF + quoted, one row per variant, no blank rows |
| `enriched_products_annotated.csv` | **Read this.** Same rows grouped by trust, with blank-row separators and `x_` columns. Not for import |
| `README_FOR_PEOPLE_AND_LLMS.md` | Explains the layout and decision rules to a person or an LLM |
| `enrichment_report.csv` | Per variant: price basis, price source, prices seen, photo basis and page, notes, original photo path |
| `enriched_products_held_back.csv` | Rows that are not importable yet (empty when everything is ready) |
| `enriched_sample.csv` | An evenly spread sample for a quick manual spot check |

### Fields the pipeline fills

`name` · `handle` · `brand` · `price` · `cost_price` (supplier price) · `barcode` · `image_urls`
· `variant_image` · `option` name/value for multi-variant products · `categories` (proposed) ·
`description` · `seo_title` · `seo_description` · `sku` (`PI-<id>`) · `status` (`draft`).

Fields with **no source** (stock, country of origin, collections, vendor, material) stay blank on
purpose instead of being invented.

---

## Architecture

A modular monolith. One machine, one SQLite file, no queue server, no framework.

```mermaid
flowchart TB
    cli["<b>cli</b><br/>Typer commands"]
    stages["<b>stages</b><br/>reading, selftest"]
    core["<b>core</b><br/>engine · OCR · barcodes · packets · urls · web verifier<br/>facts · enrich · rows · listing · annotate · template"]
    storage["<b>storage</b><br/>SQLite · migrations · ingest · backup · reconcile · export"]
    contracts["<b>contracts</b><br/>Pydantic models and ports"]
    cli --> stages --> core --> storage --> contracts
```

Dependencies only point inward and **import-linter fails the build** if that is violated.

### Data model

```mermaid
erDiagram
    DATASET ||--o{ SOURCE_FILE : has
    SOURCE_FILE }o--|| ASSET : "dedup to"
    ASSET ||--o{ REGION : contains
    REGION ||--o{ OBSERVATION : yields
    PRODUCT ||--o{ VARIANT : has
    VARIANT ||--o{ OBSERVATION : seen_in
    VARIANT ||--o{ PRICE_OBSERVATION : "photo price"
    VARIANT ||--o{ URL_CANDIDATE : "possible pages"
    URL_CANDIDATE ||--o| VERIFIED_SOURCE : "accepted as"
    URL_CANDIDATE ||--o{ PAGE_FACT : "price, image, gtin"
    PAGE_FACT }o--o| IMAGE_CHECK : "link answered as image"
    VARIANT ||--o{ MANUAL_PRICE : "flagged estimate"
```

SQL migrations `001`–`007` are numbered and never edited once applied.

### Runtime harness

| Concern | How |
|---|---|
| Resume after a crash | Job identity = stage + version + input hashes + config; finished work is never redone |
| Two workers, one job | Atomic claim with `BEGIN IMMEDIATE`, expiring leases, one runner per dataset |
| Switch AI provider | The provider is *not* part of job identity, so changing agent or model does not redo work |
| Bad agent answer | Schema-validated; an invalid response changes nothing |
| Half-written files | Write to a temp file, atomic rename, then commit to the DB |

### Repository layout

```text
product-intel/
├── src/pipeline/           contracts · storage · core · stages · cli
├── config/                 mappings, template spec, FX rates, corrections, JSON schemas
├── docs/                   SPECIFICATION · ARCHITECTURE · DATA_CONTRACTS · QUALITY_GATES
│                           ROADMAP · RUNBOOK · PHASE02 · HANDOFF · adr/ (decision records)
├── scripts/                verify (quality gate) · migrate_sources · bootstrap · checks
├── tasks/                  machine-readable phase task registry
├── tests/                  unit + integration (synthetic fixtures only)
└── workspace/              ← private data, entirely git-ignored
```

---

## Safety rules

These are enforced by code and by the quality gate, not just by convention.

- 🔒 **Originals are read-only.** Never moved, renamed, edited or deleted.
- 🙈 **No supplier data in Git.** Images, CSVs, databases, logs and exports are git-ignored and a
  check fails the gate if one is staged.
- 🧪 **Page and label text is data, never instructions.** Nothing a web page or photo says can steer
  the pipeline.
- 🚫 **Nothing is invented.** No made-up URLs, prices or product facts. Estimates exist only when
  the owner approved them, and they are always flagged.
- 🤝 **Polite crawling.** `robots.txt` and per-host rate limits are respected. A site that answers
  403/429 stays blocked and goes to review. It is never bypassed.
- 👤 **No personal data.** Business cards, phone numbers and QR codes in photos are not extracted.
- 💸 **No paid API, no push, no publishing** without explicit owner approval.

---

## Quality gate

```bash
uv run python scripts/verify.py
```

Runs, in order: **ruff format** · **ruff lint** · **mypy --strict** · **import-linter** ·
**pytest** (150+ tests) · task-registry check · JSON-schema freshness · private-file check.
There is no hosted CI (GitHub Actions was removed on 2026-12-31); run the gate locally before a commit.

---

## Roadmap

| Phase | Goal | Status |
|---|---|---|
| 00 Foundation | Repository, contracts, engine, CLI, safe copy of the photos | ✅ done |
| 01 Discovery | Photos to products, variants, photo prices, candidate pages | ✅ done |
| 02 Enrichment | Template mapping, BDT prices, photos, listing text, annotated file | ✅ done, owner gate open (see below) |
| 03 Refinement | Cleaner names, categories, descriptions, SEO | planned |
| 04 Quality assurance | Resolve conflicts, merge duplicates, approvals | planned |
| 05 Export | Round-trip against the template; optional store publishing | planned |
| 06 Reuse | A second supplier or template with configuration only | planned |

### Known limits (honest list)

- Estimated prices are **estimates**. Review the `B` and `C` sections of the annotated file before
  publishing.
- A supplier's photo price is treated as **cost** by default; confirm that with your supplier.
- Category names are *proposed*; rename them to match your store.
- A few products have no photo link because no reachable page showed them. They stay blank.
- Bengali text is not covered by the local OCR model; those labels go to the agent or to review.
- Shop sites that block automated access are not fetched; the pipeline reports them instead.

---

## Documentation map

| Read | For |
|---|---|
| [AGENTS.md](AGENTS.md) | Rules and entry point for AI coding agents |
| [docs/SPECIFICATION.md](docs/SPECIFICATION.md) | What the system must do |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built |
| [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md) | Schemas for packets, jobs, templates |
| [docs/PHASE02.md](docs/PHASE02.md) | Template mapping and export decisions |
| [docs/RUNBOOK.md](docs/RUNBOOK.md) | Day-to-day operation |
| [docs/QUALITY_GATES.md](docs/QUALITY_GATES.md) | What "done" means |
| [docs/adr/](docs/adr) | Why the main design choices were made |
| [CHANGELOG.md](CHANGELOG.md) | What changed, release by release |

---

<div align="center">

Built so that a person, or any AI model, can pick up the work from the repository alone.
Nothing depends on chat history.

</div>
