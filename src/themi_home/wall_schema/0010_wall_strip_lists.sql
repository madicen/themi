-- F69a (Michael, 2026-11-30): the lists at the foot of the wall as the family chose them:
-- "groceries" or "list:<id>", shown or not, pinned first or not, and their order. No rows
-- means the defaults: Groceries pinned, then every household list oldest first, all shown.
CREATE TABLE wall_strip_lists (
    key TEXT PRIMARY KEY,
    shown INTEGER NOT NULL DEFAULT 1,
    pinned INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL,
    updated_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL
);
