-- F112a: the leg followed, by its airports' codes ('' until it's known): a flight number can be
-- several flights a day, and a reading of another leg is never this flight's.
ALTER TABLE flights ADD COLUMN dep TEXT NOT NULL DEFAULT '';
ALTER TABLE flights ADD COLUMN arr TEXT NOT NULL DEFAULT '';
