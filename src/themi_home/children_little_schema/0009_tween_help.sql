-- KT2: the help library's house jobs from nine, for a library already seeded (a new one
-- gets them from the seed): laundry start to finish, a weekly clean.
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'washer, wash, laundry', 108, 216, 'She could run a load of laundry, start to finish.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'weekly clean, bathroom, clean the bathroom', 108, 216, 'She could do the weekly clean of the bathroom sink, mirror and floor.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'dishes, wash up', 108, 216, 'She could wash the dishes.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'cook, dinner', 108, 216, 'She could cook a simple dinner, with you nearby.', seeded_at, seeded_at FROM children_help_seeded;
