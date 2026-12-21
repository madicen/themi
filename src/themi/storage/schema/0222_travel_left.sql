-- F108: they've said they're leaving (or have left) for this event: no heads-up, no card on the
-- wall. Said before the heads-up went, the row is written then, so none goes.
ALTER TABLE travel_headsups ADD COLUMN left_at TEXT;
