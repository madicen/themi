-- KS1: the help library's school-age lines, for a library already seeded (a new one gets
-- them from the seed). From five, the family's real jobs she could own.
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'birds, bird feeder, feeder', 60, 216, 'She could fill the feeder and feed the birds.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'table, dinner', 60, 216, 'She could set the table for everyone.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'plants, water the', 60, 216, 'She could water the plants.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'bins, trash, garbage', 60, 108, 'With a grown-up: she could wheel the small bin out.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'bins, trash, garbage', 108, 216, 'She could take the bins out.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'recycling', 60, 216, 'She could sort the recycling.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'cage, bird cage', 108, 216, 'She could clean the bird cage.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'dishwasher', 60, 216, 'She could empty the dishwasher.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'towels', 60, 216, 'She could fold the towels.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'laundry, put away', 60, 216, 'She could put her own clean clothes away.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'cat, feed the cat, dog, feed the dog', 60, 216, 'She could feed the pets.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'vacuum', 84, 216, 'She could vacuum a room.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'bed, sheets', 60, 216, 'She could make her own bed.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'mail, post', 60, 216, 'She could bring the mail in.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'leaves, rake', 60, 216, 'She could rake the leaves.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'groceries, unpack', 60, 216, 'She could put the groceries away.', seeded_at, seeded_at FROM children_help_seeded;
INSERT INTO children_help (pattern, from_months, to_months, line, created_at, updated_at)
SELECT 'cook, dinner, lunch, breakfast', 72, 216, 'With a grown-up: she could wash and cut soft vegetables.', seeded_at, seeded_at FROM children_help_seeded;
