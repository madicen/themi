-- FX5: setting the fridge (express freeze, a set temperature, the fresh-air filter's mode).
-- Ask first; a rule can make it automatic.
INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('fridge_control', 'Change a setting on the fridge', 'family', 1, 2,
     '1970-01-01T00:00:00+00:00');
