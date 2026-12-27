-- CH1, CH2: which surface a message is for or went to ("telegram", "web_chat"...). NULL on one
-- still to go: the person's own surface when it goes. Old rows stay NULL: their number says.
ALTER TABLE outbox ADD COLUMN surface TEXT;
-- CH2: a message on a page is nobody's to answer until the page has shown it to them.
ALTER TABLE prompt_outcomes ADD COLUMN unseen INTEGER NOT NULL DEFAULT 0;
-- CH2: "Where Themi writes to you first". NULL: a phone's, then the website, then the wall.
ALTER TABLE members ADD COLUMN first_surface TEXT;
