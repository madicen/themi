-- VA8: an all-day event at a place, offered once as a trip.
CREATE TABLE trip_offers (
    key TEXT PRIMARY KEY,  -- the event: calendar and event id, or its title and first day
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    location TEXT NOT NULL,
    leaves_on TEXT NOT NULL,
    back_on TEXT NOT NULL,
    going TEXT NOT NULL,  -- JSON member ids whose calendars have it
    offered_at TEXT NOT NULL,
    answer TEXT CHECK (answer IN ('yes', 'no'))
);

-- VA8: where the trip is, found once, and the latest forecast there.
CREATE TABLE trip_places (
    trip_id INTEGER PRIMARY KEY REFERENCES trips (id) ON DELETE CASCADE,
    lat REAL,
    lon REAL,
    forecast TEXT,
    fetched_on TEXT
);
