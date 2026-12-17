-- F101c (bug #351): Themi's own lines beside an action (the gas station found on the way, a
-- stop's leave times), shown on its card while it waits for a yes, and still there after.
ALTER TABLE pending_actions ADD COLUMN card_lines TEXT NOT NULL DEFAULT '';
