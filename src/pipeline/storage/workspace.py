"""Workspace paths, atomic writes and a small run log. No database access here."""

import json
import os
import time
from pathlib import Path
from typing import Any


def workspace_dir() -> Path:
    return Path(os.environ.get("PIPELINE_WORKSPACE") or "workspace")


def db_path(workspace: Path | None = None) -> Path:
    return (workspace or workspace_dir()) / "state" / "pipeline.db"


def sources_dir(workspace: Path | None = None) -> Path:
    return (workspace or workspace_dir()) / "sources"


def migrations_dir(workspace: Path | None = None) -> Path:
    return (workspace or workspace_dir()) / "state" / "migrations"


def artifact_dir(workspace: Path | None = None) -> Path:
    return (workspace or workspace_dir()) / "artifacts"


def derived_dirs(workspace: Path | None = None) -> dict[str, Path]:
    root = workspace or workspace_dir()
    return {name: root / name for name in ("pending", "processed", "review")}


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def append_log(workspace: Path, message: str) -> None:
    """Append one line to workspace/logs/pipeline.log. Never called on a dry run."""
    folder = workspace / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
    with (folder / "pipeline.log").open("a", encoding="utf-8") as handle:
        handle.write(f"{stamp} {message}\n")
