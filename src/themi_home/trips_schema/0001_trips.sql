-- VA1: a trip, one row: who goes, the dates, and whether the house is empty.
-- `leave_at`, `home_at`: HH:MM on `leaves_on` and `back_on`, when they said (else the
-- defaults in `themi_home.trips`). `status`: planned (until it's over), ended (they're
-- home: `ended_at`), cancelled. `minder`: someone outside Themi who checks on the house, in
-- their words (an option, low priority: nothing is sent to them yet).
CREATE TABLE trips (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    leaves_on TEXT NOT NULL,
    back_on TEXT NOT NULL,
    leave_at TEXT,
    home_at TEXT,
    destination TEXT NOT NULL DEFAULT '',
    getting_there TEXT NOT NULL DEFAULT '' CHECK (getting_there IN ('', 'drive', 'fly', 'other')),
    minder TEXT NOT NULL DEFAULT '',
    sitter INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'ended', 'cancelled')),
    made_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    made_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT
);

-- Who goes and who stays. Nobody staying: the house is empty.
CREATE TABLE trip_people (
    trip_id INTEGER NOT NULL REFERENCES trips (id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('going', 'staying')),
    PRIMARY KEY (trip_id, member_id)
);

-- Things Themi did once for a trip, so a restart never does them twice: the readiness
-- list built, the leaving check sent, the welcome home, a day's vacuum run... `key` names
-- it ("ready", "leaving-check", "vacuum-2026-12-11").
CREATE TABLE trip_done (
    trip_id INTEGER NOT NULL REFERENCES trips (id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    at TEXT NOT NULL,
    PRIMARY KEY (trip_id, key)
);

-- VA2: what waited while they were away and still mattered at the end, a line each, for
-- the welcome-home message (VA7).
CREATE TABLE trip_held (
    trip_id INTEGER NOT NULL REFERENCES trips (id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    line TEXT NOT NULL
);

-- VA3: the readiness list's house jobs: each template item (`key`) a trip needs, as a task,
-- for a person (`member_id`) or for whoever has the most room (NULL). `note`: a line about
-- why it's needed ("about 9 cleans left at 3 a day..."), shown with the task.
CREATE TABLE trip_items (
    trip_id INTEGER NOT NULL REFERENCES trips (id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    member_id INTEGER REFERENCES members (id) ON DELETE CASCADE,
    task_id INTEGER REFERENCES tasks (id) ON DELETE SET NULL,
    note TEXT NOT NULL DEFAULT '',
    made_at TEXT NOT NULL
);
CREATE INDEX trip_items_trip ON trip_items (trip_id, key);
CREATE INDEX trip_items_task ON trip_items (task_id);
