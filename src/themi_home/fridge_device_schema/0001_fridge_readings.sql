-- FX1: the LG fridge's latest reading, one row per field (`door`, `set.FREEZER.F`,
-- `water_filter_percent`, ...): its value, when it last changed and when it was last seen.
CREATE TABLE fridge_readings (
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    field TEXT NOT NULL,
    value TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    seen_at TEXT NOT NULL,
    PRIMARY KEY (device_id, field)
);
-- FX1: what the fridge has (its ThinQ profile, as LG sent it), read once.
CREATE TABLE fridge_profiles (
    device_id INTEGER PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
    profile TEXT NOT NULL,
    read_at TEXT NOT NULL
);
-- FX1: when Themi last heard from the fridge at all (a report or a push), and how.
CREATE TABLE fridge_heard (
    device_id INTEGER PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
    heard_at TEXT NOT NULL,
    how TEXT NOT NULL CHECK (how IN ('push', 'poll'))
);
