from pathlib import Path

import migrate_sources as migrate
import pytest

JPEG = b"\xff\xd8\xff\xe0synthetic"


def make_source(root: Path) -> Path:
    source = root / "orig"
    (source / "Single").mkdir(parents=True)
    (source / "multiple").mkdir()
    (source / "Single" / "a.jfif").write_bytes(JPEG + b"1")
    (source / "multiple" / "copy of a.jpeg").write_bytes(JPEG + b"1")
    (source / "multiple" / "b.jpeg").write_bytes(JPEG + b"2")
    (source / "notes.txt").write_text("not an image")
    return source


def snapshot(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def run(source: Path, workspace: Path, *flags: str) -> int:
    return migrate.main(
        ["--source", str(source), "--dataset", "d", "--workspace", str(workspace), *flags]
    )


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    source, workspace = make_source(tmp_path), tmp_path / "ws"
    assert run(source, workspace) == 0
    assert not workspace.exists()


def test_apply_dedupes_keeps_paths_and_is_repeatable(tmp_path: Path) -> None:
    source, workspace = make_source(tmp_path), tmp_path / "ws"
    before = snapshot(source)
    assert run(source, workspace, "--apply") == 0
    assert run(source, workspace, "--apply") == 0
    manifest = migrate.read_manifest(workspace, "d")
    assert manifest is not None and manifest["status"] == "verified"
    assert len(manifest["entries"]) == 3
    assert len(list((workspace / "sources").rglob("*.jpg"))) == 2
    assert snapshot(source) == before


def test_rollback_removes_only_matching_copies(tmp_path: Path) -> None:
    source, workspace = make_source(tmp_path), tmp_path / "ws"
    before = snapshot(source)
    run(source, workspace, "--apply")
    altered = sorted((workspace / "sources").rglob("*.jpg"))[0]
    altered.chmod(0o600)
    altered.write_bytes(b"changed by someone")
    removed, kept = migrate.rollback(workspace, "d")
    assert removed == 1 and kept == [str(altered.resolve())]
    assert snapshot(source) == before


def test_source_inside_workspace_is_refused(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    assert run(source, source / "ws", "--apply") == 1
    assert not (source / "ws").exists()


def test_tampered_manifest_cannot_delete_outside_the_store(tmp_path: Path) -> None:
    source, workspace = make_source(tmp_path), tmp_path / "ws"
    run(source, workspace, "--apply")
    path = migrate.manifest_path(workspace, "d")
    text = path.read_text(encoding="utf-8").replace('"sources/d/', '"../orig/')
    path.write_text(text, encoding="utf-8")
    assert migrate.main(["--rollback", "--dataset", "d", "--workspace", str(workspace)]) == 1


def test_rollback_keeps_copies_another_dataset_uses(tmp_path: Path) -> None:
    source, workspace = make_source(tmp_path), tmp_path / "ws"
    reference = tmp_path / "ref.jpg"
    reference.write_bytes(JPEG + b"ref")
    for name in ("one", "two"):
        flags = ["--source", str(source), "--reference", str(reference), "--apply"]
        assert migrate.main([*flags, "--dataset", name, "--workspace", str(workspace)]) == 0
    migrate.rollback(workspace, "one")
    assert len(list((workspace / "sources" / "_reference").rglob("*.jpg"))) == 1
    assert len(list((workspace / "sources" / "two").rglob("*.jpg"))) == 2
    migrate.rollback(workspace, "two")
    assert not list((workspace / "sources").rglob("*.jpg"))


@pytest.mark.parametrize("name", ["../../x", "_reference", "a/b", "", "Upper"])
def test_unsafe_dataset_name_writes_nothing(tmp_path: Path, name: str) -> None:
    source = make_source(tmp_path)
    before = snapshot(tmp_path)
    flags = ["--source", str(source), "--dataset", name, "--workspace", str(tmp_path / "ws")]
    assert migrate.main([*flags, "--apply"]) == 1
    assert snapshot(tmp_path) == before
