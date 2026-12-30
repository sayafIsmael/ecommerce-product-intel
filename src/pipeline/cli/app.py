import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import sqlite3
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

import typer
import yaml
from rich.console import Console
from rich.table import Table

from pipeline.contracts.ports import Stage
from pipeline.contracts.templates import MappingSpec, TemplateSpec, check_mapping
from pipeline.core.annotate import write_annotated, write_guide
from pipeline.core.conflicts import (
    Known,
    hold_conflicts,
    known_from_rows,
    read_store_export,
    taken_skus,
)
from pipeline.core.discover import candidates as sitemap_candidates
from pipeline.core.discover import load_folder as load_sitemap_folder
from pipeline.core.engine import Engine, LockHeld
from pipeline.core.enrich import enrich_pending
from pipeline.core.enrich import pending as pending_pages
from pipeline.core.images import check_images, make_probe
from pipeline.core.images import unchecked as unchecked_images
from pipeline.core.packets import build_packets
from pipeline.core.packets import submit as submit_packet
from pipeline.core.rows import (
    FIELDS,
    Policy,
    build_rows,
    check_rows,
    gather,
    write_csv,
    write_held,
    write_report,
)
from pipeline.core.runner import run as run_jobs
from pipeline.core.template import inspect_template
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
enrich_app = typer.Typer(no_args_is_help=True, help="Page facts and template export (Phase 02)")
app.add_typer(template_app, name="template")
app.add_typer(urls_app, name="urls")
app.add_typer(enrich_app, name="enrich")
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


@urls_app.command("discover")
def urls_discover(
    sitemaps: Annotated[Path, typer.Option("--sitemaps", help="Folder of downloaded *.xml")],
    dataset: Dataset = "supplier-01",
    per_variant: Annotated[int, typer.Option(min=1, max=5)] = 3,
    min_confidence: Annotated[float, typer.Option(min=0, max=1)] = 0.6,
    min_coverage: Annotated[float, typer.Option(min=0.3, max=1)] = 0.7,
    size_in_slug: Annotated[
        bool, typer.Option(help="Require the size in the page address (verify checks it anyway)")
    ] = True,
) -> None:
    """Propose Bangladeshi shop pages for variants that have no BDT price yet.

    Candidates still need `urls verify`; nothing is trusted because a slug looks right.
    """
    engine = open_engine()
    dataset_id = require_dataset(engine, dataset)
    index = load_sitemap_folder(sitemaps)
    rows = engine.conn.execute(
        "SELECT v.id, v.size, p.brand, p.name, COALESCE(MAX(o.confidence), 0) AS conf "
        "FROM variants v JOIN products p ON p.id = v.product_id "
        "LEFT JOIN observations o ON o.variant_id = v.id WHERE p.dataset_id = ? "
        "AND NOT EXISTS (SELECT 1 FROM page_facts f WHERE f.variant_id = v.id "
        "AND f.field = 'currency' AND f.value = 'BDT') GROUP BY v.id",
        (dataset_id,),
    ).fetchall()
    added = 0
    with transaction(engine.conn):
        for row in rows:
            if float(row["conf"]) < min_confidence:
                continue
            for url in sitemap_candidates(
                index,
                brand=str(row["brand"]),
                name=str(row["name"]),
                size=str(row["size"]),
                limit=per_variant,
                minimum=min_coverage,
                require_size=size_in_slug,
            ):
                add_candidate(engine.conn, variant_id=int(row["id"]), url=url, source="sitemap")
                added += 1
    console.print(f"{len(index)} product pages indexed; {added} candidate(s) proposed.")
    write_log(workspace(), f"urls discover dataset={dataset} proposed={added}")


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


def _load_yaml(path: Path) -> dict[str, object]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise typer.BadParameter(f"{path} is not a YAML mapping")
    return data


