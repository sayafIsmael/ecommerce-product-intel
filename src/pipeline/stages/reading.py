"""Local reading stages. Results are cached by asset hash and stage version."""

import json
import sqlite3
import time

from pydantic import BaseModel

from pipeline.contracts.jobs import Job, JobSpec
from pipeline.contracts.ports import OcrLine
from pipeline.core.barcodes import BarcodeBackend, BarcodeError, ZxingBarcodes
from pipeline.core.ocr import OcrBackend, OcrError, RapidOcr
from pipeline.storage.workspace import workspace_dir


def _asset(conn: sqlite3.Connection, sha256: str) -> tuple[int, str]:
    row = conn.execute("SELECT id, path FROM assets WHERE sha256 = ?", (sha256,)).fetchone()
    if row is None:
        raise KeyError(f"unknown asset {sha256}")
    return int(row[0]), str(row[1])


class OcrOutput(BaseModel):
    asset_sha256: str
    engine: str
    available: bool
    lines: tuple[OcrLine, ...] = ()
    reason: str = ""

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


class BarcodeOutput(BaseModel):
    asset_sha256: str
    engine: str
    available: bool
    values: tuple[dict[str, object], ...] = ()


class OcrStage:
    name = "ocr"
    version = "1"
    phase = 1
    output_model: type[BaseModel] = OcrOutput

    def __init__(self, backend: OcrBackend | None = None) -> None:
        self.backend = backend or RapidOcr()

    def spec(self, asset_sha256: str, path: str) -> JobSpec:
        return JobSpec(
            stage=self.name,
            stage_version=self.version,
            input_hashes=(asset_sha256,),
            payload={"asset_sha256": asset_sha256, "path": path},
        )

    def execute(self, job: Job) -> BaseModel:
        sha = str(job.payload["asset_sha256"])
        path = workspace_dir() / str(job.payload["path"])
        if not self.backend.available():  # fail, so a later `retry` can run it; never cache a gap
            raise OcrError(f"{self.backend.name} is not installed; run `uv sync`")
        lines = self.backend.read(path.read_bytes(), path.suffix)
        return OcrOutput(
            asset_sha256=sha, engine=self.backend.name, available=True, lines=tuple(lines)
        )

    def commit(self, conn: sqlite3.Connection, job: Job, output: BaseModel) -> None:
        data = OcrOutput.model_validate(output.model_dump())
        asset_id, _ = _asset(conn, data.asset_sha256)
        now = time.time()
        conn.execute(
            "INSERT OR REPLACE INTO ocr_results(asset_id, stage_version, engine, text, lines, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                asset_id,
                self.version,
                data.engine,
                data.text,
                json.dumps([line.model_dump(mode="json") for line in data.lines]),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO budget_usage(dataset_id, kind, amount, at) VALUES (?, 'ocr_call', 1, ?)",
            (job.dataset_id, now),
        )


class BarcodeStage:
    name = "barcode"
    version = "1"
    phase = 1
    output_model: type[BaseModel] = BarcodeOutput

    def __init__(self, backend: BarcodeBackend | None = None) -> None:
        self.backend = backend or ZxingBarcodes()

    def spec(self, asset_sha256: str, path: str) -> JobSpec:
        return JobSpec(
            stage=self.name,
            stage_version=self.version,
            input_hashes=(asset_sha256,),
            payload={"asset_sha256": asset_sha256, "path": path},
        )

    def execute(self, job: Job) -> BaseModel:
        sha = str(job.payload["asset_sha256"])
        path = workspace_dir() / str(job.payload["path"])
        if not self.backend.available():
            raise BarcodeError(f"{self.backend.name} is not installed; run `uv sync`")
        return BarcodeOutput(
            asset_sha256=sha,
            engine=self.backend.name,
            available=True,
            values=tuple(self.backend.read(path)),
        )

    def commit(self, conn: sqlite3.Connection, job: Job, output: BaseModel) -> None:
        data = BarcodeOutput.model_validate(output.model_dump())
        asset_id, _ = _asset(conn, data.asset_sha256)
        now = time.time()
        conn.execute(
            "INSERT OR REPLACE INTO barcode_results(asset_id, stage_version, engine, "
            "barcode_values, "
            "created_at) VALUES (?, ?, ?, ?, ?)",
            (
                asset_id,
                self.version,
                data.engine,
                json.dumps(list(data.values), ensure_ascii=False),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO budget_usage(dataset_id, kind, amount, at) "
            "VALUES (?, 'barcode_call', 1, ?)",
            (job.dataset_id, now),
        )


class DiscoverStage:
    """External agent stage. Jobs are parked by `packets`, never executed by the run loop."""

    name = "discover"
    version = "1"
    phase = 1
    external = True
    output_model: type[BaseModel] = BaseModel

    def spec(self, asset_sha256: str) -> JobSpec:
        return JobSpec(
            stage=self.name,
            stage_version=self.version,
            input_hashes=(asset_sha256,),
            payload={"asset_sha256": asset_sha256},
            max_attempts=3,
        )

    def execute(self, job: Job) -> BaseModel:
        raise RuntimeError("discovery is agent-assisted: use `pipeline packets` and `submit`")

    def commit(self, conn: sqlite3.Connection, job: Job, output: BaseModel) -> None:
        raise RuntimeError("discovery results are committed by `pipeline submit`")


def asset_jobs(conn: sqlite3.Connection, dataset_id: int) -> list[tuple[str, str]]:
    rows = conn.execute(
        "SELECT DISTINCT a.sha256, a.path FROM assets a JOIN source_files s ON s.asset_id = a.id "
        "WHERE s.dataset_id = ? AND s.role = 'dataset' ORDER BY a.sha256",
        (dataset_id,),
    ).fetchall()
    return [(str(row[0]), str(row[1])) for row in rows]


def enqueue_reading(
    engine: object, dataset_id: int, *, clock: float | None = None
) -> dict[str, int]:
    """Enqueue OCR, barcode and discovery once per asset. Idempotent by job identity."""
    from pipeline.core.engine import Engine

    if not isinstance(engine, Engine):
        raise TypeError("engine must be an Engine")
    counts = {"ocr": 0, "barcode": 0, "discover": 0}
    ocr, barcode, discover = OcrStage(), BarcodeStage(), DiscoverStage()
    done_ocr = {
        int(row[0]) for row in engine.conn.execute("SELECT asset_id FROM ocr_results").fetchall()
    }
    for sha, path in asset_jobs(engine.conn, dataset_id):
        asset_id = int(
            engine.conn.execute("SELECT id FROM assets WHERE sha256 = ?", (sha,)).fetchone()[0]
        )
        if asset_id not in done_ocr:
            engine.enqueue(dataset_id, ocr.spec(sha, path))
            counts["ocr"] += 1
        engine.enqueue(dataset_id, barcode.spec(sha, path))
        engine.enqueue(dataset_id, discover.spec(sha))
        counts["barcode"] += 1
        counts["discover"] += 1
    return counts
