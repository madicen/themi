-- WS4: why a grocery is on the list, in a few words ("for Lasagna", "running low"); NULL when
-- someone just asked for it.
ALTER TABLE grocery_list ADD COLUMN reason TEXT;
