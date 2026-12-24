-- FL5: what Flights has looked at once, so it's never read or offered twice: an email
-- ("email:123") or a calendar event's flight ("event:<event id>:UA1532"). `found`: what was
-- found there, as JSON, for the offer's buttons (empty when nothing was).
CREATE TABLE flight_seen (
    key TEXT PRIMARY KEY,
    found TEXT NOT NULL DEFAULT '',
    at TEXT NOT NULL
);
