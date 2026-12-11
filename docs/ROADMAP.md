# Roadmap

| Phase | Inputs to outputs | Depends on | Gate |
|---|---|---|---|
| 00 Foundation (done) | Spec to repository, contracts, engine, CLI | none | Gate passes |
| 01 Discovery | Images to assets, regions, variants, prices, verified URLs | 00 | Pilot thresholds; every asset resolved or in review |
| 02 Enrichment | Template and verified pages to mapping and attributes | 01, a template | Every filled field has provenance |
| 03 Refinement | Attributes to names, categories, descriptions, SEO | 02 | No unsupported facts added |
| 04 Quality assurance | Conflicts, duplicates, approvals | 01 to 03 | No open blocking review items |
| 05 Export | Approved rows to CSV; optional Sheets or store | 04 | Round trip against template; publishing needs approval |
| 06 Reuse | New datasets, suppliers, templates | 05 | A second dataset runs on configuration only |

Each phase gets a task file in `tasks/` when it starts.
