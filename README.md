# product-intel

Turns supplier product images into verified, template-compatible e-commerce catalogs.
**Status: Phase 00 (foundation).** No dataset processing is implemented yet.

```
uv sync
uv run pipeline init
uv run pipeline doctor
uv run python scripts/verify.py
```

- Agents start at [AGENTS.md](AGENTS.md).
- Operating guide: [docs/RUNBOOK.md](docs/RUNBOOK.md). Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- Supplier images, databases and exports stay in `workspace/` and are never committed.
