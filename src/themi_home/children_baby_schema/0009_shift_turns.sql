-- HH8: whose night it is in a standing pattern, for any number of guardians, in the order they
-- chose. A pattern without rows here (made before) is its first_id and second_id.
CREATE TABLE baby_shift_turns (
    pattern_id INTEGER NOT NULL REFERENCES baby_shift_patterns(id) ON DELETE CASCADE,
    turn INTEGER NOT NULL,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    PRIMARY KEY (pattern_id, turn)
);
