-- FX6: the fridge not heard from for 2 hours (lost power or Wi-Fi): told once per outage,
-- and one line when it's back. Kept 30 days.
CREATE TABLE fridge_outages (
    id        INTEGER PRIMARY KEY,
    device_id INTEGER NOT NULL,
    heard_at  TEXT NOT NULL,      -- when it was last heard from, before going quiet
    told_at   TEXT NOT NULL,
    back_at   TEXT,
    told      TEXT NOT NULL DEFAULT '[]'  -- member ids told, for the back line
);
CREATE INDEX fridge_outages_open ON fridge_outages (device_id, back_at);
