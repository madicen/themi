-- FL6: a traveller with TSA PreCheck (or the like) clears security faster, which times a
-- departure.
ALTER TABLE flight_travellers ADD COLUMN precheck INTEGER NOT NULL DEFAULT 0;
