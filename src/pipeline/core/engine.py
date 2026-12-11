"""Durable job queue on SQLite. Every state change is one transaction."""

import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from typing import Any

from pipeline.contracts.jobs import Job, JobSpec, JobState
from pipeline.core.identity import job_identity
from pipeline.storage.db import transaction

Clock = Callable[[], float]
Commit = Callable[[sqlite3.Connection], None]

_CLAIMABLE = """
    SELECT j.id FROM jobs j
    WHERE j.dataset_id = ? AND j.state IN ('pending', 'retryable') {stages}
      AND NOT EXISTS (
          SELECT 1 FROM job_dependencies d JOIN jobs up ON up.id = d.depends_on_id
          WHERE d.job_id = j.id AND up.state <> 'succeeded')
    ORDER BY j.id
"""


class LeaseLost(RuntimeError):
    """The worker no longer owns the job, so its result must be discarded."""


class LockHeld(RuntimeError):
    pass


def _job(row: sqlite3.Row) -> Job:
    data = dict(row)
    data["payload"] = json.loads(data["payload"])
    data["output"] = json.loads(data["output"]) if data["output"] else None
    del data["created_at"], data["updated_at"]
    return Job(**data)


class Engine:
    def __init__(self, conn: sqlite3.Connection, clock: Clock = time.time) -> None:
        self.conn = conn
        self.clock = clock

    # datasets and reads (safe on a read-only connection)

    def dataset_id(self, name: str) -> int | None:
        row = self.conn.execute("SELECT id FROM datasets WHERE name = ?", (name,)).fetchone()
        return None if row is None else int(row[0])

    def ensure_dataset(self, name: str) -> int:
        with transaction(self.conn):
            self.conn.execute(
                "INSERT OR IGNORE INTO datasets(name, created_at) VALUES (?, ?)",
                (name, self.clock()),
            )
        found = self.dataset_id(name)
        assert found is not None
        return found

    def job(self, job_id: int) -> Job:
        row = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        return _job(row)

    def counts(self, dataset: str | None = None) -> list[tuple[str, str, str, int]]:
        """(dataset, stage, state, count)."""
        rows = self.conn.execute(
            "SELECT d.name, j.stage, j.state, COUNT(*) FROM jobs j "
            "JOIN datasets d ON d.id = j.dataset_id WHERE (? IS NULL OR d.name = ?) "
            "GROUP BY d.name, j.stage, j.state ORDER BY 1, 2, 3",
            (dataset, dataset),
        ).fetchall()
        return [(r[0], r[1], r[2], int(r[3])) for r in rows]

    def claimable(self, dataset_id: int, stages: Sequence[str] = ()) -> list[int]:
        clause = f"AND j.stage IN ({','.join('?' * len(stages))})" if stages else ""
        rows = self.conn.execute(_CLAIMABLE.format(stages=clause), (dataset_id, *stages))
        return [int(r[0]) for r in rows.fetchall()]

    # job lifecycle

    def enqueue(self, dataset_id: int, spec: JobSpec, depends_on: Sequence[int] = ()) -> int:
        """Idempotent: an identical live job is returned instead of duplicated."""
        identity = job_identity(spec)
        with transaction(self.conn):
            row = self.conn.execute(
                "SELECT id FROM jobs WHERE dataset_id = ? AND identity = ? "
                "AND state <> 'superseded'",
                (dataset_id, identity),
            ).fetchone()
            if row is not None:
                return int(row[0])
            for upstream in depends_on:
                other = self.job(upstream)
                if other.dataset_id != dataset_id or other.state is JobState.SUPERSEDED:
                    raise ValueError(f"job {upstream} cannot be a dependency")
            now = self.clock()
            cursor = self.conn.execute(
                "INSERT INTO jobs(dataset_id, stage, stage_version, identity, state, payload, "
                "max_attempts, created_at, updated_at) VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)",
                (
                    dataset_id,
                    spec.stage,
                    spec.stage_version,
                    identity,
                    json.dumps(spec.payload, ensure_ascii=False),
                    spec.max_attempts,
                    now,
                    now,
                ),
            )
            job_id = cursor.lastrowid
            assert job_id is not None
            self.conn.executemany(
                "INSERT INTO job_dependencies VALUES (?, ?)", [(job_id, d) for d in depends_on]
            )
        return job_id

    def claim(
        self,
        dataset_id: int,
        owner: str,
        lease_seconds: float,
        stages: Sequence[str] = (),
        only: Sequence[int] = (),
    ) -> Job | None:
        with transaction(self.conn):
            self._recover_expired(dataset_id)
            ready = [i for i in self.claimable(dataset_id, stages) if not only or i in only]
            if not ready:
                return None
            job_id, now = ready[0], self.clock()
            self.conn.execute(
                "UPDATE jobs SET state = 'leased', lease_owner = ?, lease_expires_at = ?, "
                "attempt_count = attempt_count + 1, updated_at = ? WHERE id = ?",
                (owner, now + lease_seconds, now, job_id),
            )
            self.conn.execute(
                "INSERT INTO attempts(job_id, worker, started_at) VALUES (?, ?, ?)",
                (job_id, owner, now),
            )
            return self.job(job_id)

    def park(self, job_id: int, owner: str, lease_seconds: float) -> None:
        """Lease a job but wait for an external agent. The lease still expires."""
        with transaction(self.conn):
            self._owned(job_id, owner)
            now = self.clock()
            self.conn.execute(
                "UPDATE jobs SET state = 'awaiting_external', lease_expires_at = ?, updated_at = ? "
                "WHERE id = ?",
                (now + lease_seconds, now, job_id),
            )

    def recover(self, dataset_id: int) -> None:
        """Return jobs whose lease expired (crash, abandoned packet) to the queue."""
        with transaction(self.conn):
            self._recover_expired(dataset_id)

    def pending(self, dataset_id: int, stage: str) -> list[Job]:
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE dataset_id = ? AND stage = ? AND state = 'pending' "
            "ORDER BY id",
            (dataset_id, stage),
        ).fetchall()
        return [_job(row) for row in rows]

    def heartbeat(self, job_id: int, owner: str, lease_seconds: float) -> None:
        with transaction(self.conn):
            self._owned(job_id, owner)
            self.conn.execute(
                "UPDATE jobs SET lease_expires_at = ? WHERE id = ?",
                (self.clock() + lease_seconds, job_id),
            )

    def complete(
        self, job_id: int, owner: str, output: dict[str, Any], commit: Commit | None = None
    ) -> None:
        """Store the result and the stage's own rows atomically."""
        with transaction(self.conn):
            self._owned(job_id, owner)
            if commit is not None:
                commit(self.conn)
            self._finish(job_id, JobState.SUCCEEDED, "succeeded", None, output)

    def fail(self, job_id: int, owner: str, error: str, *, retryable: bool = True) -> JobState:
        with transaction(self.conn):
            job = self._owned(job_id, owner)
            again = retryable and job.attempt_count < job.max_attempts
            state = JobState.RETRYABLE if again else JobState.FAILED
            self._finish(job_id, state, "error", error)
        return state

    def release(self, job_id: int, owner: str) -> None:
        """Hand an unfinished job back, for example on Ctrl+C. The attempt is not counted."""
        with transaction(self.conn):
            self._owned(job_id, owner)
            self._finish(job_id, JobState.PENDING, "released", None)
            self.conn.execute(
                "UPDATE jobs SET attempt_count = attempt_count - 1 WHERE id = ?", (job_id,)
            )

    def retry(self, dataset_id: int, job_ids: Sequence[int] = (), extra_attempts: int = 3) -> int:
        """Requeue failed or needs_review jobs (all of them when no ids are given)."""
        with transaction(self.conn):
            rows = self.conn.execute(
                "SELECT id FROM jobs WHERE dataset_id = ? AND state IN ('failed', 'needs_review')",
                (dataset_id,),
            ).fetchall()
            chosen = [int(r[0]) for r in rows if not job_ids or int(r[0]) in job_ids]
            for job_id in chosen:
                self.conn.execute(
                    "UPDATE jobs SET state = 'pending', last_error = NULL, "
                    "max_attempts = attempt_count + ?, updated_at = ? WHERE id = ?",
                    (extra_attempts, self.clock(), job_id),
                )
                self._event(dataset_id, job_id, "retry", "")
        return len(chosen)

    def invalidate(self, job_id: int) -> list[int]:
        """Supersede a job and everything depending on it. History is kept."""
        with transaction(self.conn):
            rows = self.conn.execute(
                "WITH RECURSIVE down(id) AS (SELECT ? UNION "
                "SELECT d.job_id FROM job_dependencies d JOIN down ON d.depends_on_id = down.id) "
                "SELECT j.id, j.dataset_id FROM down JOIN jobs j ON j.id = down.id "
                "WHERE j.state <> 'superseded' ORDER BY j.id",
                (job_id,),
            ).fetchall()
            for row in rows:
                self.conn.execute(
                    "UPDATE jobs SET state = 'superseded', lease_owner = NULL, "
                    "lease_expires_at = NULL, updated_at = ? WHERE id = ?",
                    (self.clock(), row["id"]),
                )
                self._event(row["dataset_id"], row["id"], "superseded", f"from job {job_id}")
        return [int(r["id"]) for r in rows]

    # run lock

    def acquire_lock(self, dataset_id: int, owner: str, ttl: float) -> None:
        """One runner per dataset. Also refreshes the lock when already held by `owner`."""
        with transaction(self.conn):
            row = self.conn.execute(
                "SELECT owner, expires_at FROM run_locks WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
            if row is not None and row["owner"] != owner and row["expires_at"] > self.clock():
                raise LockHeld(row["owner"])
            self.conn.execute(
                "INSERT OR REPLACE INTO run_locks VALUES (?, ?, ?)",
                (dataset_id, owner, self.clock() + ttl),
            )

    def release_lock(self, dataset_id: int, owner: str) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "DELETE FROM run_locks WHERE dataset_id = ? AND owner = ?", (dataset_id, owner)
            )

    def force_unlock(self, dataset_id: int) -> str | None:
        """For a runner known to be dead: drop its lock and expire its leases."""
        with transaction(self.conn):
            row = self.conn.execute(
                "SELECT owner FROM run_locks WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
            if row is None:
                return None
            owner = str(row["owner"])
            self.conn.execute("DELETE FROM run_locks WHERE dataset_id = ?", (dataset_id,))
            self.conn.execute(
                "UPDATE jobs SET lease_expires_at = 0 WHERE dataset_id = ? AND lease_owner = ?",
                (dataset_id, owner),
            )
            self._recover_expired(dataset_id)
            self._event(dataset_id, None, "force_unlock", owner)
        return owner

    # internals: call only inside a transaction

    def _owned(self, job_id: int, owner: str) -> Job:
        job = self.job(job_id)
        held = job.state in (JobState.LEASED, JobState.AWAITING_EXTERNAL)
        if not held or job.lease_owner != owner:
            raise LeaseLost(f"job {job_id} is not leased by {owner}")
        return job

    def _finish(
        self,
        job_id: int,
        state: JobState,
        outcome: str,
        error: str | None,
        output: dict[str, Any] | None = None,
    ) -> None:
        now = self.clock()
        stored = None if output is None else json.dumps(output, ensure_ascii=False)
        self.conn.execute(
            "UPDATE jobs SET state = ?, output = ?, last_error = ?, lease_owner = NULL, "
            "lease_expires_at = NULL, updated_at = ? WHERE id = ?",
            (state.value, stored, error, now, job_id),
        )
        self.conn.execute(
            "UPDATE attempts SET finished_at = ?, outcome = ?, error = ? "
            "WHERE job_id = ? AND finished_at IS NULL",
            (now, outcome, error, job_id),
        )

    def _recover_expired(self, dataset_id: int) -> None:
        rows = self.conn.execute(
            "SELECT id, attempt_count, max_attempts FROM jobs WHERE dataset_id = ? "
            "AND state IN ('leased', 'awaiting_external') AND lease_expires_at <= ?",
            (dataset_id, self.clock()),
        ).fetchall()
        for row in rows:
            again = row["attempt_count"] < row["max_attempts"]
            state = JobState.PENDING if again else JobState.FAILED
            self._finish(row["id"], state, "abandoned", "lease expired")
            self._event(dataset_id, row["id"], "lease_expired", "")

    def _event(self, dataset_id: int, job_id: int | None, kind: str, detail: str) -> None:
        self.conn.execute(
            "INSERT INTO events(dataset_id, job_id, kind, detail, at) VALUES (?, ?, ?, ?, ?)",
            (dataset_id, job_id, kind, detail, self.clock()),
        )
