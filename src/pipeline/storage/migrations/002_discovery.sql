-- Phase 01: inputs, discovery, prices and web verification.
-- One asset per SHA-256; every original path is kept in source_files.

CREATE TABLE assets (
    id          INTEGER PRIMARY KEY,
    sha256      TEXT NOT NULL UNIQUE,
    extension   TEXT NOT NULL,
    size        INTEGER NOT NULL,
    path        TEXT NOT NULL,
    width       INTEGER,
    height      INTEGER,
    dhash       TEXT,
    created_at  REAL NOT NULL
);

CREATE TABLE source_files (
    id            INTEGER PRIMARY KEY,
    dataset_id    INTEGER NOT NULL REFERENCES datasets(id),
    asset_id      INTEGER NOT NULL REFERENCES assets(id),
    original_path TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('dataset', 'reference')),
    size          INTEGER NOT NULL,
    sha256        TEXT NOT NULL,
    created_at    REAL NOT NULL,
    UNIQUE (dataset_id, original_path, sha256)
);
CREATE INDEX source_files_asset ON source_files(asset_id);

CREATE TABLE duplicate_groups (
    id                 INTEGER PRIMARY KEY,
    asset_id           INTEGER NOT NULL REFERENCES assets(id),
    canonical_asset_id INTEGER NOT NULL REFERENCES assets(id),
    kind               TEXT NOT NULL CHECK (kind IN ('near')),
    distance           INTEGER NOT NULL CHECK (distance > 0),
    created_at         REAL NOT NULL,
    UNIQUE (asset_id, canonical_asset_id, kind),
    CHECK (asset_id <> canonical_asset_id)
);

CREATE TABLE ocr_results (
    asset_id      INTEGER PRIMARY KEY REFERENCES assets(id),
    stage_version TEXT NOT NULL,
    engine        TEXT NOT NULL,
    text          TEXT NOT NULL,
    lines         TEXT NOT NULL,
    created_at    REAL NOT NULL
);

CREATE TABLE barcode_results (
    asset_id      INTEGER PRIMARY KEY REFERENCES assets(id),
    stage_version TEXT NOT NULL,
    engine        TEXT NOT NULL,
    barcode_values TEXT NOT NULL,
    created_at    REAL NOT NULL
);

CREATE TABLE regions (
    id         INTEGER PRIMARY KEY,
    asset_id   INTEGER NOT NULL REFERENCES assets(id),
    x          INTEGER NOT NULL CHECK (x >= 0),
    y          INTEGER NOT NULL CHECK (y >= 0),
    width      INTEGER NOT NULL CHECK (width > 0),
    height     INTEGER NOT NULL CHECK (height > 0),
    role       TEXT NOT NULL CHECK (role IN (
        'primary', 'background', 'pack_member', 'unreadable', 'shelf', 'label', 'price')),
    label      TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0,
    note       TEXT NOT NULL DEFAULT '',
    evidence   TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    UNIQUE (asset_id, x, y, width, height, role)
);
CREATE INDEX regions_asset ON regions(asset_id);

CREATE TABLE products (
    id           INTEGER PRIMARY KEY,
    dataset_id   INTEGER NOT NULL REFERENCES datasets(id),
    brand        TEXT NOT NULL DEFAULT '',
    name         TEXT NOT NULL,
    category     TEXT NOT NULL DEFAULT '',
    identity_key TEXT NOT NULL,
    created_at   REAL NOT NULL,
    UNIQUE (dataset_id, identity_key)
);

CREATE TABLE variants (
    id           INTEGER PRIMARY KEY,
    product_id   INTEGER NOT NULL REFERENCES products(id),
    label        TEXT NOT NULL DEFAULT '',
    size         TEXT NOT NULL DEFAULT '',
    pack         TEXT NOT NULL DEFAULT '',
    shade        TEXT NOT NULL DEFAULT '',
    gtin         TEXT,
    identity_key TEXT NOT NULL,
    created_at   REAL NOT NULL,
    UNIQUE (product_id, identity_key)
);

CREATE TABLE observations (
    id         INTEGER PRIMARY KEY,
    variant_id INTEGER NOT NULL REFERENCES variants(id),
    region_id  INTEGER NOT NULL REFERENCES regions(id),
    confidence REAL NOT NULL DEFAULT 0,
    evidence   TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    UNIQUE (variant_id, region_id)
);

CREATE TABLE price_observations (
    id             INTEGER PRIMARY KEY,
    variant_id     INTEGER NOT NULL REFERENCES variants(id),
    region_id      INTEGER REFERENCES regions(id),
    raw_text       TEXT NOT NULL,
    amount_minor   INTEGER NOT NULL CHECK (amount_minor > 0),
    currency       TEXT NOT NULL DEFAULT 'BDT',
    basis          TEXT NOT NULL CHECK (basis IN ('explicit', 'profile_assumed')),
    confidence     REAL NOT NULL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'accepted'
                   CHECK (status IN ('accepted', 'conflict', 'review')),
    conflict_group TEXT,
    evidence       TEXT NOT NULL DEFAULT '{}',
    created_at     REAL NOT NULL
);
CREATE INDEX price_observations_variant ON price_observations(variant_id);

CREATE TABLE url_candidates (
    id          INTEGER PRIMARY KEY,
    variant_id  INTEGER NOT NULL REFERENCES variants(id),
    url         TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT 'agent',
    note        TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'candidate'
                CHECK (status IN ('candidate', 'verified', 'rejected', 'review')),
    verdict     TEXT,
    reason      TEXT NOT NULL DEFAULT '',
    evidence    TEXT NOT NULL DEFAULT '{}',
    created_at  REAL NOT NULL,
    verified_at REAL,
    UNIQUE (variant_id, url)
);
CREATE INDEX url_candidates_status ON url_candidates(status);

CREATE TABLE page_snapshots (
    id          INTEGER PRIMARY KEY,
    candidate_id INTEGER NOT NULL REFERENCES url_candidates(id),
    url         TEXT NOT NULL,
    final_url   TEXT NOT NULL,
    status      INTEGER NOT NULL,
    title       TEXT NOT NULL DEFAULT '',
    body_sha256 TEXT NOT NULL,
    snippet     TEXT NOT NULL DEFAULT '',
    fetched_at  REAL NOT NULL,
    evidence    TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX page_snapshots_candidate ON page_snapshots(candidate_id);

CREATE TABLE verified_sources (
    id           INTEGER PRIMARY KEY,
    variant_id   INTEGER NOT NULL REFERENCES variants(id),
    candidate_id INTEGER NOT NULL UNIQUE REFERENCES url_candidates(id),
    url          TEXT NOT NULL,
    final_url    TEXT NOT NULL,
    title        TEXT NOT NULL,
    evidence     TEXT NOT NULL DEFAULT '{}',
    verified_at  REAL NOT NULL
);

CREATE TABLE packets (
    id           INTEGER PRIMARY KEY,
    dataset_id   INTEGER NOT NULL REFERENCES datasets(id),
    packet_id    TEXT NOT NULL UNIQUE,
    stage        TEXT NOT NULL,
    owner        TEXT NOT NULL,
    path         TEXT NOT NULL,
    job_ids      TEXT NOT NULL,
    created_at   REAL NOT NULL,
    submitted_at REAL
);
CREATE INDEX packets_stage ON packets(dataset_id, stage, submitted_at);
