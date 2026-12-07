-- F82d: the event a new-place question was about, so its words can be made again when it
-- goes (a question held overnight said "Today's" about yesterday's event).
ALTER TABLE walk_in_asks ADD COLUMN title TEXT NOT NULL DEFAULT '';
ALTER TABLE walk_in_asks ADD COLUMN location TEXT NOT NULL DEFAULT '';
ALTER TABLE walk_in_asks ADD COLUMN starts_at TEXT;
ALTER TABLE walk_in_asks ADD COLUMN ends_at TEXT;
