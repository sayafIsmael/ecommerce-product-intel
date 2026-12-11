-- Phase 00: datasets and runtime tables only. Later phases add their own migrations.
CREATE TABLE datasets (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL
);

CREATE TABLE jobs (
    id               INTEGER PRIMARY KEY,
    dataset_id       INTEGER NOT NULL REFERENCES datasets(id),
    stage            TEXT NOT NULL,
    stage_version    TEXT NOT NULL,
    identity         TEXT NOT NULL,
    state            TEXT NOT NULL CHECK (state IN (
        'pending', 'leased', 'awaiting_external', 'succeeded', 'retryable',
        'failed', 'needs_review', 'blocked_budget', 'superseded')),
    payload          TEXT NOT NULL,
    output           TEXT,
    attempt_count    INTEGER NOT NULL DEFAULT 0,
    max_attempts     INTEGER NOT NULL,
    lease_owner      TEXT,
    lease_expires_at REAL,
    last_error       TEXT,
    created_at       REAL NOT NULL,
    updated_at       REAL NOT NULL
);
-- one live job per identity; superseded rows stay as history
CREATE UNIQUE INDEX jobs_live_identity ON jobs(dataset_id, identity) WHERE state <> 'superseded';
CREATE INDEX jobs_claim ON jobs(dataset_id, state, id);

CREATE TABLE job_dependencies (
    job_id        INTEGER NOT NULL REFERENCES jobs(id),
    depends_on_id INTEGER NOT NULL REFERENCES jobs(id),
    PRIMARY KEY (job_id, depends_on_id)
);

CREATE TABLE attempts (
    id             INTEGER PRIMARY KEY,
    job_id         INTEGER NOT NULL REFERENCES jobs(id),
    worker         TEXT NOT NULL,
    producer_agent TEXT,
    producer_model TEXT,
    started_at     REAL NOT NULL,
    finished_at    REAL,
    outcome        TEXT,
    error          TEXT
);

CREATE TABLE review_items (
    id         INTEGER PRIMARY KEY,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id),
    job_id     INTEGER REFERENCES jobs(id),
    kind       TEXT NOT NULL,
    reason     TEXT NOT NULL,
    blocking   INTEGER NOT NULL DEFAULT 1,
    evidence   TEXT NOT NULL DEFAULT '{}',
    status     TEXT NOT NULL DEFAULT 'open',
    created_at REAL NOT NULL
);

CREATE TABLE events (
    id         INTEGER PRIMARY KEY,
    dataset_id INTEGER REFERENCES datasets(id),
    job_id     INTEGER REFERENCES jobs(id),
    kind       TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    at         REAL NOT NULL
);

CREATE TABLE run_locks (
    dataset_id INTEGER PRIMARY KEY REFERENCES datasets(id),
    owner      TEXT NOT NULL,
    expires_at REAL NOT NULL
);

CREATE TABLE budget_usage (
    id         INTEGER PRIMARY KEY,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id),
    kind       TEXT NOT NULL,
    amount     REAL NOT NULL,
    at         REAL NOT NULL
);
