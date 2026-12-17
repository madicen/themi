-- CK17: the stages this session has been to (gather, prep, cook), since any of them can be
-- jumped to and gone back to: Themi says a stage's line once, and prep worked out to nothing
-- isn't worked out again.
ALTER TABLE cooking_sessions ADD COLUMN reached TEXT NOT NULL DEFAULT '[]';
