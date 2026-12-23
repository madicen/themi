-- WS18: the lines of a guide read from a photo or a PDF that were hard to make out, one a
-- line, for the Guides page to point at. Empty when it was typed, or when it's been edited.
ALTER TABLE guides ADD COLUMN unclear TEXT NOT NULL DEFAULT '';
