import sys
from pathlib import Path

import pytest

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
