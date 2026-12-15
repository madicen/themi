-- F83e (bug #338): a "Missing ingredients" tap put a whole recipe's lines on one of its steps
-- ("Melt the butter" with all nine). Those fixes are taken back: the step's own links show now.
UPDATE recipe_fixes SET undone_at = '2026-12-15T00:00:00+00:00'
WHERE undone_at IS NULL AND kind = 'links'
    AND note_id IN (SELECT id FROM cooking_notes WHERE chip = 'Missing ingredients' AND said = '')
    AND EXISTS (
        SELECT 1 FROM recipes r
        WHERE r.id = recipe_fixes.recipe_id
            AND json_array_length(r.steps) > 1
            AND json_array_length(r.ingredients) > 1
            AND json_array_length(recipe_fixes.data, '$.add') >= json_array_length(r.ingredients)
    );
