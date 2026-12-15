-- F84: how late `ends_at` may be, in seconds. A timer first seen at a 30-second read may have
-- been set a while before; one the range told Themi about as it changed is right to a few
-- seconds, so "turned off with 40 seconds left" and "ran out" can be told apart.
ALTER TABLE oven_kitchen_timers ADD COLUMN late_s INTEGER NOT NULL DEFAULT 60;
