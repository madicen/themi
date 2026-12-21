-- BO6a: what each person wants for the days they're running on empty, made on a good one.
CREATE TABLE burnout_plan (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    part TEXT NOT NULL,  -- 'me', 'partner', 'short' or 'rest'
    words TEXT NOT NULL,  -- a chore, a routine or one of its steps, as they'd say it
    short TEXT NOT NULL DEFAULT ''  -- its short version ("one load, unfolded")
);
CREATE INDEX burnout_plan_member ON burnout_plan (member_id);
-- The first guess is made once, and the page is offered once.
CREATE TABLE burnout_plans (
    member_id INTEGER PRIMARY KEY REFERENCES members (id) ON DELETE CASCADE,
    made_at TEXT,
    offered_at TEXT,
    seen_at TEXT
);
-- The round of a repeating chore the partner was told about: later ones nudge as any chore.
ALTER TABLE burnout_carried ADD COLUMN round TEXT;
