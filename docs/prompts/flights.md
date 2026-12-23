# Flights: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| FL1 | Flights: the module, AirLabs and following a flight | Flights | [x] |
| FL2 | Flights: the watcher | Flights | [x] |
| FL4 | Flights: the pickup on the wall | Flights | [x] |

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

### FL2 · Flights: the watcher
Status: [x] 2026-12-22
Depends on: FL1
Read first: the plan's "Flight data" (When Themi checks) and "When Themi speaks".
- A job on `themi.clock` that checks each followed flight on the plan's schedule (6 hours, 30
  minutes, 10 in the air, until at the gate), keeping the last good reading and when it was
  read; past 800 calls in a month only today's flights every 15 minutes; at 1,000 it stops
  and says so once.
- `flight_moved` when the leave time moves 15 minutes or more (smaller moves fold in), and
  `flight_cancelled` at once for a cancellation or a diversion. Calls on the usage card.
**Energy:** two new kinds, `flight_moved` and `flight_cancelled`, `receptivity`, sent at once,
not held by burnout. No switch.
Tests: the schedule by phase on a frozen clock; a 10-minute slip folded, a 20-minute one sent;
cancelled and diverted; a failed call keeps the last reading; the monthly limits.
Scenario: Mom's flight slips 55 minutes over a morning, and Michael gets one message.
Notes:
- `flights.watch` runs every 2 minutes and asks only the flights that are due
  (`phase_every`). A provisional reading (another day's, moved) is asked every 6 hours, or
  every 30 minutes within the day. A pickup stops at the gate time; a drop-off and our own
  flight stop once airborne. A flight is `done` 3 hours past the gate (or takeoff).
- The move is measured from the time last said (`flight_told` "said"), set when
  `flight_watching` goes and when a button changes the times. FL3 and FL6 give the leave
  time through `FlightWatch.leave_times`; until then it's the gate time, or the departure.
- A move about a flight more than a day off goes as `flight_watching` (held through the night),
  not as the at-once `flight_moved`.
- "Landed" counts with the plane at or below 50 m, or on a second reading that agrees.
- "Tell me the new flight" asks for it in words; the model's `follow_flight` follows it.
  Rebooking from email is FL5's.
- The out-of-calls message goes once a month to each person, from the first flight that
  hits the limit.

### FL4 · Flights: the pickup on the wall
Status: [x] 2026-12-22
Depends on: FL3
Read first: the plan's "The wall"; the canvas's Wall-Pickup board; the Wall Alerts Plan.
- The pickup card in Today: title, flight and route, the driver, a plain status chip, the
  progress bar, the three tiles (at the gate, out, leave); cancelled as dashes with what's
  known. Teal for a pickup.
- "Flights we're following" beside Today, two weeks ahead.
- The out-the-door countdown takes over at the leave time, as for any event.
**Energy:** none. No new stream or kind.
Tests: each status; the "was 3:40" note; a guest's card shows only name, flight and times;
no energy score; light and dark.
Notes:
- Deviation: the pickup card is at the top of the Together column (a module's card,
  `WallPart.card`), not inside the Today card: Today is the calendar's own. "Flights we're
  following" is under it in the same part, for the next two weeks; a flight further off is
  on the Flights page.
- The chip's words: On time, About N min late/early (from 10 minutes, rounded to 5), In the
  air, Landed, At the gate, Diverted, Cancelled, Not checked yet. "was 3:40" when the gate
  time is 5 minutes or more off the schedule's. No position words ("Over Nevada"): that
  needs a place lookup for the plane, left for later.
- The countdown is travel's own leave card from the pickup's heads-up (FL3), with no change
  to the wall. Its title shows only when the driver shares calendar details, as for any event.
- The drop-off (purple) and our flight (orange) tints are in `wall.css` now; their cards
  come with FL6 and FL7.
- On the phone's Together page too (`on_phone`).
