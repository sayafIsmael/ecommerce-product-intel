import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from pipeline.contracts.jobs import JobSpec, JobState
from pipeline.core.engine import Engine, LeaseLost, LockHeld
from pipeline.core.runner import run
from pipeline.stages import registry
from pipeline.stages.selftest import SelfTestStage
from pipeline.storage.db import SchemaError, connect, migrate

STAGE = SelfTestStage()


def seed(engine: Engine, count: int = 1) -> tuple[int, list[int]]:
    dataset = engine.ensure_dataset("d")
    return dataset, [engine.enqueue(dataset, STAGE.spec(n)) for n in range(count)]


def test_migrate_is_repeatable_and_detects_edits(db: Path) -> None:
    conn = connect(db)
    assert migrate(conn) == []
    conn.execute("UPDATE schema_migrations SET checksum = 'edited'")
    with pytest.raises(SchemaError):
        migrate(conn)


def test_enqueue_is_idempotent(engine: Engine) -> None:
    dataset, first = seed(engine, 3)
    assert seed(engine, 3) == (dataset, first)


def test_dependencies_gate_claims_and_invalidation_cascades(engine: Engine) -> None:
    dataset, (up,) = seed(engine)
    down = engine.enqueue(dataset, STAGE.spec(2), depends_on=[up])
    assert engine.claimable(dataset) == [up]
    run(engine, dataset, registry())
    assert engine.job(down).state is JobState.SUCCEEDED
    assert engine.invalidate(up) == [up, down]
    assert engine.job(down).state is JobState.SUPERSEDED
    assert engine.enqueue(dataset, STAGE.spec(0)) != up


def test_stale_lease_is_recovered_and_old_owner_rejected(engine: Engine, clock) -> None:
    dataset, (job,) = seed(engine)
    assert engine.claim(dataset, "dead", 60) is not None
    assert engine.claim(dataset, "other", 60) is None
    clock.now += 61
    again = engine.claim(dataset, "other", 60)
    assert again is not None and again.attempt_count == 2
    with pytest.raises(LeaseLost):
        engine.complete(job, "dead", {"number": 0})


def test_retry_limit_then_manual_retry(engine: Engine) -> None:
    dataset = engine.ensure_dataset("d")
    job = engine.enqueue(dataset, JobSpec(stage="selftest", stage_version="1", max_attempts=2))
    report = run(engine, dataset, registry())  # payload has no 'number', so every attempt fails
    assert report.errors == 2
    assert engine.job(job).state is JobState.FAILED
    assert "KeyError" in (engine.job(job).last_error or "")
    assert engine.retry(dataset) == 1
    assert engine.job(job).state is JobState.PENDING


def test_failed_commit_rolls_back_with_the_job(engine: Engine) -> None:
    dataset, (job,) = seed(engine)
    engine.claim(dataset, "w", 60)

    def broken(conn) -> None:
        conn.execute("INSERT INTO datasets(name, created_at) VALUES ('partial', 0)")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        engine.complete(job, "w", {"number": 0}, broken)
    assert engine.job(job).state is JobState.LEASED
    assert engine.dataset_id("partial") is None


def test_run_lock_excludes_and_expires(engine: Engine, clock) -> None:
    dataset, _ = seed(engine)
    engine.acquire_lock(dataset, "a", 60)
    with pytest.raises(LockHeld):
        run(engine, dataset, registry(), owner="b")
    clock.now += 61
    assert run(engine, dataset, registry(), owner="b").succeeded == 1


def test_two_workers_never_claim_one_job(db: Path) -> None:
    dataset, ids = seed(Engine(connect(db)), 40)
    claimed: list[int] = []

    def work(name: str) -> None:
        engine = Engine(connect(db))
        while (job := engine.claim(dataset, name, 60)) is not None:
            claimed.append(job.id)
            engine.complete(job.id, name, {})

    threads = [threading.Thread(target=work, args=(n,)) for n in ("a", "b", "c")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert sorted(claimed) == ids


def test_dry_run_writes_nothing(db: Path) -> None:
    dataset, ids = seed(Engine(connect(db)), 2)
    before = list(connect(db, readonly=True).iterdump())
    assert Engine(connect(db, readonly=True)).claimable(dataset) == ids
    assert list(connect(db, readonly=True).iterdump()) == before


def cli(workspace: Path, *args: str) -> list[str]:
    return [sys.executable, "-c", "from pipeline.cli.app import main; main()", *args]


def test_killed_process_resumes_without_duplicates(tmp_path: Path) -> None:
    env = os.environ | {"PIPELINE_WORKSPACE": str(tmp_path)}
    subprocess.run(cli(tmp_path, "init"), env=env, check=True, capture_output=True)
    process = subprocess.Popen(
        cli(tmp_path, "run", "--selftest", "6", "--delay", "0.5"),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    db = tmp_path / "state" / "pipeline.db"
    deadline = time.time() + 60
    done = 0
    while done < 2 and time.time() < deadline:
        time.sleep(0.1)
        done = (
            connect(db).execute("SELECT COUNT(*) FROM jobs WHERE state = 'succeeded'").fetchone()[0]
        )
    process.kill()
    process.wait(timeout=30)
    assert 2 <= done < 6

    locked = subprocess.run(cli(tmp_path, "resume"), env=env, capture_output=True)
    assert locked.returncode == 3
    subprocess.run(
        cli(tmp_path, "resume", "--force-unlock"), env=env, check=True, capture_output=True
    )
    conn = connect(db)
    states = conn.execute("SELECT state, COUNT(*) FROM jobs GROUP BY state").fetchall()
    assert [tuple(r) for r in states] == [("succeeded", 6)]
    wins = conn.execute(
        "SELECT job_id FROM attempts WHERE outcome = 'succeeded' ORDER BY job_id"
    ).fetchall()
    assert [r[0] for r in wins] == [1, 2, 3, 4, 5, 6]


def test_job_invalidated_while_failing_is_discarded(engine: Engine) -> None:
    dataset, (job,) = seed(engine)

    class Failing(SelfTestStage):
        def execute(self, running):
            engine.invalidate(running.id)
            raise RuntimeError("late failure")

    report = run(engine, dataset, {"selftest": Failing()})
    assert (report.discarded, report.errors) == (1, 0)
    assert engine.job(job).state is JobState.SUPERSEDED


def test_dependency_must_be_live_and_in_the_same_dataset(engine: Engine) -> None:
    dataset, (up,) = seed(engine)
    other = engine.ensure_dataset("other")
    with pytest.raises(ValueError):
        engine.enqueue(other, STAGE.spec(9), depends_on=[up])
    engine.invalidate(up)
    with pytest.raises(ValueError):
        engine.enqueue(dataset, STAGE.spec(9), depends_on=[up])