@template_app.command("inspect")
def template_inspect(
    blank: Annotated[Path, typer.Option("--blank", help="Blank template CSV")],
    dictionary: Annotated[Path, typer.Option("--dictionary", help="Field dictionary CSV")],
    template_id: Annotated[str, typer.Option("--id")] = "type1",
    version: Annotated[int, typer.Option(min=1)] = 1,
    out: Annotated[Path | None, typer.Option("--out")] = None,
) -> None:
    """Describe a template (headers, order, dialect, required columns) as a versioned spec."""
    spec = inspect_template(blank, dictionary, template_id=template_id, version=version)
    destination = out or Path("config") / "templates" / f"{template_id}.template.yaml"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        yaml.safe_dump(spec.model_dump(mode="json"), sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    required = ", ".join(c.name for c in spec.columns if c.required)
    console.print(f"{destination}: {len(spec.columns)} columns; required to create: {required}")


@template_app.command("register")
def template_register(
    template: Annotated[Path, typer.Option("--template")],
    mapping: Annotated[Path, typer.Option("--mapping")],
) -> None:
    """Accept a mapping only if every column is approved and every field is implemented."""
    spec = TemplateSpec.model_validate(_load_yaml(template))
    maps = MappingSpec.model_validate(_load_yaml(mapping))
    problems = check_mapping(spec, maps)
    problems += [
        f"{c.column}: unknown field {c.field}"
        for c in maps.columns
        if c.field and c.field not in FIELDS
    ]
    if problems:
        for problem in problems:
            console.print(problem, markup=False)
        raise typer.Exit(1)
    folder = workspace() / "state" / "registered"
    folder.mkdir(parents=True, exist_ok=True)
    record = {
        "template": str(template),
        "template_sha256": hashlib.sha256(template.read_bytes()).hexdigest(),
        "mapping": str(mapping),
        "mapping_sha256": hashlib.sha256(mapping.read_bytes()).hexdigest(),
        "template_version": spec.version,
        "mapping_version": maps.version,
    }
    (folder / f"{spec.template_id}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    write_log(
        workspace(), f"template register {spec.template_id} v{spec.version} mapping v{maps.version}"
    )
    console.print(f"registered {spec.template_id} v{spec.version} with mapping v{maps.version}")


@enrich_app.command("run")
def enrich_run(
    dataset: Dataset = "supplier-01",
    limit: Annotated[int, typer.Option(min=1)] = 20,
    delay: Annotated[float, typer.Option(help="Seconds between fetches per site", min=0)] = 2.0,
    include_suggested: Annotated[
        bool, typer.Option(help="Also read pages the verifier left in review")
    ] = True,
    similar_images: Annotated[
        bool, typer.Option(help="Also read same-product pages of another pack size, for photos")
    ] = True,
    dry_run: DryRun = False,
) -> None:
    """Read price, photos and codes from product pages. Resumable: done pages are skipped."""
    engine = open_engine(readonly=dry_run)
    dataset_id = require_dataset(engine, dataset)
    statuses = ("verified", "review") if include_suggested else ("verified",)
    if dry_run:
        rows = pending_pages(
            engine.conn, dataset_id, statuses=statuses, limit=limit, similar=similar_images
        )
        console.print(f"Dry run: {len(rows)} page(s) ready. Nothing fetched or written.")
        return
    counts = enrich_pending(
        engine.conn,
        UrllibFetcher(min_interval=delay),
        dataset_id,
        statuses=statuses,
        limit=limit,
        similar=similar_images,
        on_result=lambda url, text: console.print(f"{text} {url}", markup=False),
    )
    console.print(f"done={counts['done']} blocked={counts['blocked']} failed={counts['failed']}")
    write_log(workspace(), f"enrich run dataset={dataset} {counts}")


@enrich_app.command("price")
def enrich_price(
    variant: Annotated[int, typer.Option("--variant")],
    url: Annotated[str, typer.Option("--url", help="Listing where the price was seen")],
    amount: Annotated[str, typer.Option("--amount")],
    currency: Annotated[str, typer.Option("--currency")] = "BDT",
    note: Annotated[str, typer.Option()] = "",
    dataset: Dataset = "supplier-01",
) -> None:
    """Record a price read from a search result or listing that could not be fetched."""
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?", amount) or float(amount) <= 0:
        raise typer.BadParameter("amount must be a positive plain number")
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
        engine.conn.execute(
            "INSERT OR REPLACE INTO manual_prices(variant_id, url, amount, currency, note, "
            "created_at) VALUES (?,?,?,?,?,?)",
            (variant, url, amount, currency.upper(), note, time.time()),
        )
    console.print(
        f"variant {variant}: {amount} {currency.upper()} recorded from {url}", markup=False
    )


@enrich_app.command("images")
def enrich_images(
    limit: Annotated[int, typer.Option(min=1)] = 100,
    delay: Annotated[float, typer.Option(min=0)] = 0.5,
    dry_run: DryRun = False,
) -> None:
    """Ask each photo link for one byte and keep only those that answer as images."""
    engine = open_engine(readonly=dry_run)
    if dry_run:
        console.print(f"Dry run: {len(unchecked_images(engine.conn, limit))} link(s) to check.")
        return
    counts = check_images(engine.conn, make_probe(delay=delay), limit=limit)
    console.print(f"ok={counts['ok']} bad={counts['bad']}")
    write_log(workspace(), f"enrich images {counts}")


def _load_corrections(path: Path) -> dict[int, dict[str, str]]:
    if not path.exists():
        return {}
    data = _load_yaml(path).get("corrections", {})
    return {
        int(key): {k: str(v) for k, v in dict(value).items() if k in ("brand", "name", "only_if")}
        for key, value in dict(data).items()  # type: ignore[call-overload]
    }


def _sku_offset(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM settings WHERE key = 'sku_offset'").fetchone()
    return int(row[0]) if row else 0


def _load_reviewed(path: Path | None) -> dict[int, dict[str, Any]] | None:
    if path is None:
        return None
    entries = dict(_load_yaml(path).get("variants", {}))  # type: ignore[call-overload]
    return {int(k): dict(v) for k, v in entries.items()}


@enrich_app.command("export")
def enrich_export(
    dataset: Dataset = "supplier-01",
    store_export: Annotated[
        Path | None,
        typer.Option(help="Fresh product export of the store; products it already has are held"),
    ] = None,
    store_check: Annotated[
        bool, typer.Option(help="Refuse to export without comparing with the store")
    ] = True,
    release: Annotated[
        list[str] | None,
        typer.Option(help="Handle of a held product that a person judged to be different"),
    ] = None,
    categories_file: Annotated[Path, typer.Option("--categories")] = Path(
        "config/store_categories.yaml"
    ),
    template: Annotated[Path, typer.Option("--template")] = Path(
        "config/templates/type1.template.yaml"
    ),
    mapping: Annotated[Path, typer.Option("--mapping")] = Path(
        "config/mappings/type1.mapping.yaml"
    ),
    out_dir: Annotated[Path | None, typer.Option("--out-dir")] = None,
    photo_price_as: Annotated[
        str, typer.Option(help="What a supplier-photo price means: cost, retail or ignore")
    ] = "cost",
    include_suggested: Annotated[
        bool, typer.Option(help="Also use pages the verifier left in review")
    ] = True,
    fx_file: Annotated[Path, typer.Option("--fx")] = Path("config/fx_rates.yaml"),
    corrections_file: Annotated[Path, typer.Option("--corrections")] = Path(
        "config/corrections.yaml"
    ),
    estimate_foreign: Annotated[
        bool, typer.Option(help="Convert foreign page prices to an estimated BDT price")
    ] = True,
    release_doubtful: Annotated[
        bool, typer.Option(help="Keep low-confidence readings (owner approved), flagged in report")
    ] = True,
    sample: Annotated[int, typer.Option(min=0, help="Also write a sample of N products")] = 0,
    reviewed_file: Annotated[
        Path | None,
        typer.Option("--reviewed", help="Strict mode: only prices and photos checked here count"),
    ] = None,
    force: Annotated[bool, typer.Option(help="Overwrite earlier files")] = False,
) -> None:
    """Write enriched_products.csv (import-ready rows), the held-back rows, and a report."""
    if photo_price_as not in ("cost", "retail", "ignore"):
        raise typer.BadParameter("photo-price-as must be cost, retail or ignore")
    store: list[Known] = []
    if store_export is not None:
        try:
            store = read_store_export(store_export)
        except (OSError, ValueError) as exc:
            console.print(f"Store export: {exc}", markup=False)
            raise typer.Exit(1) from exc
        age = (time.time() - store_export.stat().st_mtime) / 3600
        console.print(f"Store export: {len(store)} variants, file is {age:.0f} hour(s) old")
    elif store_check:
        console.print(
            "Pass --store-export with a fresh product export of the store, so products it already "
            "has are not added twice. --no-store-check skips this."
        )
        raise typer.Exit(2)
    spec = TemplateSpec.model_validate(_load_yaml(template))
    maps = MappingSpec.model_validate(_load_yaml(mapping))
    problems = check_mapping(spec, maps)
    if problems:
        for problem in problems:
            console.print(problem, markup=False)
        raise typer.Exit(1)
    engine = open_engine(readonly=True)
    dataset_id = require_dataset(engine, dataset)
    fx_data = _load_yaml(fx_file) if estimate_foreign else {}
    rates = {str(k): Decimal(str(v)) for k, v in dict(fx_data.get("rates", {})).items()}  # type: ignore[call-overload]
    policy = Policy(
        photo_price_as=photo_price_as,  # type: ignore[arg-type]
        statuses=("verified", "review") if include_suggested else ("verified",),
        fx=rates,
        uplift=Decimal(str(fx_data.get("import_uplift", "1.15"))),
        release_doubtful=release_doubtful,
        corrections=_load_corrections(corrections_file),
        sku_offset=_sku_offset(engine.conn),
        reviewed=_load_reviewed(reviewed_file),
        category_map={
            str(k): str(v)
            for k, v in dict(_load_yaml(categories_file).get("categories", {})).items()  # type: ignore[call-overload]
        },
    )
    items = gather(engine.conn, dataset_id, policy)
    built = build_rows(items, spec, maps, policy)
    sources = [("store", store)]
    for other_id, name in engine.conn.execute(
        "SELECT id, name FROM datasets WHERE id < ? ORDER BY id", (dataset_id,)
    ).fetchall():
        earlier = build_rows(gather(engine.conn, int(other_id), policy), spec, maps, policy)
        sources.append((str(name), known_from_rows(earlier, str(name))))
    released = frozenset(release or ()) | {
        b.values["handle"] for b in built if b.report.get("release")
    }
    conflicts = hold_conflicts(built, sources, released)
    issues = check_rows(spec, built)
    issues += [
        f"product code {sku} is already used in the store" for sku in taken_skus(built, store)
    ]
    if issues:
        for issue in issues[:30]:
            console.print(issue, markup=False)
        console.print(f"{len(issues)} problem(s): nothing written.")
        raise typer.Exit(1)
    folder = out_dir or (workspace() / "exports")
    targets = [
        folder / name
        for name in (
            "enriched_products.csv",
            "enriched_products_held_back.csv",
            "enrichment_report.csv",
        )
    ]
    if not force and any(t.exists() for t in targets):
        console.print("An earlier export exists; use --force to overwrite.")
        raise typer.Exit(1)
    ready = [b for b in built if b.ready]
    held = [b for b in built if not b.ready]
    write_csv(spec, ready, targets[0])
    if policy.reviewed is None:
        write_csv(spec, held, targets[1])
    else:
        write_held(spec, held, targets[1])
    write_report(built, {i.variant_id: i.original_paths for i in items}, targets[2])
    tier_counts = write_annotated(spec, built, folder / "enriched_products_annotated.csv")
    write_guide(folder / "README_FOR_PEOPLE_AND_LLMS.md", tier_counts)
    if sample:
        step = max(1, len(ready) // sample)
        write_csv(spec, ready[::step][:sample], folder / "enriched_sample.csv")
    with_images = sum(1 for b in ready if b.values.get("image_urls"))
    for where, count in conflicts.items():
        console.print(f"held back, already in {where}: {count} product(s)", markup=False)
    console.print(f"ready={len(ready)} held_back={len(held)} with_images={with_images} -> {folder}")


def main() -> None:
    app()
