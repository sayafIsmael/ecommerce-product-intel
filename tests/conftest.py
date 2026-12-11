import random
import sys
from pathlib import Path

import pytest
from PIL import Image

from pipeline.core.engine import Engine
from pipeline.storage.db import connect, migrate

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "state" / "pipeline.db"
    migrate(connect(path))
    return path


@pytest.fixture
def engine(db: Path, clock: Clock) -> Engine:
    return Engine(connect(db), clock)


def make_jpeg(
    path: Path, seed: int, *, quality: int = 90, size: tuple[int, int] = (64, 48)
) -> None:
    """Synthetic image: coarse random blocks, so different seeds differ in perceptual hash."""
    rng = random.Random(seed)
    small = Image.new("RGB", (8, 6))
    small.putdata([tuple(rng.randrange(256) for _ in range(3)) for _ in range(48)])
    path.parent.mkdir(parents=True, exist_ok=True)
    small.resize(size, Image.Resampling.NEAREST).save(path, "JPEG", quality=quality)


class Dataset:
    """A migrated and ingested synthetic dataset in a temporary workspace."""

    def __init__(self, workspace: Path, source: Path, engine: Engine, dataset_id: int) -> None:
        self.workspace, self.source, self.engine, self.dataset_id = (
            workspace,
            source,
            engine,
            dataset_id,
        )
        self.conn = engine.conn

    def sha(self, name: str) -> str:
        row = self.conn.execute(
            "SELECT a.sha256 FROM assets a JOIN source_files s ON s.asset_id = a.id "
            "WHERE s.original_path LIKE ?",
            (f"%{name}",),
        ).fetchone()
        return str(row[0])


@pytest.fixture
def dataset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Dataset:
    import migrate_sources

    from pipeline.stages.reading import enqueue_reading
    from pipeline.storage.ingest import ingest

    workspace, source = tmp_path / "ws", tmp_path / "orig"
    monkeypatch.setenv("PIPELINE_WORKSPACE", str(workspace))
    make_jpeg(source / "Single" / "a.jpg", 1)
    (source / "multiple").mkdir(parents=True)
    (source / "multiple" / "a_again.jpeg").write_bytes((source / "Single" / "a.jpg").read_bytes())
    make_jpeg(source / "multiple" / "b.jfif", 2)
    make_jpeg(source / "multiple" / "b_recompressed.jpeg", 2, quality=40)
    make_jpeg(source / "multiple" / "c.jpeg", 3)
    make_jpeg(tmp_path / "ref.jpg", 99)
    flags = ["--source", str(source), "--reference", str(tmp_path / "ref.jpg")]
    assert (
        migrate_sources.main([*flags, "--dataset", "d1", "--workspace", str(workspace), "--apply"])
        == 0
    )
    conn = connect(workspace / "state" / "pipeline.db")
    migrate(conn)
    engine = Engine(conn)
    ingest(conn, workspace, "d1")
    dataset_id = engine.ensure_dataset("d1")
    enqueue_reading(engine, dataset_id)
    return Dataset(workspace, source, engine, dataset_id)
