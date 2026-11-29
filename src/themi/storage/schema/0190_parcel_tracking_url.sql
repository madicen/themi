-- PD1: the one link a shipping email gave for a parcel's tracking page (a redirect's
-- target when it had one), so PD2 can read that page for carriers with no API. No other
-- link from an email is kept.
ALTER TABLE parcels ADD COLUMN tracking_url TEXT NOT NULL DEFAULT '';
