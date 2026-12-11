"""Run loop: claim, execute, validate, commit."""

import os
import socket
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial

from pipeline.contracts.ports import Stage
from pipeline.core.engine import Engine, LeaseLost


@dataclass
class RunReport:
    succeeded: int = 0
    errors: int = 0
    discarded: int = 0


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"


def run(
    engine: Engine,
    dataset_id: int,
    stages: Mapping[str, Stage],
    *,
    owner: str | None = None,
    limit: int | None = None,
    lease_seconds: float = 300,
    on_progress: Callable[[int, str, str], None] | None = None,
) -> RunReport:
    """Process ready jobs for the given stages. `limit` caps attempts in this run.

    Raises LockHeld when another runner owns the dataset. A stage that runs longer than
    `lease_seconds` must call `Engine.heartbeat`.
    """
    owner = owner or worker_id()
    report = RunReport()
    engine.acquire_lock(dataset_id, owner, lease_seconds)
    try:
        attempts = 0
        while limit is None or attempts < limit:
            engine.acquire_lock(dataset_id, owner, lease_seconds)
            job = engine.claim(dataset_id, owner, lease_seconds, tuple(stages))
            if job is None:
                break
            attempts += 1
            stage = stages[job.stage]
            outcome = "ok"
            try:
                if job.stage_version != stage.version:
                    raise RuntimeError(f"job needs {stage.name} v{job.stage_version}")
                output = stage.output_model.model_validate(stage.execute(job).model_dump())
                engine.complete(
                    job.id,
                    owner,
                    output.model_dump(mode="json"),
                    partial(stage.commit, job=job, output=output),
                )
                report.succeeded += 1
            except LeaseLost:
                report.discarded += 1
                outcome = "discarded"
            except KeyboardInterrupt:
                engine.release(job.id, owner)
                raise
            except Exception as exc:  # any stage failure is recorded, never swallowed
                try:
                    engine.fail(job.id, owner, f"{type(exc).__name__}: {exc}")
                    report.errors += 1
                    outcome = f"error: {type(exc).__name__}: {exc}"
                except LeaseLost:  # superseded or reclaimed while it was running
                    report.discarded += 1
                    outcome = "discarded"
            if on_progress is not None:
                on_progress(job.id, job.stage, outcome)
    finally:
        engine.release_lock(dataset_id, owner)
    return report
