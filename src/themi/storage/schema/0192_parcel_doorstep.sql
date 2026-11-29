-- PD4: the wall's doorstep alert. `collected_at`: someone tapped Got it (the parcel was
-- found). `missing_at`: someone tapped Not there; PD5 follows it up. A parcel keeps
-- status 'delivered' either way, so nothing can move it back.
ALTER TABLE parcels ADD COLUMN collected_at TEXT;
ALTER TABLE parcels ADD COLUMN missing_at TEXT;
