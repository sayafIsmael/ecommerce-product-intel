import hashlib
import shutil
import sqlite3
import zipfile
from pathlib import Path

import pytest
from conftest import Dataset

from pipeline.storage.backup import BackupError, create, restore, verify
from pipeline.storage.db import connect


def tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.name.startswith("pipeline.db-")
    }


@pytest.fixture
def archive(dataset: Dataset, tmp_path: Path) -> Path:
    out = tmp_path / "backups" / "b.zip"
    create(dataset.workspace, out)
    return out


def test_round_trip_reproduces_rows_and_file_hashes(
    dataset: Dataset, archive: Path, tmp_path: Path
) -> None:
    target = tmp_path / "restored"
    report = restore(archive, target)
    assert report.files > 5
    original = tree(dataset.workspace)
    for name in ("sources", "state/migrations"):
        assert {k: v for k, v in tree(target).items() if k.startswith(name)} == {
            k: v for k, v in original.items() if k.startswith(name)
        }
    old = sqlite3.connect(dataset.workspace / "state" / "pipeline.db")
    new = connect(target / "state" / "pipeline.db")
    for table in ("assets", "source_files", "jobs", "review_items"):
        assert (
            new.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            == old.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        )
    stored = next((target / "sources").rglob("*.jpg"))
    assert not stored.stat().st_mode & 0o200  # still read-only


def test_a_tampered_archive_writes_nothing(archive: Path, tmp_path: Path) -> None:
    broken = tmp_path / "broken.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(broken, "w") as out:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename.startswith("sources/") and not data.startswith(b"x"):
                data = b"x" + data[1:]
            out.writestr(info.filename, data)
    with pytest.raises(BackupError, match="hash mismatch"):
        restore(broken, tmp_path / "target")
    assert not (tmp_path / "target").exists()


@pytest.mark.parametrize(
    "name", ["../evil.txt", "/abs/evil.txt", "C:/evil.txt", "a/../../evil.txt"]
)
def test_archive_entries_cannot_escape_the_workspace(tmp_path: Path, name: str) -> None:
    digest = hashlib.sha256(b"evil").hexdigest()
    path = tmp_path / "evil.zip"
    with zipfile.ZipFile(path, "w") as out:
        out.writestr(name, b"evil")
        out.writestr("manifest.sha256", f"{digest}  {name}\n")
    with pytest.raises(BackupError):
        verify(path)
    with pytest.raises(BackupError):
        restore(path, tmp_path / "target")
    assert not (tmp_path / "evil.txt").exists() and not (tmp_path / "target").exists()


def test_missing_or_extra_members_are_rejected(archive: Path, tmp_path: Path) -> None:
    extra = tmp_path / "extra.zip"
    shutil.copy(archive, extra)
    with zipfile.ZipFile(extra, "a") as z:
        z.writestr("sources/unlisted.jpg", b"x")
    with pytest.raises(BackupError, match="do not match"):
        verify(extra)


def test_never_overwrites_or_writes_into_the_source_store(dataset: Dataset, archive: Path) -> None:
    with pytest.raises(BackupError, match="overwrite"):
        create(dataset.workspace, archive)
    with pytest.raises(BackupError, match="source store"):
        create(dataset.workspace, dataset.workspace / "sources" / "x.zip")


def test_a_live_run_lock_blocks_backup(dataset: Dataset, tmp_path: Path) -> None:
    dataset.engine.acquire_lock(dataset.dataset_id, "runner", 3600)
    with pytest.raises(BackupError, match="run lock"):
        create(dataset.workspace, tmp_path / "locked.zip")
    assert not (tmp_path / "locked.zip").exists()


def test_restore_refuses_a_non_empty_target_unless_forced(archive: Path, tmp_path: Path) -> None:
    target = tmp_path / "target"
    restore(archive, target)
    with pytest.raises(BackupError, match="not empty"):
        restore(archive, target)
    restore(archive, target, force=True)


def test_restore_dry_run_writes_nothing(archive: Path, tmp_path: Path) -> None:
    report = restore(archive, tmp_path / "target", dry_run=True)
    assert report.files > 0 and not (tmp_path / "target").exists()
