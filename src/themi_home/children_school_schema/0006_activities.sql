-- KS7: her activities. `name` finds its events on the calendar ("soccer"); the driver gets
-- the leave time (and nobody else does); the carpool is a stop on the way, found on the map
-- when it's saved; the gear list goes before it, a line each.
CREATE TABLE child_activities (
    id INTEGER PRIMARY KEY,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    driver_id INTEGER REFERENCES members(id) ON DELETE SET NULL,
    carpool_name TEXT NOT NULL DEFAULT '',
    carpool_address TEXT NOT NULL DEFAULT '',
    carpool_lat REAL,
    carpool_lon REAL,
    gear TEXT NOT NULL DEFAULT '',
    made_at TEXT NOT NULL
);
