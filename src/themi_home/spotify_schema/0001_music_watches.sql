-- MU1: "stop after this song". A watch waits for the song (or songs) to end, then pauses
-- their Spotify. At most one active watch a person; a new ask replaces it.
CREATE TABLE music_watches (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    track_uri TEXT NOT NULL,         -- the song being let finish now
    track_name TEXT NOT NULL,
    songs_left INTEGER NOT NULL,     -- songs still to finish, this one counted
    action TEXT NOT NULL DEFAULT 'stop',  -- stop, or move (MU3)
    device_name TEXT,                -- MU3: where to move it
    expected_end TEXT NOT NULL,      -- when this song should end, from the last read
    paused_since TEXT,               -- they paused it; dropped quietly after 2 hours
    status TEXT NOT NULL DEFAULT 'active',  -- active, done, cancelled, replaced, dropped
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX music_watches_active ON music_watches (member_id) WHERE status = 'active';
