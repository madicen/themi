-- PT6b: what Themi has told a parcel's person about it, once each: a problem (by its kind,
-- so "attempted" then "held at the post office" is two), a signature needed on a day, and
-- delivered. Kept even when the person's setting is off, so turning it on later doesn't
-- bring old news.
CREATE TABLE parcel_told (
    parcel_id INTEGER NOT NULL REFERENCES parcels(id) ON DELETE CASCADE,
    what TEXT NOT NULL,
    told_at TEXT NOT NULL,
    PRIMARY KEY (parcel_id, what)
);
-- PT6b: Remind me, on a parcel problem's message: a task for the next morning. A person's
-- own reminder, asked for with a tap, so it can be made automatic per person.
INSERT INTO action_categories (name, label, scope, max_tier, updated_at) VALUES
    ('parcel_problem_remind', 'Add a reminder about a parcel with a problem', 'member', 2,
     '1970-01-01T00:00:00+00:00');
