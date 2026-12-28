-- KB13: baths, and time away (the grandparents', daycare): `away` when she leaves and `home`
-- when she's back. SQLite can't change a CHECK, so the table is rebuilt as it is. Nothing
-- points at it.
CREATE TABLE child_logs_new (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN (
        'feed', 'sleep', 'wake', 'diaper', 'dose', 'growth', 'note', 'bath', 'away', 'home'
    )),
    details BLOB NOT NULL,
    at TEXT NOT NULL,
    logged_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    by_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
INSERT INTO child_logs_new (id, child_id, kind, details, at, logged_by, by_name, created_at)
    SELECT id, child_id, kind, details, at, logged_by, by_name, created_at FROM child_logs;
DROP TABLE child_logs;
ALTER TABLE child_logs_new RENAME TO child_logs;
CREATE INDEX child_logs_by_kind ON child_logs (child_id, kind, at);
CREATE INDEX child_logs_by_time ON child_logs (child_id, at);
