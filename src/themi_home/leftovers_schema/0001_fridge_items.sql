-- FR1: things in the household's fridges and freezers to get to, each with the day it's
-- best by. `place` is a place's id from the household's Places setting (an id no longer
-- there counts as the default place).
CREATE TABLE fridge_items (
    id INTEGER PRIMARY KEY,
    what TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('leftover', 'use_soon', 'ripening')),
    amount TEXT NOT NULL DEFAULT '',
    servings INTEGER,
    place TEXT NOT NULL,
    ready_on TEXT,
    best_by TEXT,
    guessed INTEGER NOT NULL DEFAULT 0,
    for_member INTEGER REFERENCES members(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'in' CHECK (status IN ('in', 'eaten', 'tossed', 'gone')),
    added_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    added_at TEXT NOT NULL,
    done_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    done_at TEXT,
    source TEXT NOT NULL DEFAULT 'said' CHECK (source IN ('said', 'cooking', 'takeout'))
);
CREATE INDEX fridge_items_status ON fridge_items (status, best_by);
