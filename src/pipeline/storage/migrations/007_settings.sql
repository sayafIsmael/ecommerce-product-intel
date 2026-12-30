-- Settings that must travel with the database (backup, restore, another computer).
-- sku_offset keeps product codes unique: a new, empty database starts after the codes that an
-- earlier database already published (PI-0001 to PI-0477). A database with products keeps its codes.

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT INTO settings(key, value)
SELECT 'sku_offset', CASE WHEN EXISTS (SELECT 1 FROM variants) THEN '0' ELSE '1000' END;
