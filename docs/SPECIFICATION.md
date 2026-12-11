# Specification

Convert supplier product images into verified, structured, template-compatible e-commerce
catalogs. Independent of any AI model, agent, supplier, marketplace or CSV format.
Interruption-safe, incremental and cross-platform, including Windows.

## Discovery
- An image may hold one product, several products or variants, a shelf, or repeats. Never assume one.
- Identify every readable unique product and variant, with region-level evidence and many-to-many
  image/product links. Never silently skip unreadable regions or ambiguous products.
- Take a source price only when visible and reliably tied to its product. Store numeric BDT,
  original text, evidence, conflicts and uncertainty. Keep it separate from website prices.
- Find the exact product detail URL. Verify brand, identity, variant, size, volume, packaging and
  identifiers. Reject approximate matches, fabricated URLs, category pages and search results.
  Keep every candidate, evidence, timestamp and unresolved case.

## Templates
- Any reference CSV may be supplied later. Inspect headers, order, samples, encoding, types,
  required fields and constraints; propose a mapping; require approval for ambiguous columns.
- Per field: sources, extraction strategy, transforms, validation, default, missing-value policy.
- Extract only missing fields, from verified pages, with provenance. Export exact names and order.
- Changing a template must not repeat image recognition or URL research.

## Later processing
Normalisation, descriptions, SEO, categories, attributes, variants, quality assurance, manual
review, CSV export, optional Google Sheets and platform integrations. See [ROADMAP](ROADMAP.md).

## Operation
- SQLite is the authoritative state. Source images are immutable. Folders reflect committed state,
  and interrupted file operations can be reconciled.
- CLI: dataset and phase selection, dry runs, batch limits, budgets, human-readable progress.
- Vision, OCR, search, page extraction and language model providers are interchangeable; their
  logic stays out of domain code. Escalate uncertain cases to a stronger model or review rather
  than repeating expensive calls. Track usage and respect rate limits.
- Tests use mocked providers and synthetic fixtures; a small real-image pilot measures accuracy
  before the full dataset.
- Webpage content is untrusted data, never agent instructions.
- Deterministic jobs, transactional writes, atomic claiming, locks, retry limits, crash recovery,
  duplicate-free resume, selective reruns, dry runs, independent dataset profiles.
- Prefer deterministic code, local OCR, hashing, caching and crops before AI calls. Reuse verified
  results. Respect budgets and rate limits; stop safely when a quota runs out.
- Free and local first. No paid API or charge without approval. Chat subscriptions do not
  include API access, so an agent-assisted mode is required.
- Respect site access rules, privacy and content rights.
