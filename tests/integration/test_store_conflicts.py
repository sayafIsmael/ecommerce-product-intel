"""`enrich export` compares with the store and with earlier suppliers before it writes anything."""

import csv
from pathlib import Path

from conftest import Dataset
from test_cli_flow import cli
from test_enrich import PriceFetcher
from test_urls import GOOD, seed

from pipeline.core.enrich import enrich_pending
from pipeline.core.urls import verify_pending

HEAD = "handle,name,brand,sku,barcode\n"
OTHER = HEAD + "lux-bar,Lux Bar,Lux,PI-0001,\n"
SAME = HEAD + "elvive-extraordinary-oil-shampoo,Extraordinary Oil Shampoo,Elvive,PI-0001,\n"


def read(ds: Dataset, name: str) -> list[dict[str, str]]:
    path = ds.workspace / "exports" / name
    return list(csv.DictReader(path.open(encoding="utf-8-sig", newline="")))


def test_export_needs_the_store_file_and_holds_what_the_store_has(
    dataset: Dataset, tmp_path: Path
) -> None:
    seed(dataset, [GOOD])
    verify_pending(dataset.conn, PriceFetcher(), dataset.dataset_id)
    enrich_pending(dataset.conn, PriceFetcher(), dataset.dataset_id)
    store = tmp_path / "store.csv"
    export = ("enrich", "export", "-d", "d1", "--force")

    code, text = cli(*export)
    assert code == 2 and "--store-export" in text
    assert not (dataset.workspace / "exports" / "enriched_products.csv").exists()

    store.write_text(OTHER, encoding="utf-8")
    assert cli(*export, "--store-export", str(store))[0] == 0
    (row,) = read(dataset, "enriched_products.csv")
    assert row["sku"] == "PI-1001" and row["operation"] == "create"

    store.write_text(SAME, encoding="utf-8")
    code, text = cli(*export, "--store-export", str(store))
    assert code == 0 and "already in store: 1" in text
    assert read(dataset, "enriched_products.csv") == []
    assert read(dataset, "enriched_products_held_back.csv")[0]["operation"] == "skip"
    (report,) = read(dataset, "enrichment_report.csv")
    assert report["reasons"] == "already_in_store:same_handle:PI-0001"

    released = ("--release", "elvive-extraordinary-oil-shampoo")
    assert cli(*export, "--store-export", str(store), *released)[0] == 0
    (row,) = read(dataset, "enriched_products.csv")
    assert row["handle"] == "elvive-extraordinary-oil-shampoo-pi-1001"


def test_a_later_supplier_does_not_repeat_an_earlier_one(dataset: Dataset, tmp_path: Path) -> None:
    seed(dataset, [GOOD])
    second = dataset.engine.ensure_dataset("d2")
    first, dataset.dataset_id = dataset.dataset_id, second
    dataset.conn.execute(
        "INSERT INTO source_files(dataset_id, asset_id, original_path, role, size, sha256, "
        "created_at) SELECT ?, asset_id, original_path, role, size, sha256, 0 FROM source_files "
        "WHERE dataset_id = ? AND role = 'dataset'",
        (second, first),
    )
    seed(dataset, [GOOD])
    for each in (first, second):
        verify_pending(dataset.conn, PriceFetcher(), each)
        enrich_pending(dataset.conn, PriceFetcher(), each)
    store = tmp_path / "store.csv"
    store.write_text(OTHER, encoding="utf-8")
    code, text = cli("enrich", "export", "-d", "d2", "--store-export", str(store), "--force")
    assert code == 0 and "already in d1: 1" in text
    assert read(dataset, "enriched_products.csv") == []
