"""Reconcile the database with the source store and rebuild derived folders.

Derived folders are never inputs. They are cleared and rebuilt from committed state, so an
interrupted file operation is repaired by running this command again.
"""

import json
import os
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from pipeline.storage.ingest import sha256
from pipeline.storage.workspace import derived_dirs, sources_dir


@dataclass
class ReconcileReport:
    assets: int = 0
    missing: list[str] = field(default_factory=list)
    corrupt: list[str] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)
    states: dict[str, int] = field(default_factory=dict)
    removed: list[str] = field(default_factory=list)
    linked: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.missing or self.corrupt or self.orphans)


def _open_blocking(conn: sqlite3.Connection, dataset_id: int, asset_sha: str) -> bool:
    row = conn.execute(
        "SELECT COUNT(*) FROM review_items r WHERE r.dataset_id = ? AND r.status = 'open' "
        "AND r.blocking = 1 AND (json_extract(r.evidence, '$.asset') = ? OR ("
        "json_extract(r.evidence, '$.variant_id') IS NOT NULL AND EXISTS ("
        "SELECT 1 FROM observations o JOIN regions g ON g.id = o.region_id "
        "JOIN assets a ON a.id = g.asset_id WHERE o.variant_id = "
        "json_extract(r.evidence, '$.variant_id') AND a.sha256 = ?)))",
        (dataset_id, asset_sha, asset_sha),
    ).fetchone()
    return bool(row and row[0])


def _state(conn: sqlite3.Connection, dataset_id: int, asset_sha: str) -> tuple[str, str]:
    row = conn.execute(
        "SELECT state FROM jobs WHERE dataset_id = ? AND stage = 'discover' "
        "AND json_extract(payload, '$.asset_sha256') = ? AND state <> 'superseded' "
        "ORDER BY id DESC LIMIT 1",
        (dataset_id, asset_sha),
    ).fetchone()
    if row is None or row[0] in ("pending", "retryable", "leased", "awaiting_external"):
        return "pending", asset_sha
    if row[0] in ("failed", "needs_review", "blocked_budget"):
        return "review", asset_sha
    return ("review" if _open_blocking(conn, dataset_id, asset_sha) else "processed"), asset_sha


def _expected(conn: sqlite3.Connection, dataset_id: int) -> dict[str, tuple[Path, str]]:
    rows = conn.execute(
        "SELECT DISTINCT a.sha256, a.extension, a.path, d.name FROM assets a "
        "JOIN source_files s ON s.asset_id = a.id JOIN datasets d ON d.id = s.dataset_id "
        "WHERE s.dataset_id = ? AND s.role = 'dataset'",
        (dataset_id,),
    ).fetchall()
    expected: dict[str, tuple[Path, str]] = {}
    for row in rows:
        state, _ = _state(conn, dataset_id, str(row[0]))
        name = f"{row[3]}/{row[0]}{row[1]}"
        expected[f"{state}/{name}"] = (Path(str(row[2])), str(row[0]))
    return expected


def _clear_derived(workspace: Path, expected: set[str], dry_run: bool) -> list[str]:
    removed: list[str] = []
    for name, folder in derived_dirs(workspace).items():
        if not folder.exists():
            continue
        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue
            relative = f"{name}/{path.relative_to(folder).as_posix()}"
            if relative in expected:
                continue
            removed.append(relative)
            if not dry_run:
                path.chmod(0o666)
                path.unlink()
        if not dry_run:
            for path in sorted(folder.rglob("*"), reverse=True):
                if path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
    return removed


def reconcile(
    conn: sqlite3.Connection,
    workspace: Path,
    *,
    dataset: str | None = None,
    dry_run: bool = False,
) -> ReconcileReport:
    if dataset is None:
        datasets = [str(row[0]) for row in conn.execute("SELECT name FROM datasets ORDER BY name")]
    else:
        datasets = [dataset]
    report = ReconcileReport()
    expected: dict[str, tuple[Path, str]] = {}
    keep: dict[str, tuple[Path, str]] = {}
    for name in datasets:
        row = conn.execute("SELECT id FROM datasets WHERE name = ?", (name,)).fetchone()
        if row is None:
            continue
        expected.update(_expected(conn, int(row[0])))
    for row in conn.execute("SELECT id FROM datasets").fetchall():
        keep.update(_expected(conn, int(row[0])))
    referenced = {str(relative).replace("\\", "/") for relative, _ in keep.values()}
    assets = conn.execute("SELECT sha256, path FROM assets ORDER BY sha256").fetchall()
    referenced |= {str(a["path"]).replace("\\", "/") for a in assets}  # incl. reference images
    report.assets = len(assets)
    for asset in assets:
        path = workspace / str(asset["path"])
        if not path.is_file():
            report.missing.append(str(asset["sha256"]))
        elif sha256(path) != asset["sha256"]:
            report.corrupt.append(str(asset["sha256"]))
        elif str(asset["path"]) not in referenced:
            # still referenced by the store; an orphan check is about files, not assets
            pass
    root = sources_dir(workspace)
    if root.exists():
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(workspace).as_posix()
            if relative not in referenced:
                report.orphans.append(relative)
    for name in expected:
        report.states[name.split("/", 1)[0]] = report.states.get(name.split("/", 1)[0], 0) + 1
    report.removed = _clear_derived(workspace, set(keep), dry_run)
    for name, (source, digest) in sorted(expected.items()):
        state, relative = name.split("/", 1)
        target = derived_dirs(workspace)[state] / relative
        report.linked.append(f"{state}/{relative}")
        if dry_run:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and sha256(target) == digest:
            continue
        target.unlink(missing_ok=True)
        try:
            os.link(workspace / source, target)
        except OSError:
            shutil.copy2(workspace / source, target)
            target.chmod(0o444)
    return report


def describe(report: ReconcileReport) -> str:
    states = json.dumps(report.states, sort_keys=True)
    return (
        f"assets={report.assets} states={states} missing={len(report.missing)} "
        f"corrupt={len(report.corrupt)} orphans={len(report.orphans)} "
        f"removed={len(report.removed)} linked={len(report.linked)}"
    )
