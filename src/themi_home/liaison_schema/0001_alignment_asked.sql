-- HH10: who a shared question is for, each asked on their own surface, or (`outbox_id` NULL) in
-- the family group with the others. A question from before has no rows: everyone in the group.
CREATE TABLE alignment_asked (
    item_id INTEGER NOT NULL REFERENCES liaison_items(id) ON DELETE CASCADE,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    outbox_id INTEGER,
    PRIMARY KEY (item_id, member_id)
);
CREATE INDEX alignment_asked_outbox ON alignment_asked (outbox_id);
