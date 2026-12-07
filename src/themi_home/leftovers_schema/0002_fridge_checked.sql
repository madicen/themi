-- FR5: when Themi asked about an item past its best-by day ("Still there?"), so it asks once.
ALTER TABLE fridge_items ADD COLUMN checked_at TEXT;
