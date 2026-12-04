-- F76d (idea #320): whether a wanted weight is worth weighing at all. `skip`: why not
-- ("counted": used whole; "tiny": too little to matter), so no weighing task is made;
-- NULL to weigh. `weigh_at`: when the model was asked, so it's asked once.
ALTER TABLE gram_weights_meta ADD COLUMN skip TEXT CHECK (skip IN ('counted', 'tiny'));
ALTER TABLE gram_weights_meta ADD COLUMN weigh_at TEXT;
