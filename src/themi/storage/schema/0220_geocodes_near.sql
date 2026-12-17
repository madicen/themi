-- F101d (bug #350): "Safeway" was found on the map in Illinois. A name with no number or town
-- is looked for near home now, kept under "~safeway" with the address found; what the map said
-- for such names goes, as in 0113 (one still needed, "Denver", is looked up again).
ALTER TABLE geocodes ADD COLUMN address TEXT NOT NULL DEFAULT '';
DELETE FROM geocodes WHERE query_key NOT GLOB '*[0-9]*';
