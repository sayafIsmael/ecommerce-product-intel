# Handoff (2026-12-11)

## State
Phase 00 complete, tagged `phase-00`. No product data has been analysed. No remote.

## Next task: T01-01, backup and restore (`tasks/phase-01.yaml`)
1. Read `docs/ARCHITECTURE.md` (Source store, Runtime harness) and `docs/RUNBOOK.md`.
2. Replace the `backup` and `restore` stubs in `src/pipeline/cli/app.py`; put the logic below
   `cli`, for example `src/pipeline/storage/backup.py`.
3. Copy the database with `sqlite3.Connection.backup`, never by copying the file.
4. Archive that copy, `workspace/sources/` and `workspace/state/migrations/` with SHA-256 list.
5. Restore verifies hashes, refuses a non-empty target without `--force`, keeps files read-only.
6. Add `tests/integration/test_backup.py` (synthetic files), update the stub test and RUNBOOK.
Stop after T01-01. Do not start ingestion in the same change.

## Check results (Windows 10, Python 3.12.10)
- `scripts/verify.py`: all checks passed, 28 tests.
- Kill and `resume --force-unlock`: 5 of 5 jobs succeeded.
- Source copy `supplier-01`: 377 originals, 303 unique, plus 2 reference images; copy hashes
  match names; originals' size, mtime and SHA-256 unchanged.
- Not run: CI (no remote), Linux, any handoff to another agent.

## Blockers and open items
- None for T01-01.
- Owner: is a photo price such as `2430/-` cost or retail, and BDT? Needed before export.
- Owner: a reference CSV template. Needed for Phase 02 only.
- Owner: back up the original image folder to another drive.
- `uv` was installed with winget this session: open a new terminal so it is on PATH.
- Some photos contain supplier business cards. Do not extract personal data.

## Data locations
- Originals (read only): `..\pending real name\Unsorted`
- Copies and manifest: `workspace/sources/`, `workspace/state/migrations/supplier-01.json`
