-- HH16: what both homes keep about the child. Each home numbers its own changes; `ours_heard`
-- is how many of ours the other home has, `theirs_count` how many of theirs we have.
ALTER TABLE two_homes_links ADD COLUMN ours_heard INTEGER NOT NULL DEFAULT 0;
ALTER TABLE two_homes_links ADD COLUMN ours_last TEXT NOT NULL DEFAULT '';    -- its uid
ALTER TABLE two_homes_links ADD COLUMN theirs_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE two_homes_links ADD COLUMN theirs_last TEXT NOT NULL DEFAULT '';  -- its uid

CREATE TABLE two_homes_changes (
    id INTEGER PRIMARY KEY,
    link_id INTEGER NOT NULL REFERENCES two_homes_links(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    uid TEXT NOT NULL,
    what TEXT NOT NULL,
    body BLOB NOT NULL,          -- encrypted
    made_at TEXT NOT NULL,
    UNIQUE (link_id, seq)
);

-- A medicine both homes keep. The interval each home's guardian has said, kept apart while
-- they differ; the version before the newest, until a guardian in each home has seen it.
CREATE TABLE two_homes_medicines (
    id INTEGER PRIMARY KEY,
    link_id INTEGER NOT NULL REFERENCES two_homes_links(id) ON DELETE CASCADE,
    name BLOB NOT NULL,          -- encrypted
    medicine_id INTEGER,         -- the child_medicines row it is here now
    version TEXT NOT NULL,
    made_at TEXT NOT NULL,
    stopped INTEGER NOT NULL DEFAULT 0,
    ours_said INTEGER NOT NULL DEFAULT 0,
    ours_every REAL,
    theirs_said INTEGER NOT NULL DEFAULT 0,
    theirs_every REAL,
    earlier BLOB,                -- encrypted
    seen_here INTEGER NOT NULL DEFAULT 0,
    seen_there INTEGER NOT NULL DEFAULT 0
);

-- An allergy counts until a guardian in each home has taken it away.
CREATE TABLE two_homes_allergies (
    id INTEGER PRIMARY KEY,
    link_id INTEGER NOT NULL REFERENCES two_homes_links(id) ON DELETE CASCADE,
    words BLOB NOT NULL,         -- encrypted
    from_setting INTEGER NOT NULL DEFAULT 0,  -- it came from the Allergies setting here
    gone_here INTEGER NOT NULL DEFAULT 0,
    gone_there INTEGER NOT NULL DEFAULT 0
);
