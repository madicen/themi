-- F107: a button on the range while a timer that ran out shows on the wall: whoever pressed it
-- is at the oven. `fired_at` on Themi's own row says the oven beeped for it (`done_at` alone may
-- be one cleared, or let go for the next).
ALTER TABLE oven_kitchen_timers ADD COLUMN silenced_at TEXT;
ALTER TABLE oven_timers ADD COLUMN fired_at TEXT;
ALTER TABLE oven_timers ADD COLUMN silenced_at TEXT;
