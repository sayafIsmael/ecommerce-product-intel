"""Copy original images into the content-addressed store. Originals are only ever read.

Dry run by default. `--apply` copies and verifies; `--rollback` removes what was copied.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

Entry = dict[str, Any]


class MigrationError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def image_extension(path: Path) -> str | None:
    """Type from content, because extensions such as .jfif are unreliable."""
    with path.open("rb") as handle:
        head = handle.read(12)
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return None


def manifest_path(workspace: Path, dataset: str) -> Path:
    # same rule as WorkflowProfile.dataset; a leading '_' is reserved for shared folders
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", dataset):
        raise MigrationError(f"invalid dataset name: {dataset!r}")
    return workspace / "state" / "migrations" / f"{dataset}.json"


def build_plan(
    source: Path, references: list[Path], workspace: Path, dataset: str
) -> tuple[list[Entry], list[str]]:
    """(entries, skipped non-images)."""
    manifest_path(workspace, dataset)  # rejects an unsafe name before anything happens
    if not source.is_dir():
        raise MigrationError(f"source folder not found: {source}")
    if workspace.resolve().is_relative_to(source.resolve()) or source.resolve().is_relative_to(
        workspace.resolve()
    ):
        raise MigrationError("source and workspace must not contain each other")
    entries: list[Entry] = []
    skipped: list[str] = []
    candidates = [(p, "dataset") for p in sorted(source.rglob("*")) if p.is_file()]
    candidates += [(p, "reference") for p in references]
    for path, role in candidates:
        extension = image_extension(path)
        if extension is None:
            skipped.append(str(path.resolve()))
            continue
        digest = sha256(path)
        folder = dataset if role == "dataset" else "_reference"
        entries.append(
            {
                "original_path": str(path.resolve()),
                "role": role,
                "size": path.stat().st_size,
                "sha256": digest,
                "dest": f"sources/{folder}/{digest[:2]}/{digest}{extension}",
            }
        )
    return entries, skipped


def _destination(workspace: Path, relative: str) -> Path:
    path = (workspace / relative).resolve()
    if not path.is_relative_to((workspace / "sources").resolve()):
        raise MigrationError(f"manifest destination escapes the source store: {relative}")
    return path


def _write_json(path: Path, data: Entry) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def read_manifest(workspace: Path, dataset: str) -> Entry | None:
    path = manifest_path(workspace, dataset)
    if not path.exists():
        return None
    data: Entry = json.loads(path.read_text(encoding="utf-8"))
    return data


def apply(entries: list[Entry], workspace: Path, dataset: str) -> int:
    """Copy and verify. Returns the number of files newly copied. Safe to repeat."""
    previous = read_manifest(workspace, dataset)
    merged = {(e["original_path"], e["sha256"]): e for e in (previous or {}).get("entries", [])}
    merged.update({(e["original_path"], e["sha256"]): e for e in entries})
    manifest: Entry = {
        "schema_version": "1",
        "dataset": dataset,
        "updated_at": datetime.now(UTC).isoformat(),
        "status": "copying",
        "entries": list(merged.values()),
    }
    # written before copying, so an interrupted run can still be rolled back
    _write_json(manifest_path(workspace, dataset), manifest)
    copied = 0
    for entry in entries:
        target = _destination(workspace, entry["dest"])
        if target.exists():
            if sha256(target) != entry["sha256"]:
                raise MigrationError(f"stored copy is corrupt: {target}")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".partial")
        shutil.copyfile(entry["original_path"], partial)
        if sha256(partial) != entry["sha256"]:
            partial.unlink()
            raise MigrationError(f"copy does not match: {entry['original_path']}")
        os.replace(partial, target)
        target.chmod(stat.S_IREAD)
        copied += 1
    changed = [
        e["original_path"] for e in entries if sha256(Path(e["original_path"])) != e["sha256"]
    ]
    if changed:
        raise MigrationError(f"originals changed during migration: {changed}")
    manifest["status"] = "verified"
    _write_json(manifest_path(workspace, dataset), manifest)
    return copied


def rollback(workspace: Path, dataset: str) -> tuple[int, list[str]]:
    """Remove copies whose hash still matches. Returns (removed, files left in place)."""
    manifest = read_manifest(workspace, dataset)
    if manifest is None:
        raise MigrationError(f"no manifest for dataset {dataset}")
    shared: set[str] = set()  # copies another dataset's live manifest still lists
    own = manifest_path(workspace, dataset)
    for other in own.parent.glob("*.json"):
        if other == own:
            continue
        data = json.loads(other.read_text(encoding="utf-8"))
        if data["status"] != "rolled_back":
            shared.update(e["dest"] for e in data["entries"])
    removed = 0
    kept: list[str] = []
    for digest, dest in sorted({(e["sha256"], e["dest"]) for e in manifest["entries"]}):
        target = _destination(workspace, dest)
        target.with_suffix(".partial").unlink(missing_ok=True)
        if dest in shared:
            continue
        if not target.exists():
            continue
        if sha256(target) != digest:
            kept.append(str(target))
            continue
        target.chmod(stat.S_IWRITE | stat.S_IREAD)
        target.unlink()
        removed += 1
        if not any(target.parent.iterdir()):
            target.parent.rmdir()
    manifest["status"] = "rolled_back"
    _write_json(manifest_path(workspace, dataset), manifest)
    return removed, kept


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="folder with the original images")
    parser.add_argument("--reference", type=Path, action="append", default=[])
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--workspace", type=Path, default=Path("workspace"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--rollback", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.rollback:
            removed, kept = rollback(args.workspace, args.dataset)
            print(f"removed={removed} left_in_place={len(kept)}")
            return 1 if kept else 0
        if args.source is None:
            parser.error("--source is required unless --rollback is given")
        entries, skipped = build_plan(args.source, args.reference, args.workspace, args.dataset)
        dataset_files = [e for e in entries if e["role"] == "dataset"]
        print(
            f"dataset_files={len(dataset_files)} "
            f"unique={len({e['sha256'] for e in dataset_files})} "
            f"reference_files={len(entries) - len(dataset_files)} skipped={len(skipped)}"
        )
        for name in skipped:
            print(f"skipped (not an image): {name}")
        if not args.apply:
            print("dry run: nothing written")
            return 0
        copied = apply(entries, args.workspace, args.dataset)
        print(f"copied={copied}; copies and originals verified")
        return 0
    except (MigrationError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
