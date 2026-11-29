-- RS3 (the Route Stops Plan): a stop on the way kept with the event, like where they'll leave
-- from: its kind ("gas"), the station's name and address, where it is, and the minutes there.
-- `stop_kind` '' means no stop. On a family-calendar event one person's stop is everyone's.
ALTER TABLE travel_plans ADD COLUMN stop_kind TEXT NOT NULL DEFAULT '';
ALTER TABLE travel_plans ADD COLUMN stop_name TEXT NOT NULL DEFAULT '';
ALTER TABLE travel_plans ADD COLUMN stop_address TEXT NOT NULL DEFAULT '';
ALTER TABLE travel_plans ADD COLUMN stop_lat REAL;
ALTER TABLE travel_plans ADD COLUMN stop_lon REAL;
ALTER TABLE travel_plans ADD COLUMN stop_minutes INTEGER NOT NULL DEFAULT 0;
