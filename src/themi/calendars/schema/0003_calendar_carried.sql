-- IN15: someone moving their calendar to another account. One row for each coming event (all of
-- a repeating one) on the old account, with where its copy is.
CREATE TABLE calendar_carried (
    id INTEGER PRIMARY KEY,
    old_account INTEGER NOT NULL REFERENCES linked_accounts(id) ON DELETE CASCADE,
    old_calendar TEXT NOT NULL,
    source TEXT NOT NULL,                         -- which event: its shared id, else its own
    old_event TEXT NOT NULL,
    old_uid TEXT NOT NULL DEFAULT '',
    new_account INTEGER NOT NULL REFERENCES linked_accounts(id) ON DELETE CASCADE,
    new_calendar TEXT NOT NULL DEFAULT '',
    new_event TEXT NOT NULL DEFAULT '',
    new_uid TEXT NOT NULL DEFAULT '',
    repeats INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL DEFAULT '',
    starts_at TEXT NOT NULL,
    -- waiting: to be copied; copied; left: not Themi's to copy; failed: it was refused;
    -- dropped: taken off the new calendar since. Going back: undoing (a copy), undone (only to
    -- take off), returning (made on the new one meanwhile).
    -- Finished: leaving, off, restoring (the old one's copy taken off, and Undo), stays
    state TEXT NOT NULL DEFAULT 'waiting',
    why TEXT NOT NULL DEFAULT '',                 -- for left: guests, fixed, repeats
    tries INTEGER NOT NULL DEFAULT 0,
    seen TEXT NOT NULL DEFAULT '',                -- its soonest date on the old one, hashed
    old_said TEXT NOT NULL DEFAULT '',            -- what each said when it was copied, hashed
    new_said TEXT NOT NULL DEFAULT '',
    changed_at TEXT NOT NULL,
    UNIQUE (old_account, old_calendar, source, new_account)
);

-- Someone's press is their own decision (requested), so it asks only when something else stages it
INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('calendar_carry', 'Copy a calendar to another account', 'member', 1, 2,
     '1970-01-01T00:00:00+00:00');
