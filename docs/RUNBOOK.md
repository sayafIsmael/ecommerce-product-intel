# Runbook

Run from the repository root. `PIPELINE_WORKSPACE` overrides `./workspace`.

## Setup
`python scripts/bootstrap.py`, then `uv run pipeline doctor`.

## Self-test (no data touched)
```
uv run pipeline run --selftest 5 --delay 1     # Ctrl+C or kill it midway
uv run pipeline resume --force-unlock          # only if the process is dead
uv run pipeline status
```
`--dry-run` (run, resume, retry) writes nothing. `--phase N` limits work to one phase.
Exit codes: 0 ok, 1 failure, 2 not implemented or bad usage, 3 dataset locked.

## Copy original images into the source store
```
uv run python scripts/migrate_sources.py --source "<folder>" --dataset <name>   # dry run
uv run python scripts/migrate_sources.py --source "<folder>" --dataset <name> --apply
uv run python scripts/migrate_sources.py --dataset <name> --rollback
```
`--reference <file>` (repeatable) also stores loose reference images. Originals are only read.
Dataset names use lowercase letters, digits, `-` and `_`.
Rollback removes copies whose hash still matches and no other dataset lists. Once Phase 01 has ingested a dataset, do not
roll it back.

## Backups
`pipeline backup --out X.zip` and `pipeline restore X.zip [--force]`. Keep your own copy of the
original images on another drive too.

## Phase 01 flow
```
uv run pipeline init                         # applies migrations (v3)
uv run pipeline ingest -d <name>             # manifest -> assets, duplicates, jobs
uv run pipeline run -d <name>                # local OCR + barcode, resumable
uv run pipeline packets -d <name> [--asset SHA_PREFIX ...] [--budget N]   # agent packets (max 8)
#   the agent writes response.json in each packet folder
uv run pipeline submit <packet>/response.json -d <name>
uv run pipeline urls add --variant ID --url URL ; uv run pipeline urls verify -d <name>
uv run pipeline review ; uv run pipeline reconcile ; uv run pipeline export -d <name>
```
`packets` reclaims expired leases first. Packet folders are working files under `workspace/`.

## Phase 02 flow
See [PHASE02.md](PHASE02.md): `template inspect`, `template register`, `enrich run`, `enrich images`, `enrich export`.
