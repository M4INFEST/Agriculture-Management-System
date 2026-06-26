-- Field OS v2 schema additions — Field Map, Settings, Reports metadata
-- Run: sqlite3 backend/field_data.db < migrations_v2.sql

CREATE TABLE IF NOT EXISTS fields (
    id            TEXT PRIMARY KEY,
    user_id       TEXT,
    field_code    TEXT NOT NULL,
    field_name    TEXT NOT NULL,
    crop_type     TEXT,
    area_acres    REAL DEFAULT 0,
    risk_level    TEXT NOT NULL DEFAULT 'low',
    lat           REAL,
    lon           REAL,
    grid_row      INTEGER,
    grid_col      INTEGER,
    last_scan_at  TEXT,
    created_at    TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_fields_user ON fields(user_id);
CREATE INDEX IF NOT EXISTS idx_fields_risk ON fields(risk_level);

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id       TEXT PRIMARY KEY,
    language      TEXT DEFAULT 'en',
    units         TEXT DEFAULT 'metric',
    theme         TEXT DEFAULT 'dark',
    notifications INTEGER DEFAULT 1,
    email         TEXT,
    full_name     TEXT,
    updated_at    TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS generated_reports (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    report_name   TEXT NOT NULL,
    report_type   TEXT NOT NULL,
    file_path     TEXT,
    file_size_kb  REAL DEFAULT 0,
    created_at    TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_reports_user ON generated_reports(user_id);

-- Seed demo fields (idempotent via INSERT OR IGNORE pattern)
INSERT OR IGNORE INTO fields (id, field_code, field_name, crop_type, area_acres, risk_level, grid_row, grid_col)
SELECT
    lower(hex(randomblob(16))),
    'A-' || printf('%02d', n),
    'Field A-' || printf('%02d', n),
    CASE (n % 4) WHEN 0 THEN 'rice' WHEN 1 THEN 'cotton' WHEN 2 THEN 'tomato' ELSE 'maize' END,
    1.0 + (n % 5) * 0.3,
    CASE WHEN n = 12 THEN 'high' WHEN n % 7 = 0 THEN 'medium' ELSE 'low' END,
    (n - 1) / 8,
    (n - 1) % 8
FROM (
    WITH RECURSIVE cnt(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM cnt WHERE n < 48)
    SELECT n FROM cnt
);
