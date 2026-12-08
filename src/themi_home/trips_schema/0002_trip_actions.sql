-- VA6: perishables off the grocery list while away; always asks (a yes each trip).
-- VA7: the vacuum's runs while the house is empty, agreed once per trip.
INSERT INTO action_categories (name, label, scope, tier, max_tier, updated_at) VALUES
    ('trip_groceries_off', 'Take perishables off the grocery list before a trip', 'family',
     1, 2, '1970-01-01T00:00:00+00:00'),
    ('trip_vacuum', 'Run the vacuum while everyone''s away', 'family', 1, 2,
     '1970-01-01T00:00:00+00:00');
