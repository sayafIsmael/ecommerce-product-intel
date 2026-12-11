import csv
from pathlib import Path

import pytest
from conftest import Dataset
from test_discovery import build, output, price, prod, respond, variant

from pipeline.core.packets import submit
from pipeline.storage.db import connect, transaction
from pipeline.storage.export import COLUMNS, export_discoveries
from pipeline.storage.reconcile import reconcile
from pipeline.storage.reviews import add_review, list_reviews, resolve_review


def done(ds: Dataset, name: str, body: dict) -> None:
    (packet,) = build(ds, ds.sha(name)[:12])
    submit(ds.engine, ds.dataset_id, respond(packet, body))


def test_review_items_do_not_duplicate_and_keep_the_resolution_note(dataset: Dataset) -> None:
    with transaction(dataset.conn):
        first = add_review(
            dataset.conn, dataset.dataset_id, kind="k", reason="r", evidence={"a": 1}
        )
        again = add_review(
            dataset.conn, dataset.dataset_id, kind="k", reason="r", evidence={"a": 1}
        )
    assert first is not None and again is None
    with transaction(dataset.conn):
        resolve_review(dataset.conn, first, "resolved", "checked by owner")
    assert first not in [r["id"] for r in list_reviews(dataset.conn, dataset.dataset_id)]
    kept = dataset.conn.execute(
        "SELECT evidence FROM review_items WHERE id = ?", (first,)
    ).fetchone()
    assert "checked by owner" in kept[0] and '"a": 1' in kept[0]
    with pytest.raises(ValueError):
        resolve_review(dataset.conn, first, "bogus", "")


def test_export_lists_every_variant_with_all_source_paths(dataset: Dataset, tmp_path: Path) -> None:
    done(
        dataset, "a.jpg", output(prod("Soap", variant("100g", prices=[price(15000, raw="150/-")])))
    )
    out = tmp_path / "exports" / "discovered_products.csv"
    report = export_discoveries(dataset.conn, dataset_id=dataset.dataset_id, out=out)
    assert report.rows == 1 and report.unresolved_urls == 1
    (row,) = list(csv.DictReader(out.open(encoding="utf-8-sig")))
    assert tuple(row) == COLUMNS
    assert (row["brand"], row["product_name"], row["size"]) == ("Acme", "Soap", "100g")
    assert (row["price_bdt"], row["price_raw"], row["price_status"]) == (
        "150.00",
        "150/-",
        "accepted",
    )
    assert row["exact_url"] == "" and row["url_status"] == "unresolved"
    assert sorted(Path(p).name for p in row["original_paths"].split("; ")) == [
        "a.jpg",
        "a_again.jpeg",
    ]
    assert row["source_images"] == dataset.sha("a.jpg")


def test_export_never_picks_between_conflicting_prices(dataset: Dataset, tmp_path: Path) -> None:
    done(dataset, "a.jpg", output(prod("Soap", variant("100g", prices=[price(15000)]))))
    done(dataset, "c.jpeg", output(prod("Soap", variant("100g", prices=[price(18000)]))))
    out = tmp_path / "x.csv"
    report = export_discoveries(dataset.conn, dataset_id=dataset.dataset_id, out=out)
    (row,) = list(csv.DictReader(out.open(encoding="utf-8-sig")))
    assert (row["price_bdt"], row["price_status"]) == (
        "",
        "conflict",
    ) and report.price_conflicts == 1


def test_export_neutralises_spreadsheet_formulas_and_refuses_to_overwrite(
    dataset: Dataset, tmp_path: Path
) -> None:
    done(dataset, "a.jpg", output(prod("=HYPERLINK(1)", variant("@x"))))
    out = tmp_path / "x.csv"
    export_discoveries(dataset.conn, dataset_id=dataset.dataset_id, out=out)
    (row,) = list(csv.DictReader(out.open(encoding="utf-8-sig")))
    assert row["product_name"] == "'=HYPERLINK(1)" and row["size"] == "'@x"
    with pytest.raises(FileExistsError):
        export_discoveries(dataset.conn, dataset_id=dataset.dataset_id, out=out)
    export_discoveries(dataset.conn, dataset_id=dataset.dataset_id, out=out, force=True)


def derived(ds: Dataset) -> dict[str, int]:
    out: dict[str, int] = {}
    for state in ("pending", "processed", "review"):
        out[state] = len([p for p in (ds.workspace / state).rglob("*") if p.is_file()])
    return out


def test_reconcile_builds_folders_from_database_state_and_repairs_them(dataset: Dataset) -> None:
    done(dataset, "a.jpg", output(prod("Soap")))
    with transaction(dataset.conn):  # a verified URL would close this; here the owner resolves it
        item = dataset.conn.execute(
            "SELECT id FROM review_items WHERE kind = 'url_unresolved'"
        ).fetchone()
        resolve_review(dataset.conn, item[0], "resolved", "url checked")
    done(
        dataset,
        "c.jpeg",
        output(
            prod("Soap", brand="Other"),
            regions=[{"x": 0, "y": 0, "width": 5, "height": 5, "role": "unreadable"}],
        ),
    )
    report = reconcile(dataset.conn, dataset.workspace)
    assert report.ok and report.assets == 5
    assert derived(dataset) == {"pending": 2, "processed": 1, "review": 1}
    stray = dataset.workspace / "processed" / "d1" / "stray.jpg"
    stray.write_bytes(b"x")  # an interrupted file operation
    for victim in (dataset.workspace / "pending").rglob("*.jpg"):
        victim.chmod(0o666)
        victim.unlink()
    reconcile(dataset.conn, dataset.workspace)
    assert not stray.exists() and derived(dataset) == {"pending": 2, "processed": 1, "review": 1}
    snapshot = sorted(p.as_posix() for p in dataset.workspace.rglob("*") if p.is_file())
    reconcile(dataset.conn, dataset.workspace)
    assert snapshot == sorted(p.as_posix() for p in dataset.workspace.rglob("*") if p.is_file())


def test_reconcile_reports_missing_corrupt_and_orphan_files(dataset: Dataset) -> None:
    files = sorted((dataset.workspace / "sources" / "d1").rglob("*.jpg"))
    files[0].chmod(0o666)
    files[0].unlink()
    files[1].chmod(0o666)
    files[1].write_bytes(b"bad")
    (dataset.workspace / "sources" / "d1" / "rogue.jpg").write_bytes(b"?")
    report = reconcile(
        connect(dataset.workspace / "state" / "pipeline.db", readonly=True),
        dataset.workspace,
        dry_run=True,
    )
    assert (len(report.missing), len(report.corrupt), len(report.orphans)) == (
        1,
        1,
        1,
    ) and not report.ok


def test_reconcile_dry_run_writes_nothing(dataset: Dataset) -> None:
    before = sorted(p.as_posix() for p in dataset.workspace.rglob("*"))
    reconcile(dataset.conn, dataset.workspace, dry_run=True)
    assert before == sorted(p.as_posix() for p in dataset.workspace.rglob("*"))
