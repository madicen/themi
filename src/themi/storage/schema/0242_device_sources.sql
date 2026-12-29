-- IN16c: every way a machine can be read, one row each: the maker's own service, or a hub that
-- has it too. `devices` keeps the chosen one's provider and id; the others stay linked, unread.
CREATE TABLE device_sources (
    id INTEGER PRIMARY KEY,
    -- NULL until an admin says whether it's a machine the household already has
    device_id INTEGER REFERENCES devices(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    external_id TEXT NOT NULL,
    name TEXT NOT NULL,                           -- as this service has it
    appliance TEXT,
    credentials BLOB,                             -- encrypted
    created_at TEXT NOT NULL,
    UNIQUE (provider, external_id)
);
CREATE INDEX device_sources_device ON device_sources (device_id);
INSERT INTO device_sources (device_id, provider, external_id, name, appliance, credentials, created_at)
SELECT id, provider, external_id, name, appliance, credentials, created_at FROM devices;
