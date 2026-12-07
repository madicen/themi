-- FD1: a food order (DoorDash and the like) is a parcel with kind 'food': one table, one
-- doorstep path. `service` is the delivery service's name ("DoorDash"), for FD2's words;
-- empty for a parcel. Food and parcels never join or fold into each other.
ALTER TABLE parcels ADD COLUMN kind TEXT NOT NULL DEFAULT 'parcel';
ALTER TABLE parcels ADD COLUMN service TEXT NOT NULL DEFAULT '';
