-- SY4: how to say a word the reading voice doesn't know, in words that sound like it: 'allie' is
-- 'alley'. Typed by a grown-up on the Stories page.
CREATE TABLE stories_said_like (
    word TEXT NOT NULL PRIMARY KEY,
    said TEXT NOT NULL
);
