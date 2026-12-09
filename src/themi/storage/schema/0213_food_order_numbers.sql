-- FD5: a food order's own number from its service (Safeway's order number), only to tie
-- that order's emails together; empty for DoorDash and for parcels. `number` stays a
-- carrier's tracking number, which PT5 and PD3 look up.
ALTER TABLE parcels ADD COLUMN order_number TEXT NOT NULL DEFAULT '';
