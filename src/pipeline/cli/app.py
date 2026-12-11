import importlib.util
import json
import os
import platform
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from pipeline.contracts.ports import Stage
from pipeline.core.engine import Engine, LockHeld
from pipeline.core.runner import run as run_jobs
from pipeline.stages import registry
from pipeline.stages.selftest import SelfTestStage
from pipeline.storage.db import connect, migrate, migrations, schema_version

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Product Intelligence Pipeline")
template_app = typer.Typer(no_args_is_help=True, help="CSV templates (Phase 02)")
app.add_typer(template_app, name="template")
console = Console()

WORKSPACE_DIRS = (
    "sources",
    "pending",
    "processed",
    "review",
    "templates",
    "artifacts",
    "exports",
    "state",
    "cache",
    "logs",
)

Dataset = Annotated[str, typer.Option("--dataset", "-d", help="Dataset profile name")]
Limit = Annotated[int | None, typer.Option("--limit", min=1, help="Maximum attempts")]
DryRun = Annotated[bool, typer.Option("--dry-run", help="Show what would run; write nothing")]
AsJson = Annotated[bool, typer.Option("--json", help="Machine-readable output")]
Phase = Annotated[int | None, typer.Option("--phase", min=0, max=6, help="Only this phase")]
Budget = Annotated[float | None, typer.Option("--budget", help="Provider budget (from Phase 01)")]


def workspace() -> Path:
    return Path(os.environ.get("PIPELINE_WORKSPACE") or "workspace")


def db_path() -> Path:
    return workspace() / "state" / "pipeline.db"


def open_engine(*, readonly: bool = False) -> Engine:
    if not db_path().exists():
        console.print("No database. Run [bold]pipeline init[/bold] first.")
        raise typer.Exit(1)
    return Engine(connect(db_path(), readonly=readonly))


def stages_for(phase: int | None) -> dict[str, Stage]:
    stages = {n: s for n, s in registry().items() if phase is None or s.phase == phase}
    if not stages:
        console.print(f"Nothing to run: Phase {phase} is not implemented yet.")
        raise typer.Exit(2)
    return stages


def require_dataset(engine: Engine, name: str) -> int:
    dataset_id = engine.dataset_id(name)
    if dataset_id is None:
        console.print(f"Unknown dataset: {name}")
        raise typer.Exit(1)
    return dataset_id


@app.command()
def init() -> None:
    """Create the workspace and apply database migrations. Safe to repeat."""
    for name in WORKSPACE_DIRS:
        (workspace() / name).mkdir(parents=True, exist_ok=True)
    conn = connect(db_path())
    applied = migrate(conn)
    console.print(f"Workspace: {workspace().resolve()}", soft_wrap=True)
    console.print(f"Schema v{schema_version(conn)}; applied now: {', '.join(applied) or 'nothing'}")


@app.command()
def doctor(as_json: AsJson = False) -> None:
    """Check the environment. Never reads or prints secrets."""
    latest = migrations()[-1][0]
    current = None
    if db_path().exists():
        try:
            current = schema_version(connect(db_path(), readonly=True))
        except sqlite3.Error:
            current = None
    checks: list[tuple[str, bool, bool, str]] = [  # name, ok, required, detail
        ("python", sys.version_info >= (3, 12), True, platform.python_version()),
        ("sqlite", sqlite3.sqlite_version_info >= (3, 35), True, sqlite3.sqlite_version),
        ("database", current == latest, True, f"schema {current}, expected {latest}"),
        ("git", shutil.which("git") is not None, False, "development"),
        ("uv", shutil.which("uv") is not None, False, "development"),
    ]
    for module in ("rapidocr", "zxingcpp", "httpx"):
        found = importlib.util.find_spec(module) is not None
        checks.append((module, found, False, "needed from Phase 01"))
    if as_json:
        keys = ("name", "ok", "required", "detail")
        typer.echo(json.dumps([dict(zip(keys, c, strict=True)) for c in checks]))
    else:
        table = Table("check", "status", "detail")
        for name, ok, required, detail in checks:
            table.add_row(name, "ok" if ok else ("FAIL" if required else "missing"), detail)
        console.print(table)
    if any(required and not ok for _, ok, required, _ in checks):
        raise typer.Exit(1)


