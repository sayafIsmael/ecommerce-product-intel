-- Phase 02: prices read from a search result or shop listing that could not be fetched.
CREATE TABLE manual_prices (
    id          INTEGER PRIMARY KEY,
    variant_id  INTEGER NOT NULL REFERENCES variants(id),
    url         TEXT NOT NULL,
    amount      TEXT NOT NULL,
    currency    TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    UNIQUE (variant_id, url)
);
