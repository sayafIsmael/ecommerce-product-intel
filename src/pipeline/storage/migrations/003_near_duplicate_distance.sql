-- A re-encoded copy of one photo has a perceptual-hash distance of 0 yet different bytes, so it
-- is the strongest near-duplicate. Migration 002 forbade distance 0; the table was empty.
DROP TABLE duplicate_groups;
CREATE TABLE duplicate_groups (
    id                 INTEGER PRIMARY KEY,
    asset_id           INTEGER NOT NULL REFERENCES assets(id),
    canonical_asset_id INTEGER NOT NULL REFERENCES assets(id),
    kind               TEXT NOT NULL CHECK (kind IN ('near')),
    distance           INTEGER NOT NULL CHECK (distance >= 0),
    created_at         REAL NOT NULL,
    UNIQUE (asset_id, canonical_asset_id, kind),
    CHECK (asset_id <> canonical_asset_id)
);
