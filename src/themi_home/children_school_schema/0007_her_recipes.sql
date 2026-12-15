-- KS8: a recipe cooked with her on her recipe night, kept as hers ("Allie's recipe").
CREATE TABLE child_recipes (
    recipe_id INTEGER NOT NULL,
    child_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    made_at TEXT NOT NULL,
    PRIMARY KEY (recipe_id, child_id)
);
