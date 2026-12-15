-- KT8: her savings jar, when the family gives an allowance (off to start). One jar a child:
-- the goal she set and what she says she's saved. Nothing here refers to her jobs, and
-- nothing a job does reaches it.
CREATE TABLE child_money (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL UNIQUE REFERENCES members(id) ON DELETE CASCADE,
    goal TEXT NOT NULL DEFAULT '',
    goal_cents INTEGER NOT NULL DEFAULT 0,
    saved_cents INTEGER NOT NULL DEFAULT 0,
    privacy_scope TEXT NOT NULL DEFAULT 'with_parents',
    updated_at TEXT NOT NULL
);
