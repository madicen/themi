-- F101g (bug #354): a bare "Missing ingredients" tap put the flour on "bake the batter": a guess,
-- though the step links' own answer for that step has no such line. Those fixes are taken back.
UPDATE recipe_fixes SET undone_at = '2026-12-16T00:00:00+00:00'
WHERE undone_at IS NULL AND kind = 'links'
    AND note_id IN (SELECT id FROM cooking_notes WHERE chip = 'Missing ingredients' AND said = '')
    AND EXISTS (
        SELECT 1 FROM cooking_links l
        WHERE l.recipe_id = recipe_fixes.recipe_id
            AND json_type(l.data, '$."' || recipe_fixes.step_index || '"') = 'array'
            AND NOT EXISTS (
                SELECT 1 FROM json_each(recipe_fixes.data, '$.add') a
                JOIN json_each(l.data, '$."' || recipe_fixes.step_index || '"') b
                    ON a.value = b.value
            )
    );
