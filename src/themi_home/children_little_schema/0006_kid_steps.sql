-- KL7: recipe steps a parent tagged as hers ("stir", "pour", "wash the vegetables"), kept by
-- the step's words so a cookbook sync keeps the tag while the step is unchanged. No record of
-- whether she did them.
CREATE TABLE little_kid_steps (
    recipe_id INTEGER NOT NULL,
    step_text TEXT NOT NULL,
    tagged_by INTEGER REFERENCES members(id) ON DELETE SET NULL,
    PRIMARY KEY (recipe_id, step_text)
);
