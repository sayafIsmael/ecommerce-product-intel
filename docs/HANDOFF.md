# Handoff (2026-12-11)

## State
Phase 00 complete and audited. Tag `phase-00-audited` (`phase-00` is the pre-audit state).
No product data has been analysed. No remote. Evidence: `docs/history/phase-00-audit.md`.

## Next task: T01-01, backup and restore (`tasks/phase-01.yaml`)
Acceptance criteria are in the task. Read `docs/ARCHITECTURE.md` and `docs/RUNBOOK.md`.
1. Confirm a clean start: `uv sync`, `uv run python scripts/verify.py` (46 tests).
2. Add `src/pipeline/storage/backup.py` (create, verify, restore). Standard library only.
3. In `src/pipeline/cli/app.py` replace the `backup` and `restore` stubs.
4. Write `tests/integration/test_backup.py`, including a tampered archive and a `../` entry.
5. Update `docs/RUNBOOK.md` (Backups), `CHANGELOG.md`, task status and this file.
6. Gate, one commit. Do not push.
Stop after T01-01. Do not start ingestion. Test only on synthetic files; backing up the real
`workspace/` afterwards is the owner's call, with `--out` on another drive.

## Blockers and open items
- None for T01-01.
- Owner: is a photo price such as `2430/-` cost or retail, and BDT? Needed before export.
- Owner: a reference CSV template (Phase 02).
- Owner: back up the original image folder to another drive.
- `uv` was installed with winget: open a new terminal so it is on PATH.
- Some photos contain supplier business cards. Do not extract personal data.

## Data locations
- Originals (read only): `..\pending real name\Unsorted`
- Copies and manifest: `workspace/sources/`, `workspace/state/migrations/supplier-01.json`
