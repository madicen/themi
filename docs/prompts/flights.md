# Flights: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| FL1 | Flights: the module, AirLabs and following a flight | Flights | [x] |

### FL1 · Flights: the module, AirLabs and following a flight
Status: [x] 2026-12-22
Depends on: PW5
Read first: the plan's "What Flights is", "Finding flights" and "Flight data"; the canvas's
Main board; `themi_google/travel.py`; `themi_google/parcels.py` (a module with a source).
- The Flights module in the Trips group (not a starter), requiring travel times. Its own
  migrations: `flights` (number, operating number, date, airports, use, who drives, last
  reading) and `travellers` (a member or a guest: name, pronouns, usually checks a bag, needs
  assistance, Global Entry), owned by the household.
- `FlightSource` and the AirLabs source: `flight` for today, `schedules` for a later date;
  readings parsed into fields; the checks in "Checking the data" (an arrival before or just
  after takeoff thrown away, codeshares followed by the operating flight); the call counter
  against 1,000 a month.
- The Flights page on More with the AirLabs key (`setting(...)`) and the followed flights.
- The `follow_flight` tool ("Mom's on UA 1532 Thursday, can you get her?") with its eval case;
  days worked out in code. It sends `flight_watching` with its buttons (checked bag,
  carry-on only, someone else is getting her, not a pickup).
**Energy:** a new kind, `flight_watching`, declared `receptivity`; nothing about energy yet
(the load comes in FL3); no switch.
Tests: AirLabs answers parsed (the probe's shapes); the bad codeshare row thrown away; the
counter stops at the limit; the tool's days; the buttons change the flight; the key redacted.
Scenario: Michael says Mom's on UA 1532 Thursday, and Themi confirms the flight and its
gate time.
Notes:
- Setup: `AIRLABS_API_KEY` is in Michael's local `.env` from the probe (2026-12-22). Flights
  isn't in the family template (as Parcels isn't): turn it on from Modules, with the key.
- Deviation: the key is the module's own setting (`FlightsSettings.airlabs_api_key`, a
  secret `env_field`, encrypted, on the Flights module's Modules page), not a household
  `setting(...)`: household settings can't hold a secret. The Flights page links to it and
  shows the month's calls.
- Deviation: no `schedules` call. A flight days away is read with `flight` (the nearest
  operation of the number) and moved to the day asked, its scheduled clock times only
  (`Reading.moved_by`, "usually due at..."); further than a week off says nothing. One call
  instead of a day's list for an airport.
- Tables: `flights`, `flight_travellers`, `flight_people` (who flies on which), `flight_told`
  (what was said once, and the leave time it was said with: FL2 measures moves from it).
  The last reading is kept as JSON in `flights.reading`.
- "Mom" says she (`RELATION_PRONOUNS`, the word itself, never a name); a name alone is they
  until someone says, and the Flights page sets a guest's pronouns and habits.
- Buttons go with one tap (a message's tokens are one group), so the bag reply offers the
  others again. "Someone else is getting her" asks who and sends the times to them here, not
  in FL3.
- `flight_moved` and `flight_cancelled` are declared now (FL2 sends them): `test_message_kinds`
  lists them among the at-once kinds.
