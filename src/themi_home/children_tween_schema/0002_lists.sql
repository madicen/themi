-- KT2: her own lists, made by voice, each with a privacy scope its items keep.
CREATE TABLE child_lists (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    privacy_scope TEXT NOT NULL DEFAULT 'family',
    made_at TEXT NOT NULL,
    UNIQUE (child_id, name)
);

CREATE TABLE child_list_items (
    id INTEGER PRIMARY KEY,
    list_id INTEGER NOT NULL REFERENCES child_lists(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    added_at TEXT NOT NULL,
    done_at TEXT
);