@app.command()
def status(
    dataset: Annotated[str | None, typer.Option("--dataset", "-d")] = None,
    phase: Phase = None,
    as_json: AsJson = False,
) -> None:
    """Job counts by dataset, stage and state. Read-only."""
    rows = open_engine(readonly=True).counts(dataset)
    if phase is not None:
        names = {n for n, s in registry().items() if s.phase == phase}
        rows = [r for r in rows if r[1] in names]
    if as_json:
        keys = ("dataset", "stage", "state", "count")
        typer.echo(json.dumps([dict(zip(keys, r, strict=True)) for r in rows]))
    elif not rows:
        console.print("No jobs.")
    else:
        table = Table("dataset", "stage", "state", "count")
        for r in rows:
            table.add_row(*map(str, r))
        console.print(table)


def _execute(
    dataset: str, limit: int | None, dry_run: bool, phase: int | None, budget: float | None
) -> None:
    if budget is not None:
        console.print("'--budget' is not implemented yet: planned for Phase 01.")
        raise typer.Exit(2)
    stages = stages_for(phase)
    engine = open_engine(readonly=dry_run)
    dataset_id = require_dataset(engine, dataset)
    if dry_run:
        ready = engine.claimable(dataset_id, tuple(stages))[:limit]
        console.print(f"Dry run: {len(ready)} job(s) ready. Nothing written.")
        return
    try:
        report = run_jobs(
            engine,
            dataset_id,
            stages,
            limit=limit,
            on_progress=lambda job, stage, outcome: console.print(
                f"job {job} {stage}: {outcome}", markup=False
            ),
        )
    except LockHeld as exc:
        console.print(
            f"Dataset is locked by {exc}. If that process is dead: "
            f"pipeline resume -d {dataset} --force-unlock"
        )
        raise typer.Exit(3) from exc
    console.print(
        f"succeeded={report.succeeded} errors={report.errors} discarded={report.discarded}"
    )
    if report.errors:
        raise typer.Exit(1)


@app.command()
def run(
    dataset: Dataset = "selftest",
    selftest: Annotated[int, typer.Option(help="Enqueue N synthetic jobs first", min=0)] = 0,
    delay: Annotated[float, typer.Option(help="Seconds each synthetic job sleeps", min=0)] = 0.0,
    limit: Limit = None,
    dry_run: DryRun = False,
    phase: Phase = None,
    budget: Budget = None,
) -> None:
    """Run ready jobs."""
    if selftest and dry_run:
        console.print(f"Dry run: would enqueue up to {selftest} synthetic job(s). Nothing written.")
        return
    if selftest and budget is None:
        stages_for(phase)  # reject before writing
        engine = open_engine()
        dataset_id = engine.ensure_dataset(dataset)
        stage = SelfTestStage()
        for number in range(selftest):
            engine.enqueue(dataset_id, stage.spec(number, delay))
    _execute(dataset, limit, dry_run, phase, budget)


@app.command()
def resume(
    dataset: Dataset = "selftest",
    limit: Limit = None,
    dry_run: DryRun = False,
    force_unlock: Annotated[
        bool, typer.Option("--force-unlock", help="Take over from a runner you know is dead")
    ] = False,
    phase: Phase = None,
    budget: Budget = None,
) -> None:
    """Continue interrupted work."""
    if force_unlock and not dry_run:
        engine = open_engine()
        owner = engine.force_unlock(require_dataset(engine, dataset))
        if owner:
            console.print(f"Released lock and leases of {owner}")
    _execute(dataset, limit, dry_run, phase, budget)


@app.command()
def retry(
    dataset: Dataset = "selftest",
    job: Annotated[list[int] | None, typer.Option(help="Job id; repeatable")] = None,
    dry_run: DryRun = False,
) -> None:
    """Requeue failed or needs-review jobs."""
    engine = open_engine(readonly=dry_run)
    dataset_id = require_dataset(engine, dataset)
    if dry_run:
        ready = [r[3] for r in engine.counts(dataset) if r[2] in ("failed", "needs_review")]
        console.print(f"Dry run: {sum(ready)} job(s) eligible. Nothing written.")
        return
    count = engine.retry(dataset_id, job or ())
    console.print(f"Requeued {count} job(s)")


def _planned(target: typer.Typer, name: str, phase: str) -> None:
    def command() -> None:
        console.print(f"'{name}' is not implemented yet: planned for Phase {phase}.")
        raise typer.Exit(2)

    target.command(
        name,
        help=f"Planned for Phase {phase}",
        context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
    )(command)


for _name, _phase in (
    ("ingest", "01"),
    ("review", "01"),
    ("submit", "01"),
    ("backup", "01"),
    ("restore", "01"),
    ("reconcile", "01"),
    ("validate", "04"),
    ("export", "05"),
):
    _planned(app, _name, _phase)
_planned(template_app, "inspect", "02")
_planned(template_app, "register", "02")


def main() -> None:
    app()
