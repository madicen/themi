-- F98: the emoji a model picked for a title the household list has nothing for. One row per
-- title asked about; '' when it found none, so a title is asked about once.
CREATE TABLE item_emoji (
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,  -- whose model
    title TEXT NOT NULL,  -- `title_key`: lower case, single spaces
    emoji TEXT NOT NULL,
    picked_at TEXT NOT NULL,
    PRIMARY KEY (member_id, title)
);
CREATE INDEX item_emoji_title ON item_emoji (title);
