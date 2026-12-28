# LG ThinQ payloads (30)

Payloads in the shapes LG's ThinQ Connect API sends: the `response` of `GET /devices` and
`GET /devices/{id}/state`, and MQTT push messages. They follow LG's developer docs and its
SDK (`thinqconnect` 1.0.x, read 2026-10-31); they aren't captures from the family's own
appliances. When the real washer and dryer are linked, a captured payload that differs
belongs here, with a test.

`washer_profile.json` and `dryer_profile.json` are real: the family's own machines' profiles
(`GET /devices/{id}/profile`), read on 2026-12-27 for F114d. They have no ids in them.
