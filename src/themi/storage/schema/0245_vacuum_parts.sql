-- F115: checking off a vacuum part's task resets its counter on the robot.
INSERT INTO action_categories (name, label, scope, max_tier, updated_at) VALUES
    ('vacuum_part', 'Reset a vacuum part''s counter, once someone''s replaced or cleaned it',
     'family', 2, '1970-01-01T00:00:00+00:00');

-- Parts already worn at the first read were kept as the starting point, and nobody was told.
-- Only the ones with a chore stay kept, so the next read tells the rest.
UPDATE vacuum_states SET parts = (
    SELECT json_group_object(p.key, p.value) FROM json_each(vacuum_states.parts) AS p
    WHERE EXISTS (
        SELECT 1 FROM vacuum_problems v
        WHERE v.device_id = vacuum_states.device_id
          AND v.problem = 'part:' || p.value AND v.gone_at IS NULL
    )
);
