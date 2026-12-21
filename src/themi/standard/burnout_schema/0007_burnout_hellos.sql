-- BO8: a hello to someone who's been resting for weeks, and to whoever's been carrying more.
CREATE TABLE burnout_hellos (
    burnout_id INTEGER NOT NULL REFERENCES burnout (id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members (id) ON DELETE CASCADE,
    sent_at TEXT NOT NULL,
    PRIMARY KEY (burnout_id, member_id, sent_at)
);
