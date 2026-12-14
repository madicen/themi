-- KM3 (Children Master Plan): the stage a child is in, which a guardian turns on (never a
-- birthday), and what she may do on her own. Both keep their history.
CREATE TABLE child_stages (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    stage TEXT NOT NULL CHECK (stage IN ('baby', 'little', 'school', 'tween', 'teen')),
    turned_on_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    turned_on_at TEXT NOT NULL,
    turned_off_at TEXT
);
CREATE UNIQUE INDEX child_stages_one_on ON child_stages (child_id) WHERE turned_off_at IS NULL;

CREATE TABLE child_grants (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    grant_name TEXT NOT NULL,
    given_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    given_on TEXT NOT NULL,
    taken_back_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    taken_back_on TEXT
);
CREATE UNIQUE INDEX child_grants_one_live ON child_grants (child_id, grant_name)
    WHERE taken_back_on IS NULL;
