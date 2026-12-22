-- BO10: what the wall's "Up for something?" offered today, oldest first. "Not now" deletes them.
CREATE TABLE burnout_offers (
    id INTEGER PRIMARY KEY,
    burnout_id INTEGER NOT NULL REFERENCES burnout (id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    offered_at TEXT NOT NULL
);
CREATE INDEX burnout_offers_burnout ON burnout_offers (burnout_id, day);
