-- KL8: calm stories a parent chose to keep ("keep it"). A story not kept is never stored.
CREATE TABLE little_calm_stories (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    moment TEXT NOT NULL,
    story TEXT NOT NULL,
    kept_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    kept_at TEXT NOT NULL
);
