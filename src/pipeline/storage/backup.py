"""Backup and restore the database and source store.

The archive is a plain zip with a SHA-256 manifest. Restore verifies every hash before writing
anything, so a truncated or tampered archive cannot half-replace a workspace.
"""

import hashlib
import os
import shutil
import sqlite3
import stat
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from pipeline.storage.db import connect
from pipeline.storage.workspace import sources_dir

MANIFEST = "manifest.sha256"


class BackupError(RuntimeError):
    pass


@dataclass
class ArchiveReport:
    out: Path
    files: int
    bytes: int


@dataclass
class RestoreReport:
    archive: Path
    files: int
    bytes: int
    target: Path


def _sha(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _relative(workspace: Path, path: Path) -> str:
    return path.relative_to(workspace).as_posix()


def _safe_name(name: str) -> str:
    """Reject absolute, drive-qualified and parent-escaping archive members."""
    normalized = name.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    if not parts or PureWindowsPath(name).anchor or PurePosixPath(name).anchor:
        raise BackupError(f"archive entry is absolute: {name}")
    if ".." in parts or "." in parts:
        raise BackupError(f"archive entry escapes the workspace: {name}")
    return normalized


def _lock_holders(conn: sqlite3.Connection, now: float) -> list[str]:
    rows = conn.execute(
        "SELECT owner FROM run_locks WHERE expires_at > ? ORDER BY owner", (now,)
    ).fetchall()
    return [str(row[0]) for row in rows]


def create(
    workspace: Path,
    out: Path,
    *,
    clock: float | None = None,
    connection: sqlite3.Connection | None = None,
) -> ArchiveReport:
    db = workspace / "state" / "pipeline.db"
    if not db.exists():
        raise BackupError(f"database not found: {db}")
    destination = out.resolve()
    if destination.exists():
        raise BackupError(f"refusing to overwrite: {destination}")
    if destination.is_relative_to(sources_dir(workspace).resolve()):
        raise BackupError("refusing to write a backup inside the source store")
    now = clock or time.time()
    owned = connection is not None
    conn = connection or connect(db, readonly=True)
    try:
        holders = _lock_holders(conn, now)
    finally:
        if not owned:
            conn.close()
    if holders:
        raise BackupError(f"a run lock is live: {', '.join(holders)}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_zip = destination.with_name(destination.name + ".partial")
    temp_zip.unlink(missing_ok=True)
    entries: list[tuple[str, str]] = []
    total = 0
    try:
        with tempfile.TemporaryDirectory(prefix="pipeline-backup-") as tmp:
            snapshot = Path(tmp) / "pipeline.db"
            source = connect(db, readonly=True)
            target = sqlite3.connect(snapshot)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(snapshot, "state/pipeline.db")
                entries.append(("state/pipeline.db", _sha(snapshot)))
                total += snapshot.stat().st_size
                roots = [
                    (sources_dir(workspace), "sources"),
                    (workspace / "state" / "migrations", "state/migrations"),
                ]
                for root, prefix in roots:
                    if not root.exists():
                        continue
                    for path in sorted(root.rglob("*")):
                        if not path.is_file() or path.name.endswith(".partial"):
                            continue
                        name = f"{prefix}/{path.relative_to(root).as_posix()}"
                        archive.write(path, name)
                        entries.append((name, _sha(path)))
                        total += path.stat().st_size
                manifest = "".join(f"{digest}  {name}\n" for name, digest in entries)
                archive.writestr(MANIFEST, manifest)
        os.replace(temp_zip, destination)
    except BaseException:
        temp_zip.unlink(missing_ok=True)
        raise
    return ArchiveReport(out=destination, files=len(entries), bytes=total)


def verify(archive: Path) -> dict[str, str]:
    """Check structure and every hash. Returns the manifest map. Writes nothing."""
    if not archive.is_file():
        raise BackupError(f"archive not found: {archive}")
    try:
        with zipfile.ZipFile(archive) as zipped:
            names = zipped.namelist()
            if MANIFEST not in names:
                raise BackupError(f"archive has no {MANIFEST}")
            for info in zipped.infolist():
                _safe_name(info.filename)
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise BackupError(f"archive contains a symlink: {info.filename}")
            manifest: dict[str, str] = {}
            for line in zipped.read(MANIFEST).decode("utf-8").splitlines():
                digest, _, name = line.partition("  ")
                if len(digest) != 64 or not name:
                    raise BackupError(f"malformed manifest line: {line!r}")
                manifest[_safe_name(name)] = digest
            present = {name for name in names if name != MANIFEST}
            if present != set(manifest):
                missing = sorted(set(manifest) - present)
                extra = sorted(present - set(manifest))
                raise BackupError(f"archive contents do not match the manifest: {missing} {extra}")
            for name, digest in manifest.items():
                hasher = hashlib.sha256()
                with zipped.open(name) as handle:
                    for block in iter(lambda: handle.read(1024 * 1024), b""):
                        hasher.update(block)
                if hasher.hexdigest() != digest:
                    raise BackupError(f"hash mismatch: {name}")
            return manifest
    except zipfile.BadZipFile as exc:
        raise BackupError(f"not a valid zip archive: {archive}") from exc


def restore(
    archive: Path,
    workspace: Path,
    *,
    force: bool = False,
    dry_run: bool = False,
    clock: float | None = None,
) -> RestoreReport:
    manifest = verify(archive)
    target = workspace.resolve()
    existing = [p for p in target.rglob("*") if p.is_file()] if target.exists() else []
    if existing and not force:
        raise BackupError(f"target is not empty: {target} (use --force)")
    files = len(manifest)
    total = 0
    if dry_run:
        with zipfile.ZipFile(archive) as zipped:
            total = sum(zipped.getinfo(name).file_size for name in manifest)
        return RestoreReport(archive=archive, files=files, bytes=total, target=target)

    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="pipeline-restore-", dir=target.parent))
    try:
        with zipfile.ZipFile(archive) as zipped:
            for name in manifest:
                destination = staging / _safe_name(name)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with zipped.open(name) as source, destination.open("wb") as output:
                    shutil.copyfileobj(source, output)
                total += destination.stat().st_size
        (staging / "state").mkdir(parents=True, exist_ok=True)
        for item in sorted(staging.rglob("*")):
            if not item.is_file():
                continue
            relative = item.relative_to(staging)
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                destination.chmod(stat.S_IWRITE | stat.S_IREAD)  # read-only on Windows
            os.replace(item, destination)
            if relative.parts and relative.parts[0] == "sources":
                destination.chmod(stat.S_IREAD)
        for suffix in ("-wal", "-shm"):
            (target / "state" / f"pipeline.db{suffix}").unlink(missing_ok=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return RestoreReport(archive=archive, files=files, bytes=total, target=target)
