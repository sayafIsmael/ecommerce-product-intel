-- Phase 02: a photo link is exported only after it answered like an image.
CREATE TABLE image_checks (
    url          TEXT PRIMARY KEY,
    http_status  INTEGER,
    content_type TEXT NOT NULL DEFAULT '',
    detail       TEXT NOT NULL DEFAULT '',
    checked_at   REAL NOT NULL
);
