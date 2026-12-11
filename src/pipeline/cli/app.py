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
from pipeline.core.packets import build_packets
from pipeline.core.packets import submit as submit_packet
from pipeline.core.runner import run as run_jobs
from pipeline.core.urls import add_candidate, pending_candidates, verify_pending
from pipeline.core.web import UrllibFetcher
from pipeline.stages import registry, runnable
from pipeline.stages.reading import enqueue_reading
from pipeline.stages.selftest import SelfTestStage
from pipeline.storage.backup import BackupError
from pipeline.storage.backup import create as create_backup
from pipeline.storage.backup import restore as restore_backup
from pipeline.storage.db import connect, migrate, migrations, schema_version, transaction
from pipeline.storage.export import export_discoveries
from pipeline.storage.ingest import IngestError
from pipeline.storage.ingest import ingest as ingest_manifest
from pipeline.storage.reconcile import describe as describe_reconcile
from pipeline.storage.reconcile import reconcile as reconcile_store
from pipeline.storage.reviews import list_reviews, resolve_review
from pipeline.storage.workspace import append_log as write_log

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Product Intelligence Pipeline")
template_app = typer.Typer(no_args_is_help=True, help="CSV templates (Phase 02)")
urls_app = typer.Typer(no_args_is_help=True, help="Product detail URL candidates")
app.add_typer(template_app, name="template")
app.add_typer(urls_app, name="urls")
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
Budget = Annotated[
    float | None, typer.Option("--budget", help="Maximum provider/agent calls in this command")
]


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
    stages = runnable(phase)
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
        ("pillow", importlib.util.find_spec("PIL") is not None, True, "image metadata"),
        ("git", shutil.which("git") is not None, False, "development"),
        ("uv", shutil.which("uv") is not None, False, "development"),
    ]
    for module in ("rapidocr", "zxingcpp"):
        found = importlib.util.find_spec(module) is not None
        checks.append((module, found, False, "local reading (Phase 01)"))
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
    engine = open_engine(readonly=True)
    rows = engine.counts(dataset)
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
        calls = int(budget)
        if calls <= 0:
            console.print("Budget reached: no provider call was made. Nothing written.")
            return
        limit = calls if limit is None else min(limit, calls)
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
    write_log(
        workspace(),
        f"run dataset={dataset} succeeded={report.succeeded} "
        f"errors={report.errors} discarded={report.discarded}",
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
    """Run ready jobs. External agent stages are handled by `packets` and `submit`."""
    if selftest and dry_run:
        console.print(f"Dry run: would enqueue up to {selftest} synthetic job(s). Nothing written.")
        return
    if selftest:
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


@app.command()
def ingest(dataset: Dataset = "supplier-01", dry_run: DryRun = False) -> None:
    """Read the migration manifest into assets and source_files, then enqueue reading jobs."""
    engine = open_engine(readonly=dry_run)
    if dry_run:
        manifest = workspace() / "state" / "migrations" / f"{dataset}.json"
        if not manifest.exists():
            console.print(f"No migration manifest: {manifest}")
            raise typer.Exit(1)
        console.print(f"Dry run: would ingest {manifest}. Nothing written.")
        return
    try:
        report = ingest_manifest(engine.conn, workspace(), dataset)
    except IngestError as exc:
        console.print(f"Ingest failed: {exc}")
        raise typer.Exit(1) from exc
    dataset_id = require_dataset(engine, dataset)
    counts = enqueue_reading(engine, dataset_id)
    console.print(report.summary())
    console.print(
        f"enqueued ocr={counts['ocr']} barcode={counts['barcode']} discover={counts['discover']}"
    )
    write_log(workspace(), f"ingest dataset={dataset} {report.summary()}")


@app.command()
def packets(
    dataset: Dataset = "supplier-01",
    stage: Annotated[str, typer.Option(help="External stage")] = "discover",
    limit: Annotated[int, typer.Option(min=1, max=50)] = 8,
    out: Annotated[Path | None, typer.Option(help="Packet folder")] = None,
    asset: Annotated[
        list[str] | None,
        typer.Option(help="Only images whose SHA-256 starts with this; repeatable"),
    ] = None,
    lease_hours: Annotated[float, typer.Option(min=1)] = 168.0,
    budget: Budget = None,
) -> None:
    """Write agent packets for pending jobs and park those jobs. One image per packet."""
    if stage != "discover":
        console.print(f"No packet builder for stage {stage}.")
        raise typer.Exit(2)
    if budget is not None:
        limit = min(limit, max(0, int(budget)))
    if limit == 0:
        console.print("Budget reached: no packet was written.")
        return
    engine = open_engine()
    dataset_id = require_dataset(engine, dataset)
    built = build_packets(
        engine,
        workspace(),
        dataset,
        dataset_id,
        stage,
        out or (workspace() / "artifacts" / "packets"),
        limit=limit,
        lease_seconds=lease_hours * 3600,
        asset_prefixes=tuple(asset or ()),
    )
    if not built:
        console.print("No pending jobs for packets.")
        return
    for packet in built:
        console.print(f"{packet.packet_id}: {packet.path}", markup=False)
    write_log(workspace(), f"packets dataset={dataset} stage={stage} count={len(built)}")


@app.command()
def submit(
    response: Annotated[Path, typer.Argument(help="response.json written by the agent")],
    dataset: Dataset = "supplier-01",
) -> None:
    """Validate one agent response and commit it. Invalid responses change nothing."""
    engine = open_engine()
    dataset_id = require_dataset(engine, dataset)
    try:
        report = submit_packet(engine, dataset_id, response)
    except (ValueError, KeyError) as exc:
        console.print(str(exc))
        raise typer.Exit(1) from exc
    console.print(
        f"packet {report.packet_id}: committed={report.committed} reviews={report.reviews}"
    )
    write_log(
        workspace(),
        f"submit dataset={dataset} packet={report.packet_id} committed={report.committed}",
    )


@app.command()
def review(
    dataset: Dataset = "supplier-01",
    all_items: Annotated[bool, typer.Option("--all", help="Include resolved items")] = False,
    resolve: Annotated[int | None, typer.Option(help="Review id to resolve")] = None,
    dismiss: Annotated[int | None, typer.Option(help="Review id to dismiss")] = None,
    note: Annotated[str, typer.Option(help="Resolution note")] = "",
    as_json: AsJson = False,
) -> None:
    """List the review queue, or resolve/dismiss one item."""
    if resolve is not None or dismiss is not None:
        item_id = resolve if resolve is not None else dismiss
        status = "resolved" if resolve is not None else "dismissed"
        assert item_id is not None
        engine = open_engine()
        dataset_id = require_dataset(engine, dataset)
        found = engine.conn.execute(
            "SELECT dataset_id FROM review_items WHERE id = ?", (item_id,)
        ).fetchone()
        if found is None or int(found[0]) != dataset_id:
            console.print("Review item not found in this dataset.")
            raise typer.Exit(1)
        with transaction(engine.conn):
            resolve_review(engine.conn, item_id, status, note)
        console.print(f"review {item_id}: {status}")
        return
    engine = open_engine(readonly=True)
    dataset_id = require_dataset(engine, dataset)
    rows = list_reviews(engine.conn, dataset_id, None if all_items else "open")
    if as_json:
        typer.echo(
            json.dumps(
                [
                    {
                        "id": int(row["id"]),
                        "kind": row["kind"],
                        "blocking": bool(row["blocking"]),
                        "reason": row["reason"],
                        "status": row["status"],
                        "evidence": json.loads(row["evidence"]),
                    }
                    for row in rows
                ]
            )
        )
    elif not rows:
        console.print("Review queue is empty.")
    else:
        table = Table("id", "kind", "blocking", "status", "reason")
        for row in rows:
            table.add_row(
                str(row["id"]),
                str(row["kind"]),
                "yes" if row["blocking"] else "no",
                str(row["status"]),
                str(row["reason"]),
            )
        console.print(table)


@app.command()
def backup(
    out: Annotated[Path, typer.Option("--out", help="Destination .zip")],
    dry_run: DryRun = False,
) -> None:
    """Back up the database, source store and manifests with a SHA-256 list."""
    try:
        if dry_run:
            console.print(f"Dry run: would back up into {out}. Nothing written.")
            return
        report = create_backup(workspace(), out)
    except BackupError as exc:
        console.print(f"Backup failed: {exc}")
        raise typer.Exit(1) from exc
    console.print(f"backup {report.out}: files={report.files} bytes={report.bytes}")


@app.command()
def restore(
    archive: Annotated[Path, typer.Argument(help="Backup .zip")],
    force: Annotated[bool, typer.Option(help="Overwrite a non-empty workspace")] = False,
    dry_run: DryRun = False,
) -> None:
    """Verify every hash, then restore the workspace. Nothing is written on a dry run."""
    try:
        report = restore_backup(archive, workspace(), force=force, dry_run=dry_run)
    except BackupError as exc:
        console.print(f"Restore failed: {exc}")
        raise typer.Exit(1) from exc
    verb = "would restore" if dry_run else "restored"
    console.print(f"{verb} {report.files} file(s), {report.bytes} bytes into {report.target}")


@app.command()
def reconcile(
    dataset: Annotated[str | None, typer.Option("--dataset", "-d")] = None,
    dry_run: DryRun = False,
) -> None:
    """Report missing/corrupt/orphan files and rebuild pending/processed/review from the DB."""
    engine = open_engine(readonly=dry_run)
    if dataset is not None:
        require_dataset(engine, dataset)
    report = reconcile_store(engine.conn, workspace(), dataset=dataset, dry_run=dry_run)
    console.print(describe_reconcile(report))
    for name in report.missing:
        console.print(f"missing asset: {name}", markup=False)
    for name in report.corrupt:
        console.print(f"corrupt asset: {name}", markup=False)
    for name in report.orphans:
        console.print(f"orphan file: {name}", markup=False)
    if not dry_run:
        write_log(workspace(), f"reconcile {describe_reconcile(report)}")
    if not report.ok:
        raise typer.Exit(1)


@urls_app.command("add")
def urls_add(
    variant: Annotated[int, typer.Option("--variant", help="Variant id")],
    url: Annotated[str, typer.Option("--url")],
    dataset: Dataset = "supplier-01",
    source: Annotated[str, typer.Option(help="Where the candidate came from")] = "manual",
    note: Annotated[str, typer.Option()] = "",
) -> None:
    """Add a URL candidate. It is not used until `urls verify` accepts it."""
    engine = open_engine()
    dataset_id = require_dataset(engine, dataset)
    row = engine.conn.execute(
        "SELECT p.dataset_id FROM variants v JOIN products p ON p.id = v.product_id WHERE v.id = ?",
        (variant,),
    ).fetchone()
    if row is None or int(row[0]) != dataset_id:
        console.print("Unknown variant for this dataset.")
        raise typer.Exit(1)
    with transaction(engine.conn):
        candidate_id = add_candidate(
            engine.conn, variant_id=variant, url=url, source=source, note=note
        )
    console.print(f"candidate {candidate_id} added; run `pipeline urls verify`")


@urls_app.command("verify")
def urls_verify(
    dataset: Dataset = "supplier-01",
    limit: Annotated[int, typer.Option(min=1)] = 10,
    dry_run: DryRun = False,
    delay: Annotated[float, typer.Option(help="Seconds between fetches", min=0)] = 0.5,
    budget: Budget = None,
) -> None:
    """Fetch candidates and accept only exact product detail pages."""
    if budget is not None:
        limit = min(limit, max(0, int(budget)))
    if limit == 0:
        console.print("Budget reached: no URL was fetched.")
        return
    engine = open_engine(readonly=dry_run)
    dataset_id = require_dataset(engine, dataset)
    if dry_run:
        rows = pending_candidates(engine.conn, dataset_id, limit)
        console.print(f"Dry run: {len(rows)} candidate(s) ready. Nothing written.")
        return
    counts = verify_pending(
        engine.conn,
        UrllibFetcher(min_interval=delay),
        dataset_id,
        limit=limit,
        delay=delay,
        on_result=lambda url, verdict: console.print(
            f"{verdict.status} {verdict.verdict} {url}", markup=False
        ),
    )
    console.print(
        f"verified={counts['verified']} rejected={counts['rejected']} review={counts['review']}"
    )
    write_log(workspace(), f"urls verify dataset={dataset} {counts}")


@urls_app.command("list")
def urls_list(
    dataset: Dataset = "supplier-01",
    as_json: AsJson = False,
) -> None:
    """List URL candidates and their verdicts."""
    engine = open_engine(readonly=True)
    dataset_id = require_dataset(engine, dataset)
    rows = engine.conn.execute(
        "SELECT c.id, c.url, c.status, c.verdict, c.reason FROM url_candidates c "
        "JOIN variants v ON v.id = c.variant_id JOIN products p ON p.id = v.product_id "
        "WHERE p.dataset_id = ? ORDER BY c.id",
        (dataset_id,),
    ).fetchall()
    if as_json:
        typer.echo(json.dumps([dict(row) for row in rows]))
    else:
        table = Table("id", "status", "verdict", "url")
        for row in rows:
            table.add_row(str(row[0]), str(row[2]), str(row[3] or ""), str(row[1]))
        console.print(table)


@app.command("export")
def discovery_export(
    dataset: Dataset = "supplier-01",
    out: Annotated[Path | None, typer.Option("--out")] = None,
    force: Annotated[bool, typer.Option(help="Overwrite the export")] = False,
) -> None:
    """Write discovered_products.csv. Every value has a committed source row."""
    engine = open_engine(readonly=True)
    dataset_id = require_dataset(engine, dataset)
    destination = out or (workspace() / "exports" / "discovered_products.csv")
    try:
        report = export_discoveries(
            engine.conn, dataset_id=dataset_id, out=destination, force=force
        )
    except FileExistsError as exc:
        console.print(str(exc))
        raise typer.Exit(1) from exc
    console.print(
        f"{report.out}: rows={report.rows} unresolved_urls={report.unresolved_urls} "
        f"price_conflicts={report.price_conflicts} review_open={report.review_open}"
    )


def _planned(target: typer.Typer, name: str, phase: str) -> None:
    def command() -> None:
        console.print(f"'{name}' is not implemented yet: planned for Phase {phase}.")
        raise typer.Exit(2)

    target.command(
        name,
        help=f"Planned for Phase {phase}",
        context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
    )(command)


for _name, _phase in (("validate", "04"),):
    _planned(app, _name, _phase)
_planned(template_app, "inspect", "02")
_planned(template_app, "register", "02")


def main() -> None:
    app()
