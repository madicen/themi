-- F75b (bug #318): before a wanted weight becomes a weighing task, the model is asked once
-- whether the guide has it under another name; when it was asked.
ALTER TABLE gram_weights_meta ADD COLUMN checked_at TEXT;
-- Who made an alias: the family (a button, same_ingredient) or Themi's check (`model`), and
-- the name as it was written, for the Guides page.
ALTER TABLE gram_aliases ADD COLUMN source TEXT NOT NULL DEFAULT 'family';
ALTER TABLE gram_aliases ADD COLUMN name TEXT;
