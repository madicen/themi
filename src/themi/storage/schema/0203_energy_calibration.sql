-- EM7: moments when someone showed how they were doing, with the band the model read just
-- before and the inputs that were on. Kept a year; for `themi energy check` only.
CREATE TABLE energy_calibration (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    kind TEXT NOT NULL,     -- stated, overwhelmed, session, burnout, sick
    shown TEXT NOT NULL,    -- low, medium, high, overwhelmed, finished, stopped, left, ...
    band TEXT NOT NULL,     -- the read just before: low, steady, some or good
    inputs TEXT NOT NULL,   -- JSON: the inputs that were on and saying something
    at TEXT NOT NULL
);
CREATE INDEX energy_calibration_member ON energy_calibration (member_id, at);
