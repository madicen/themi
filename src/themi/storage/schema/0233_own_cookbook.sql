-- TP11: a recipe book Themi keeps itself, with no Google Doc. Its recipes' keys start "own:".
ALTER TABLE recipe_books ADD COLUMN own INTEGER NOT NULL DEFAULT 0;
