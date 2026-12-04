-- F73d (Michael, 2026-12-03): the oven's cook time (a timed bake set on the range) is
-- followed like its kitchen timer, for either oven. `what`: "Bake 350°F", from the reading
-- when it started.
ALTER TABLE oven_kitchen_timers ADD COLUMN kind TEXT NOT NULL DEFAULT 'timer';
ALTER TABLE oven_kitchen_timers ADD COLUMN what TEXT NOT NULL DEFAULT '';
