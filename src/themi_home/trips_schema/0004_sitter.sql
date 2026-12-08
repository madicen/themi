-- VA9: each animal's list on or off for a trip (off: it's boarding or with a friend).
CREATE TABLE trip_animals (
    trip_id INTEGER NOT NULL REFERENCES trips (id) ON DELETE CASCADE,
    animal TEXT NOT NULL,
    home INTEGER NOT NULL,
    PRIMARY KEY (trip_id, animal)
);

-- VA9: the pet-sitter's ticks, one a day an item; a device's own tick has by_device set.
CREATE TABLE sitter_ticks (
    trip_id INTEGER NOT NULL REFERENCES trips (id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    item TEXT NOT NULL,  -- "animal|item", as the list has it
    by_device INTEGER NOT NULL DEFAULT 0,
    at TEXT NOT NULL,
    PRIMARY KEY (trip_id, day, item)
);
