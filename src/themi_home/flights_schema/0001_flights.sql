-- FL1: the people Flights follows flights for. A member (`member_id`), or a guest: a name,
-- their pronouns ('she', 'he', 'they'; 'they' until said) and three habits that fill the
-- confirmation's first guesses. A guest has no chat, no account and no energy model.
CREATE TABLE flight_travellers (
    id INTEGER PRIMARY KEY,
    member_id INTEGER REFERENCES members (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    pronouns TEXT NOT NULL DEFAULT 'they' CHECK (pronouns IN ('she', 'he', 'they')),
    checks_bag INTEGER NOT NULL DEFAULT 1,
    assistance INTEGER NOT NULL DEFAULT 0,
    global_entry INTEGER NOT NULL DEFAULT 0,
    made_at TEXT NOT NULL
);

-- FL1: a followed flight, one row. `number` as booked, `operating` the one followed (a
-- codeshare's operating flight, else the same). `day`: the household day they named, the
-- arrival's for a pickup, the departure's otherwise. `use`: pickup (meeting someone who
-- lands), dropoff (getting someone to their flight) or ours (members flying). `driver_id`:
-- who drives, for a pickup or a drop-off. `bag`: a checked bag; `meet`: 'curb', or 'park'
-- (park and meet at baggage). `status`: watching, done (met, or flown), cancelled, off
-- (not followed any more). `reading`: the last good reading (JSON, the source's fields),
-- `read_at` when Themi read it, `checked_at` when it last asked.
CREATE TABLE flights (
    id INTEGER PRIMARY KEY,
    number TEXT NOT NULL,
    operating TEXT NOT NULL,
    day TEXT NOT NULL,
    use TEXT NOT NULL CHECK (use IN ('pickup', 'dropoff', 'ours')),
    driver_id INTEGER REFERENCES members (id) ON DELETE SET NULL,
    bag INTEGER NOT NULL DEFAULT 1,
    meet TEXT NOT NULL DEFAULT 'curb' CHECK (meet IN ('curb', 'park')),
    status TEXT NOT NULL DEFAULT 'watching'
        CHECK (status IN ('watching', 'done', 'cancelled', 'off')),
    reading TEXT,
    read_at TEXT,
    checked_at TEXT,
    made_by INTEGER REFERENCES members (id) ON DELETE SET NULL,
    made_at TEXT NOT NULL,
    done_at TEXT
);

CREATE INDEX flights_day ON flights (day, status);

-- Who flies on a flight (one row each).
CREATE TABLE flight_people (
    flight_id INTEGER NOT NULL REFERENCES flights (id) ON DELETE CASCADE,
    traveller_id INTEGER NOT NULL REFERENCES flight_travellers (id) ON DELETE CASCADE,
    PRIMARY KEY (flight_id, traveller_id)
);

-- What Themi said about a flight once (`key`: "watching", "landed", "cancelled", a leave
-- time told...), so a restart never says it twice. `value`: what it said it with (the leave
-- time it gave, for the next move to be measured from).
CREATE TABLE flight_told (
    flight_id INTEGER NOT NULL REFERENCES flights (id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL DEFAULT '',
    at TEXT NOT NULL,
    PRIMARY KEY (flight_id, key)
);
