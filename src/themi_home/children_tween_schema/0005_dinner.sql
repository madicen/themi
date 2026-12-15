-- KT7: her dinner night. The dish she picks for the family's dinner on her night (the
-- School module's "Her recipe night"), one a night; what it needs that the house doesn't
-- have, and whether it went onto the grocery list (with her safeway_list grant) or waits
-- for a grown-up.
CREATE TABLE child_dinner_picks (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    recipe_id INTEGER NOT NULL,
    night_on TEXT NOT NULL,
    needs TEXT NOT NULL DEFAULT '[]',
    added INTEGER NOT NULL DEFAULT 0,
    picked_at TEXT NOT NULL,
    UNIQUE (child_id, night_on)
);
