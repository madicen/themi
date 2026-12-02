-- EM6 (the Themi Energy Model Plan): the read when each message went, for residuals, and the
-- learned modifiers: a running mean of residuals per person and condition.
ALTER TABLE prompt_outcomes ADD COLUMN capacity REAL;      -- internal only, never shown
ALTER TABLE prompt_outcomes ADD COLUMN capacity_band TEXT; -- low, steady, some or good
CREATE TABLE energy_modifiers (
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    condition TEXT NOT NULL,
    mean REAL NOT NULL,
    n INTEGER NOT NULL,
    days INTEGER NOT NULL,
    last_day TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (member_id, condition)
);
