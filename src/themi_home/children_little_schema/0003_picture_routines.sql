-- KL3: picture routines. A parent's routine done with her (bedtime, the morning, out the
-- door), and a picture for a step: a photo the parents took of her doing it, kept
-- encrypted here and never sent to a model.
CREATE TABLE little_routines (
    routine_id INTEGER PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    marked_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    marked_at TEXT NOT NULL
);
CREATE TABLE little_step_pictures (
    item_id INTEGER PRIMARY KEY REFERENCES routine_items(id) ON DELETE CASCADE,
    mime TEXT NOT NULL,
    data BLOB NOT NULL,
    added_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    added_at TEXT NOT NULL
);
