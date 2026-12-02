-- F70c (bug #306): the calendar a heads-up's event is on, so the wall's leave card shows that
-- calendar's colour and name (as its chip on the week ahead), not the colour of whoever the
-- heads-up went to. '' for one sent before this: the card keeps the people's colour.
ALTER TABLE travel_headsups ADD COLUMN calendar_id TEXT NOT NULL DEFAULT '';
