-- EM8a: what each proactive message was like, for receptivity (which kinds and shapes of
-- message land with each person), and a snoozed task done within a day ("acted, later").
ALTER TABLE prompt_outcomes ADD COLUMN part TEXT;          -- night, morning, afternoon, evening
ALTER TABLE prompt_outcomes ADD COLUMN length TEXT;        -- short, medium-length, long
ALTER TABLE prompt_outcomes ADD COLUMN phrasing TEXT;      -- plain or gentle
ALTER TABLE prompt_outcomes ADD COLUMN labelled INTEGER;   -- opened with a due label
ALTER TABLE prompt_outcomes ADD COLUMN buttons TEXT;       -- none, one, choice
ALTER TABLE prompt_outcomes ADD COLUMN tapped TEXT;        -- the button tapped, if one was
ALTER TABLE prompt_outcomes ADD COLUMN burst INTEGER;      -- another went in the 10 min before
ALTER TABLE prompt_outcomes ADD COLUMN acted_later INTEGER NOT NULL DEFAULT 0;
