-- A second children's drop on the same night: the landing used to stay for good, whatever time was
-- set after it. `lands_from`: the setting's time when `lands_at` was noted, so another one set since
-- is a new drop. `landed_first`: when the night's first one landed, once there's another.
-- `again`: how many have landed before the one that's next; empty for none.
ALTER TABLE new_year_nights ADD COLUMN lands_from TEXT;
ALTER TABLE new_year_nights ADD COLUMN landed_first TEXT;
ALTER TABLE new_year_nights ADD COLUMN again INTEGER;
