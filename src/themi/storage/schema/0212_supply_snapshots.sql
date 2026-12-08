-- VA4: one reading a day of what a device has left, kept 60 days, so "will it last the trip"
-- can be worked out from how fast it goes. Written by the feeders and the litter box, each
-- its own table; Trips only asks them (`Services.supply_sources`).

-- A feeder's food left in percent, when it reports one (`level`), else its word (`food`:
-- '', 'running low on food', 'out of food').
CREATE TABLE feeder_levels (
    device_id INTEGER NOT NULL REFERENCES devices (id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    level INTEGER,
    food TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (device_id, day)
);

-- A litter box's cleans of sani-solution left, and its lifetime count of cleans.
CREATE TABLE litter_counts (
    device_id INTEGER NOT NULL REFERENCES devices (id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    sani_left INTEGER,
    cycles INTEGER,
    PRIMARY KEY (device_id, day)
);
