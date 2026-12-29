-- IN17a: a household's own Home Assistant, and what an admin chose there. Its other entities are
-- neither read nor kept, and what the chosen ones say is kept only as the machine's reading.
CREATE TABLE home_assistant (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    address TEXT NOT NULL,                        -- "http://homeassistant.local:8123"
    token BLOB NOT NULL,                          -- encrypted
    problem TEXT,                                 -- why it can't be read until it's linked again
    linked_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    linked_at TEXT NOT NULL
);
-- A machine there; its id is what `device_sources` has. Which entities say what of it can change.
CREATE TABLE home_assistant_machines (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    appliance TEXT NOT NULL
);
CREATE TABLE home_assistant_entities (
    machine_id INTEGER NOT NULL REFERENCES home_assistant_machines(id) ON DELETE CASCADE,
    role TEXT NOT NULL,                           -- state, left, why
    entity_id TEXT NOT NULL,
    missing_since TEXT,                           -- Home Assistant doesn't have it
    told_at TEXT,                                 -- an admin was told so
    PRIMARY KEY (machine_id, role)
);
-- A word a machine's state had that Themi doesn't know, and what an admin says it means
CREATE TABLE home_assistant_words (
    machine_id INTEGER NOT NULL REFERENCES home_assistant_machines(id) ON DELETE CASCADE,
    word TEXT NOT NULL,
    means TEXT,                                   -- running, finished, idle; NULL: not said yet
    PRIMARY KEY (machine_id, word)
);
