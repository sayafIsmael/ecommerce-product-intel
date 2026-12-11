# Phase 00 audit (2026-12-11)

Auditor: the agent that built Phase 00, so this is not an independent review.
Method: gate re-run, behaviour probes, history scan, hash checks, Linux container.

| Defect | Fix |
|---|---|
| Two regions of one image produced one job identity | Payload is part of identity |
| `run --selftest --dry-run` failed on a new dataset | Preview without a dataset |
| `--phase` and `--budget` missing from the approved CLI | `--phase` filters; `--budget` exits 2 |
| `--selftest` with an unbuilt phase wrote before rejecting | Reject first |
| Packet asset path could escape; no job-to-asset link | Validated paths, per-job assets |
| Unknown encoding and blankable required column accepted; no quoting in dialect | Validated; added |
| Rollback removed reference copies another dataset listed | Shared copies kept |
| Unsafe dataset name wrote a manifest outside its folder | Name validated first |
| `.zip`, `.heic` and similar not ignored by Git | Ignore and gate lists extended |
| Dependencies on superseded or foreign jobs accepted | Rejected |
| Registry did not check task docs or test names | Checked |
| `reconcile` had no task; specification omitted requirements | Task T01-07; spec completed |

## Evidence
- Windows 10, Python 3.12.10: `scripts/verify.py` all checks passed, 46 tests (28 before).
- Linux (`ghcr.io/astral-sh/uv:python3.12-bookworm`): all checks passed, 46 tests.
- Originals: size, mtime and SHA-256 identical to the pre-migration snapshot.
- Store: 379 manifest entries (377 dataset, 2 reference), 305 read-only copies, 0 bad originals,
  0 bad copies, 0 unlisted files.
- Git history: no image, data, archive or log files; no email, phone or key patterns found.
- Provider independence: no vendor names in `src`, `config`, `scripts` or `tests`.
- OpenCode documentation: it loads `AGENTS.md` (checked through Context7). No live handoff tried.

## Not covered
Hosted GitHub Actions (no remote). Concurrency was tested with threads and one killed process,
not several long-running processes. Long-stage heartbeat and budgets are not implemented.
