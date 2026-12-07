# The family's LG fridge, as ThinQ Connect reports it

Read once on 2026-12-07 (FX1), on the Pi, with Michael's approval: `GET /devices/{id}/profile`
and `GET /devices/{id}/state` through the stored ThinQ token, the database opened read-only,
no other calls. Saved as LG sent them, with nothing to anonymise inside: neither answer
carries the device id or the alias. The device list said `DEVICE_REFRIGERATOR`, model
`2REF11EIDA__4`, alias "Refrigerator"; tests use their own id and alias.

- `profile.json`: what the fridge has, what each property allows (`mode` `r` read, `w`
  write), its ranges and its `notification.push` codes.
- `state.json`: what it reported then (door shut, set to 37°F, -2°F and 37°F, the water
  filter at 31%, the fresh-air filter at 0%, power save on).
