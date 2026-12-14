-- KM2 (Children Master Plan): the adults who act for a child. Both parents by default.
CREATE TABLE member_guardians (
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    adult_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    since TEXT NOT NULL,
    given_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    PRIMARY KEY (child_id, adult_id)
);
CREATE INDEX member_guardians_adult ON member_guardians (adult_id);

-- KM2: removing a child, or one of her guardians, waits for every guardian's yes.
CREATE TABLE child_changes (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    change TEXT NOT NULL CHECK (change IN ('remove_child', 'remove_guardian')),
    adult_id INTEGER REFERENCES members(id) ON DELETE CASCADE,
    asked_by INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    asked_at TEXT NOT NULL
);
CREATE TABLE child_change_yes (
    change_id INTEGER NOT NULL REFERENCES child_changes(id) ON DELETE CASCADE,
    adult_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    said_at TEXT NOT NULL,
    PRIMARY KEY (change_id, adult_id)
);
