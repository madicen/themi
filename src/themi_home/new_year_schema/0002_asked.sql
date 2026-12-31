-- NY7: the nights a child's guardians have heard that she asked whether it's really midnight
-- (once a night). What she said isn't kept.
CREATE TABLE new_year_asked (
    child_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    year INTEGER NOT NULL,
    PRIMARY KEY (child_id, year)
);
