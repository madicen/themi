-- RS4: the stop on the way a heads-up was timed through ("Shell, Oak St"), its kind ("gas")
-- and the minutes at it, so the wall's card names it and its "there around" counts it,
-- without a lookup.
ALTER TABLE travel_headsups ADD COLUMN stop_name TEXT NOT NULL DEFAULT '';
ALTER TABLE travel_headsups ADD COLUMN stop_kind TEXT NOT NULL DEFAULT '';
ALTER TABLE travel_headsups ADD COLUMN stop_minutes INTEGER NOT NULL DEFAULT 0;
