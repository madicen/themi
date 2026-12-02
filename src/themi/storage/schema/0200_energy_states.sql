-- EM2a (the Themi Energy Model Plan): a state is a stretch of days, not a time of day.
-- Burnout and sick cap capacity, a break holds it; no state's hours teach the baseline.
CREATE TABLE energy_states (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('burnout', 'break', 'sick', 'away')),
    started_at TEXT NOT NULL,
    until TEXT,          -- when it ends by itself (a break, sick after 3 days); NULL: no end
    ended_at TEXT,       -- when it was ended
    reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX energy_states_member ON energy_states (member_id, started_at);
-- Burnout mode and breaks from before (Erin's burnout mode since 2026-11-11).
INSERT INTO energy_states (member_id, kind, started_at, until, ended_at, reason)
    SELECT member_id, 'burnout', started_at, NULL, ended_at, 'burnout mode' FROM burnout;
INSERT INTO energy_states (member_id, kind, started_at, until, ended_at, reason)
    SELECT member_id, 'break', started_at, until, ended_at, 'a break' FROM breaks;
