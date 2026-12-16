-- ST4: "look for vegan recipes first" is a household setting now (WebRecipesSettings), on
-- Settings and the module's page like the rest. It was the cookbook's `diet` column, set on
-- the Recipes page: a household that had turned it off keeps it off. The column isn't read.
INSERT OR IGNORE INTO household_settings (module, key, value, updated_at)
SELECT 'web_recipes', 'vegan', 'false', COALESCE(updated_at, '1970-01-01T00:00:00+00:00')
FROM recipe_books WHERE id = 1 AND diet = '';
