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
| Repeated image becomes one asset with all paths | 01 | open |
| Several products per image; one variant across images; conflicting prices both kept | 01 | open |
| Wrong size or shade, fabricated, 404, search and category URLs rejected | 01 | open |
| Missing field follows its policy; template change triggers no recognition or URL jobs; header order | 02, 05 | open |

## Pilot before the full run (Phase 01)
About 25 real images: single, multi-variant, shelf, front and back, price overlay, duplicate,
non-Latin, unreadable. The owner confirms gold labels. Proposed thresholds:
- Readable-variant recall at least 95%.
- Price association and accepted URL precision 100%.
- Every unreadable region flagged.
Record agent, model, tokens and time per image. Accuracy is judged per model.
