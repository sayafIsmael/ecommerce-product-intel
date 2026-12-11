# 0004 Content-addressed source store
**Status:** accepted
**Context:** many images repeat across folders and file names carry no meaning.
**Decision:** copy each unique file to a SHA-256 path, read-only; keep every original path in a
manifest. Originals are never moved.
**Consequences:** duplicate disk use (small), trivial deduplication and verification, reversible.
Near-duplicates are flagged for review, never merged automatically.
