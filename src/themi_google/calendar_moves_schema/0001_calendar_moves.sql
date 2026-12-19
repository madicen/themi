-- MV1: an event moved to another calendar, from its card on the wall. A tap is the person's
-- own decision (requested), so the category asks only when something else stages one.
INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('calendar_move', 'Move an event to another calendar', 'member', 1, 2,
     '1970-01-01T00:00:00+00:00');

-- Each move, for Undo and the audit: ids, calendars, the part moved ('one', 'this' or
-- 'following') and a series' old rules when it was cut short. Never titles, notes or guests.
-- `carried`: what was made on the new calendar besides (a new series first, then one-offs).
-- `back_event`: the event's id once Undo put it back, when that's a new one.
CREATE TABLE calendar_moves (
    id INTEGER PRIMARY KEY,
    action_id INTEGER NOT NULL UNIQUE,
    at TEXT NOT NULL,
    by_member INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    from_wall TEXT NOT NULL DEFAULT '',
    part TEXT NOT NULL CHECK (part IN ('one', 'this', 'following')),
    from_account INTEGER NOT NULL,
    from_calendar TEXT NOT NULL,
    from_event TEXT NOT NULL,
    to_account INTEGER NOT NULL,
    to_calendar TEXT NOT NULL,
    to_event TEXT NOT NULL,
    old_rules TEXT NOT NULL DEFAULT '',
    carried TEXT NOT NULL DEFAULT '',
    undone_at TEXT,
    back_event TEXT NOT NULL DEFAULT ''
);
