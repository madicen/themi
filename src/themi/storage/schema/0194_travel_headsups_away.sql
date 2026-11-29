-- RS1: a heads-up for a drive that starts at a stop on the way (the event before), not at
-- home: nobody at home needs its countdown, so the wall shows no card for it.
ALTER TABLE travel_headsups ADD COLUMN away INTEGER NOT NULL DEFAULT 0;
