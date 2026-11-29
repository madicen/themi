-- PD5: after Not there, when Themi looks at the parcel's tracking page once more; NULL
-- once it has (or when there's nothing to look at).
ALTER TABLE parcels ADD COLUMN follow_up_at TEXT;
-- PD5: Remind me, after Not there: a task for tomorrow at 9 am to ask the shop. A person's
-- own reminder, asked for with a tap, so it can be made automatic per person.
INSERT INTO action_categories (name, label, scope, max_tier, updated_at) VALUES
    ('parcel_remind', 'Add a reminder about a missing parcel', 'member', 2,
     '1970-01-01T00:00:00+00:00');
