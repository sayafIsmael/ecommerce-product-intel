-- Phase 02: facts read from product pages, kept apart from photo prices (price_observations).
CREATE TABLE page_facts (
    id                INTEGER PRIMARY KEY,
    candidate_id      INTEGER NOT NULL REFERENCES url_candidates(id),
    variant_id        INTEGER NOT NULL REFERENCES variants(id),
    field             TEXT NOT NULL CHECK (field IN
                      ('price', 'currency', 'image', 'availability', 'gtin', 'brand', 'sku')),
    position          INTEGER NOT NULL DEFAULT 0,
    value             TEXT NOT NULL,
    source            TEXT NOT NULL,
    url               TEXT NOT NULL,
    extractor_version INTEGER NOT NULL,
    fetched_at        REAL NOT NULL,
    UNIQUE (candidate_id, field, position)
);
CREATE INDEX page_facts_variant ON page_facts(variant_id);

CREATE TABLE enrichment_fetches (
    candidate_id      INTEGER PRIMARY KEY REFERENCES url_candidates(id),
    status            TEXT NOT NULL CHECK (status IN ('done', 'blocked', 'failed')),
    http_status       INTEGER,
    detail            TEXT NOT NULL DEFAULT '',
    extractor_version INTEGER NOT NULL,
    fetched_at        REAL NOT NULL
);
