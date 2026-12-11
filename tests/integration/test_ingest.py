from pathlib import Path

import pytest
from conftest import Dataset

from pipeline.contracts.ports import OcrLine
from pipeline.core.ocr import OcrError
from pipeline.core.runner import run
from pipeline.stages.reading import (
    BarcodeStage,
    OcrStage,
    asset_jobs,
    enqueue_reading,
)
from pipeline.storage.ingest import IngestError, ingest, near_duplicate_pairs


def count(ds: Dataset, table: str) -> int:
    return int(ds.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def test_repeated_image_is_one_asset_and_every_path_is_kept(dataset: Dataset) -> None:
    # 5 dataset files + 1 reference; a.jpg and a_again.jpeg are byte-identical
    assert count(dataset, "assets") == 5
    assert count(dataset, "source_files") == 6
    paths = dataset.conn.execute(
        "SELECT original_path FROM source_files WHERE asset_id = "
        "(SELECT id FROM assets WHERE sha256 = ?)",
        (dataset.sha("a.jpg"),),
    ).fetchall()
    assert sorted(Path(p[0]).name for p in paths) == ["a.jpg", "a_again.jpeg"]


def test_reingest_changes_nothing(dataset: Dataset) -> None:
    before = (
        count(dataset, "assets"),
        count(dataset, "source_files"),
        count(dataset, "review_items"),
    )
    report = ingest(dataset.conn, dataset.workspace, "d1")
    assert report.new_assets == 0 and report.new_sources == 0
    assert before == (
        count(dataset, "assets"),
        count(dataset, "source_files"),
        count(dataset, "review_items"),
    )
    jobs = count(dataset, "jobs")
    enqueue_reading(dataset.engine, dataset.dataset_id)
    assert count(dataset, "jobs") == jobs


def test_recompressed_copy_is_flagged_never_merged(dataset: Dataset) -> None:
    near = dataset.conn.execute(
        "SELECT * FROM review_items WHERE kind = 'near_duplicate'"
    ).fetchall()
    assert len(near) == 1 and near[0]["blocking"] == 0
    assert count(dataset, "duplicate_groups") == 1
    assert dataset.sha("b.jfif") != dataset.sha("b_recompressed.jpeg")  # both stay assets


def test_near_duplicate_distance_zero_counts() -> None:
    assert near_duplicate_pairs([("a", "00ff"), ("b", "00ff"), ("c", "ffff")]) == [("a", "b", 0)]


def test_reference_images_are_not_processed(dataset: Dataset) -> None:
    assert len(asset_jobs(dataset.conn, dataset.dataset_id)) == 4
    stages = {r[0] for r in dataset.conn.execute("SELECT DISTINCT stage FROM jobs")}
    assert stages == {"ocr", "barcode", "discover"}
    assert count(dataset, "jobs") == 12


def test_corrupt_stored_copy_aborts_the_whole_batch(dataset: Dataset, tmp_path: Path) -> None:
    store = next((dataset.workspace / "sources" / "d1").rglob("*.jpg"))
    store.chmod(0o600)
    store.write_bytes(b"corrupt")
    with pytest.raises(IngestError):
        ingest(dataset.conn, dataset.workspace, "d1")
    assert count(dataset, "assets") == 5


class FakeOcr:
    name = "fake-ocr"

    def __init__(self, ok: bool = True) -> None:
        self.ok = ok

    def available(self) -> bool:
        return self.ok

    def read(self, image: bytes, suffix: str = ".jpg") -> list[OcrLine]:
        return [OcrLine(text="Elvive 400ml", box=(1, 2, 30, 8), confidence=0.9)]


class FakeBarcodes:
    name = "fake-barcodes"

    def available(self) -> bool:
        return True

    def read(self, path: Path) -> list[dict[str, object]]:
        return [{"text": "4015000519977", "format": "EAN13", "box": None}]


def test_reading_stages_cache_results_by_asset(dataset: Dataset) -> None:
    stages = {"ocr": OcrStage(FakeOcr()), "barcode": BarcodeStage(FakeBarcodes())}
    report = run(dataset.engine, dataset.dataset_id, stages)
    assert (report.succeeded, report.errors) == (8, 0)
    assert count(dataset, "ocr_results") == 4 and count(dataset, "barcode_results") == 4
    assert count(dataset, "budget_usage") == 8
    again = run(dataset.engine, dataset.dataset_id, stages)
    assert again.succeeded == 0  # nothing is recomputed


def test_missing_ocr_engine_fails_the_job_instead_of_caching_a_gap(dataset: Dataset) -> None:
    report = run(dataset.engine, dataset.dataset_id, {"ocr": OcrStage(FakeOcr(ok=False))})
    assert report.errors > 0 and count(dataset, "ocr_results") == 0
    error = dataset.conn.execute(
        "SELECT last_error FROM jobs WHERE state = 'failed' AND stage = 'ocr'"
    ).fetchone()
    assert OcrError.__name__ in error[0]
    dataset.engine.retry(dataset.dataset_id)
    ok = run(dataset.engine, dataset.dataset_id, {"ocr": OcrStage(FakeOcr())})
    assert ok.succeeded == 4
