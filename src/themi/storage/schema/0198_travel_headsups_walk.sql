-- PW1: the minutes between parking and being there (parking, the walk in, a person's time to
-- settle) a heads-up was timed with, so the wall's card says what the message said. 0 for
-- one sent before this.
ALTER TABLE travel_headsups ADD COLUMN walk_minutes INTEGER NOT NULL DEFAULT 0;
