-- PD2: reading a parcel's tracking page. `page_hash`: the last page text read, so an
-- unchanged page costs no model call. `page_failures`: looks running that got nothing;
-- at 3 the parcel goes back to email alone. `tracking_hosts`: sites whose pages need a
-- browser (Tavily's render) to show anything, so later looks skip the plain fetch.
ALTER TABLE parcels ADD COLUMN page_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE parcels ADD COLUMN page_failures INTEGER NOT NULL DEFAULT 0;
CREATE TABLE tracking_hosts (
    host TEXT PRIMARY KEY,
    needs_render INTEGER NOT NULL DEFAULT 0,
    seen_at TEXT NOT NULL
);
