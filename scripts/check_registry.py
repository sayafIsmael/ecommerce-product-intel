"""Validate tasks/*.yaml: ids, dependencies, cycles, statuses and acceptance files."""

import sys
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
STATUSES = {"todo", "in_progress", "done", "blocked"}
REQUIRED = {"id", "title", "status", "depends_on", "acceptance", "docs"}


def load(folder: Path) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for path in sorted(folder.glob("*.yaml")):
        tasks.extend(yaml.safe_load(path.read_text(encoding="utf-8"))["tasks"])
    return tasks


def check(tasks: list[dict[str, Any]], root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    by_id: dict[str, dict[str, Any]] = {}
    for task in tasks:
        missing = REQUIRED - task.keys()
        if missing:
            errors.append(f"{task.get('id', '?')}: missing {sorted(missing)}")
            continue
        if task["id"] in by_id:
            errors.append(f"{task['id']}: duplicate id")
        by_id[task["id"]] = task
        if task["status"] not in STATUSES:
            errors.append(f"{task['id']}: unknown status {task['status']}")
    for task in by_id.values():
        for dep in task["depends_on"]:
            if dep not in by_id:
                errors.append(f"{task['id']}: unknown dependency {dep}")
            elif task["status"] == "done" and by_id[dep]["status"] != "done":
                errors.append(f"{task['id']}: done before {dep}")
        for doc in task["docs"]:
            if not (root / doc).exists():
                errors.append(f"{task['id']}: missing doc {doc}")
        for ref in task["acceptance"] if task["status"] == "done" else []:
            # prose criteria are allowed; anything that looks like a path must exist once done
            path, _, test = str(ref).partition("::")
            if " " in path:
                continue
            if not (root / path).exists():
                errors.append(f"{task['id']}: missing file {path}")
            elif test and f"def {test}(" not in (root / path).read_text(encoding="utf-8"):
                errors.append(f"{task['id']}: missing test {ref}")
    try:
        graph = {i: [d for d in t["depends_on"] if d in by_id] for i, t in by_id.items()}
        tuple(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        errors.append(f"dependency cycle: {exc.args[1]}")
    return errors


def main() -> int:
    errors = check(load(ROOT / "tasks"))
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
