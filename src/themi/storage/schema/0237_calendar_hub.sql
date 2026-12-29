-- IN5: an event read from any service. The UID is the same on every copy of an event, wherever
-- it is; `occurs` says which date of a repeating one it is (when it was first meant to start).
ALTER TABLE calendar_entries ADD COLUMN uid TEXT NOT NULL DEFAULT '';
ALTER TABLE calendar_entries ADD COLUMN occurs TEXT NOT NULL DEFAULT '';
-- 1: the same event as one of theirs at another service, which is shown instead.
ALTER TABLE calendar_entries ADD COLUMN second INTEGER NOT NULL DEFAULT 0;
