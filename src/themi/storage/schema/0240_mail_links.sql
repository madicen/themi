-- IN11b: where a message opens on the web, from a service whose links can't be made from its id.
ALTER TABLE emails ADD COLUMN web_link TEXT NOT NULL DEFAULT '';
