-- SY5: a story in a grown-up's own voice. `in_use`: played in place of Themi's voice. They're gone
-- when whoever it is leaves, and with the story.
CREATE TABLE stories_recorded (
    id INTEGER PRIMARY KEY,
    story TEXT NOT NULL UNIQUE,
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    in_use INTEGER NOT NULL DEFAULT 0
);

-- A sentence of it: 16-bit mono sound, encrypted. `sentence` is a fingerprint of the words that
-- were read, so a recording of other words is never played.
CREATE TABLE stories_recorded_parts (
    recording INTEGER NOT NULL REFERENCES stories_recorded (id) ON DELETE CASCADE,
    n INTEGER NOT NULL,
    sentence TEXT NOT NULL,
    sound BLOB NOT NULL,
    PRIMARY KEY (recording, n)
);
