# Food deliveries: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| FD1 | Food deliveries: a drop-off email makes a delivered food order | Food deliveries | [x] 2026-12-06 |
| FD2 | Food deliveries: the food card on the wall, and Not there | Food deliveries | [x] 2026-12-06 |
| FD3 | Food deliveries: on its way, from the order confirmation | Food deliveries | [x] 2026-12-06 |
| FD5 | Food deliveries: a Safeway order from its emails | Food deliveries | [x] 2026-12-09 |
| FD6 | Food deliveries: the groceries card, and Not there for Safeway | Food deliveries | [x] 2026-12-09 |
| FD4 | Food deliveries: on the frame | Food deliveries | [x] 2026-12-22 |
| FD7 | Food deliveries: a Safeway order on the frame | Food deliveries | [x] 2026-12-22 |

Design source: this section, building on the doorstep alert in the [Themi Parcel Lookup and
Doorstep Plan](https://claude.ai/artifact/U4tSzd55jRRNPauAdyaFsN) ("The doorstep alert",
"Not there: the follow-up"). There is no plan of its own; where this section and the PD plan
differ for a food order, this section wins. On 2026-12-06 Michael asked for the wall's
doorstep alert when a DoorDash order arrives. The Pi's mail (kept since 2026-10-20) shows
DoorDash sends two emails per order, both from `no-reply@doordash.com`, and triage sorts both
as `receipt` with no parcels, so the wall never hears of them:

- at ordering: "Order Confirmation for Michael from Chipotle Mexican Grill", with "The
  estimated delivery time for your order is 6:03 PM - 6:17 PM";
- at drop-off: "Details of your no-contact delivery from Chipotle Mexican Grill", with "Your
  Dasher, … dropped off your no-contact order", a link to the drop-off photo, and "you can
  contact your Dasher through the DoorDash app up to 30 minutes after they dropped it off".
  On 2026-12-05 it came at 6:18 pm, at the end of the window. Six orders since 2026-10-27
  (Chipotle, Sweetgreen, Tane Vegan Izakaya), every one no-contact.

The other services: the Pi has no Uber Eats, Instacart or Grubhub order emails (one Grubhub
terms update), and their delivered emails' wording couldn't be confirmed from their help pages.
So DoorDash gets an exact rule, and the rest are left to the triage model, accepted only from
a known delivery service's sender. A hand-it-to-me DoorDash order's email hasn't been seen;
the rule allows "Details of your delivery from …" as a guess (FD4 checks it with a real one).
Michael approved the card's words on 2026-12-06 ("Dinner's here!", "From Chipotle Mexican
Grill"). The prefix is FD.
Rules every FD prompt keeps:

- A food order is a parcel with `kind = 'food'`: one table, one doorstep path. Food and
  parcels never join or fold into each other.
- Only the restaurant's name reaches the wall: never the items, the total, the Dasher's
  name, the address or the photo link.
- An email's text reaches the model only inside its delimited data block, as triage does
  today. The DoorDash rule reads only the sender and the subject (and, from FD3, the
  confirmation's one sentence with the delivery time, by a fixed pattern in code).
- The order's spending is untouched: the emails stay `receipt`, and expenses keep reading them.
- Messages go through the outbox; time comes from `themi.clock`; the default run makes no
  network calls. Fixtures are the real emails anonymised (name, address, Dasher, links), in
  `tests/fixtures/food_emails/`, each saying where its shape came from.

Safeway (FD5 to FD7, added 2026-12-09). Michael asked what it would take for Themi to notice
a Safeway delivery. Safeway isn't covered by FD1 to FD3: its sender isn't in `SERVICES`, so
even the model's `food` flag is dropped, and its wording isn't DoorDash's. The dev copy of
the Pi's mail (`data/dev-prod/themi.db`, to 2026-11-04) has one whole delivery, Erin's order
of 2026-11-03, four emails from `safeway@p.safeway.com`, each with the order number:

- "Your delivery order has been placed." (10:04 pm the night before; `confirmation`), with
  "Delivery Date & Time Tuesday, November 03, 2026 9:00 AM - 10:00 AM";
- "Your delivery order is ready!" (7:44 am; `receipt`), "Your order will arrive today.", the
  same line written "Tuesday November 03, 2026 9:00 AM - 10:00 AM";
- "Your Safeway order is on its way" (9:12 am; `confirmation`), "Tuesday, Nov 03, 2026 9:00
  AM - 10:00 AM";
- "Your order has been delivered!" (9:44 am; `receipt`), "Your order was delivered at 9:44
  AM." It came within a minute of the time it states.

Also from Safeway: "Your recent Safeway online order #193607358" (2026-10-21, a rating of an
order four days earlier; nothing at the door), and Albertsons' sign-in codes from
`groceries.albertsons.com`. The footer says the emails may also come from `status.safeway.com`.
No pickup, cancellation or changed-time email has been seen. Every email gives Safeway's
customer support number, 1-877-505-4040.

For a Safeway order the rules above hold, with these differences:

- The store's name ("Safeway") reaches the wall, as a restaurant's does: never the items, the
  total, the address, the driver or the order number.
- The Safeway rule reads the sender, the subject and, by fixed patterns in code, three
  things in the body: the order number, the "Delivery Date & Time" line and the "delivered
  at" sentence. The order number is kept only to tie the four emails together. It is never
  shown or given to a model.
- Safeway is rule-only: the model's parcels from a Safeway sender (food or not) are always
  dropped, so a rating or promotion email never makes a card.

### FD1 · Food deliveries: a drop-off email makes a delivered food order
Status: [x] 2026-12-06
Depends on: PD4, PD5
Read first: this section's opening; `themi_google/deliveries.py` (`on_verdict`, `record`,
`_numberless_target`, `_fold`, `news`, `on`, `at_the_door`); `triage.py`'s parcels paragraph
and schema; `parcel_words.py`'s chat answer (line ~229); `parcel_reread.py`.
- Migration: `parcels.kind TEXT NOT NULL DEFAULT 'parcel'` (`parcel` or `food`) and
  `parcels.service TEXT NOT NULL DEFAULT ''` ("DoorDash", for FD2's words). `Fact` and
  `Parcel` carry both.
- `themi_google/food_orders.py`: `SERVICES`, a sender's domain to the service's name:
  doordash.com DoorDash; ubereats.com and uber.com Uber Eats; grubhub.com Grubhub;
  seamless.com Seamless; postmates.com Postmates; trycaviar.com Caviar; instacart.com
  Instacart; gopuff.com Gopuff. Subdomains count (`messages.doordash.com`).
- The DoorDash rule: from doordash.com with the subject `Details of your (no-contact )?delivery
  from (?P<shop>.+)` is a food order delivered at the email's `received_at`, its shop the
  restaurant's name (`MAX_SHOP`). It's applied in `Deliveries.on_verdict` whatever the model
  said, and the model's parcels for that email are dropped, so an order is never counted twice.
- The model fallback, for the other services: the triage prompt's parcels paragraph gains one
  sentence: a food or grocery order from a delivery service that says it was dropped off or
  delivered is a parcel (shop: the restaurant or store; status: delivered; `food`: true). The
  schema's parcel item gets `food` (boolean). `on_verdict` takes `food` only from a sender in
  `SERVICES` and only with status `delivered`; otherwise that parcel is dropped (no food
  orders from a restaurant's own email yet). The service name comes from the sender's domain.
- Food never mixes with parcels: `_numberless_target` and `_fold` match within a kind only.
  A food order goes the day after it was delivered (not `KEEP_DELIVERED`).
- Until FD2, nothing shows a food order: `at_the_door`, `news` (the wall's note, the morning
  line), `on`, the chat's parcels answer and PD3's looks all leave `kind = 'food'` out. (FD2
  gives the wall its own card. Nothing else shows food orders.)
- `parcels_again` (PD1, last month read again) may make old food orders. They're delivered
  long ago and never shown. A test says so.
Tests: the drop-off fixture becomes one food order (shop, delivered, at the email's time,
service DoorDash) with no model call needed for it; every DoorDash subject on the Pi since
2026-10-20 (promotions, confirmations, drop-offs: read them read-only from `emails` and copy
them into the test) gives exactly the six drop-offs; a model verdict saying DoorDash's drop-off is a parcel doesn't make
a second one; a scripted Uber Eats delivered email (an invented fixture, marked as invented)
with `food` makes a food order, the same verdict from an unknown sender makes none, and
`food` with status `on_the_way` makes none; a Chipotle food order and a numberless parcel
from a carrier on the same day stay two rows; `news`, `on`, the morning line, the chat answer
and `at_the_door` leave food out; the drop-off email's category stays `receipt`.
Energy: none new. What a drop-off says: a meal came, not who is tired or how receptive; the
spend already reaches expenses, and the takeout kind (EM2b, receptivity) stays the only energy
input about takeout. Whose: the account's member. No `services.energy` push, no switch, no
kinds-table row, no new outbox kind.

Notes:
- Migration 0207: `parcels.kind` ('parcel' or 'food') and `parcels.service`. The rule and
  `SERVICES` are in `themi_google/food_orders.py`; `Deliveries.on_verdict` applies the rule
  first and then returns, so the model's parcels for a drop-off email are never kept.
- `Deliveries.parcels()` now gives parcels only by default (`kind=None` for both, `"food"`
  for food orders); with `ids` it gives any kind. So `news`, `at_the_door`, the chat's
  `parcel_status`, the wall's Not there note and PD5's lookups leave food out without
  changes of their own; `on()` filters in its SQL.
- The rule runs in a verdict listener, so a drop-off waits for triage's model call: with no
  model reachable the email stays pending (as all mail does), and after `MAX_ATTEMPTS` the
  fallback verdict still reaches the listener. Fine for now; FD4 times the lag on the frame.
- A food order is deleted a day after its drop-off (`KEEP_FOOD`), in `_clean_up`. So PD1's
  "last month read again" never keeps an old one.
- The model's `food` is parsed as `"1"` or `""` in the parcel dict (it stays `dict[str, str]`).
- Tests changed: `test_deliveries.py`'s schema test lists `food` and checks the prompt's new
  sentence; `test_a_parcel_needs_a_shop_and_a_known_status` expects `"food": ""` in
  `parse()`'s dict (the new field, nothing loosened).
- Fixtures: `tests/fixtures/food_emails/` (README says where each came from; the Uber Eats
  one is invented and marked so).

### FD2 · Food deliveries: the food card on the wall, and Not there
Status: [x] 2026-12-06
Depends on: FD1
Read first: `themi_home/wall_alerts.py` (`parcel_alerts`, `_came_line`, `answer_parcel`,
`ranked`); `themi_home/wall_view.py` (~line 629, the doorstep alerts);
`themi_google/parcel_follow_up.py`; `parcel_words.py`; PD4's and PD5's Notes.
- `Deliveries.food_at_the_door(since, now)`: food orders delivered in the last 2 hours,
  since the wall's last wake, not answered. A drop-off while the wall sleeps never shows (cold
  food at the morning wake helps nobody).
- Its own card, key `food`, kind `parcel` (its look, its blue, the `doorstep` scene), apart
  from the parcels card, so Got it on dinner doesn't answer for a box:
  - label "At the front door"; numerals by the drop-off's local time: before 11:00
    "Breakfast's here!", before 16:00 "Lunch is here!", otherwise "Dinner's here!"; title
    "From Chipotle Mexican Grill"; sub "Dropped off at 6:18."
  - two orders: a row each ("From Chipotle Mexican Grill", "Dropped off at 6:18.", Not there)
    and "Got them both", as the parcels card does.
  - buttons Got it (sets `collected_at`) and Not there (one order), through the existing
    `POST /wall/alert` and `answer_parcel`.
  - the "Parcel's here" trill, once per arrival, following Alert sounds as PD4's does.
  - shows until a tap, 2 hours after the drop-off, or the wall's bedtime.
  - ranked below a fired kitchen timer and leaving, above a running timer and the parcels card
    (renumber `rank` if needed, and say so in Notes).
- Not there on a food order (PD5's listener, branching on `kind`): the 20-second "looking"
  card says "I'll let Michael know" (the person whose email it came from) and "The Dasher can
  be messaged in the DoorDash app until 6:48." (drop-off + 30 min, DoorDash only; other
  services: "You can reach them in the Uber Eats app."). One message through the outbox (kind
  `parcels`, normal urgency): "The Chipotle Mexican Grill order isn't at the door. You can
  message the Dasher in the DoorDash app until 6:48; after that, DoorDash support can help."
  with one button, Found it. No page check, no Remind me task: there's no tracking page, and
  a lost dinner isn't tomorrow's job. Found it (here or on the wall) sets it collected, as
  for a parcel.
Tests: part HTML for one order at 12:10 (Lunch), one at 18:18 (Dinner), two orders; a food
order and a parcel at the door at once give two cards, and Got it on one leaves the other; the
2-hour end; a drop-off while the wall sleeps never shows; the ranking against leaving, a fired
timer, a running timer and the parcels card; the chirp once per arrival; Not there's card and
message for DoorDash (with the until time) and Uber Eats (without it), with no page check
scheduled and no Remind me button; Found it from Telegram clears it; no items, total, Dasher
or address on the card (from the fixture's own text). Scenario: the Chipotle drop-off email
comes in, the next wall poll shows "Dinner's here!" with a chirp, Got it clears it.
Energy: none new. The card is not an outbox message, and Not there's message uses PD5's
existing outbox kind `parcels` (its kinds-table row as it is).

Notes:
- Wording: the card's words were approved by Michael on 2026-12-06. **Still to confirm with
  Michael:** Not there's card ("I'll let Erin know", "The Dasher can be messaged in the
  DoorDash app until 6:48.") and message ("The Chipotle Mexican Grill order isn't at the door.
  You can message the Dasher in the DoorDash app until 6:48; after that, DoorDash support can
  help."), and "Glad the Chipotle Mexican Grill order turned up." for Found it.
- Ranks renumbered as constants in `wall_alerts.py`: a timer that's up 0, leaving 1, food 2,
  a running timer 3 (was 2), the parcels 4 (was 3). Test changed:
  `test_the_soonest_running_timer_and_the_next` expects `RANK_RUNNING`.
- Added beyond the prompt: after the Dasher's 30 minutes, the looking card and the message
  say "DoorDash support can help, in the DoorDash app." instead of a time already past.
- Times on the food card always show minutes ("6:00", not PD's "6 pm"), with no am/pm, as
  the prompt's words have them.
- The food card is a second card of kind `parcel` (key `food`, parts `parcel:<id>`), so the
  route, the template, `answer_parcel` and the sounds are PD4's, unchanged. "Since the last
  wake" is the wall's `morning()` today (yesterday's before it).
- Tests: `tests/integration/test_wall_food.py`, `tests/scenarios/test_food_deliveries.py`
  (the drop-off email to the card to Got it, Not there for DoorDash before and after 30
  minutes and for Uber Eats, Found it from Telegram).

### FD3 · Food deliveries: on its way, from the order confirmation
Status: [x] 2026-12-06
Depends on: FD2
Read first: `wall_view.py`'s note (~line 1212, `news`); `parcel_words.py`'s note sentences;
the confirmation fixture.
- The DoorDash rule's second subject: `Order Confirmation for .+ from (?P<shop>.+)` with "The
  estimated delivery time for your order is (h:mm AM|PM) - (h:mm AM|PM)" in the body makes a
  food order `on_the_way` for that day, with its window. A confirmation without that sentence
  (a pickup order, a scheduled order worded otherwise) makes nothing. The drop-off email then
  finds it (same shop, same day, same kind) and marks it delivered.
- The model fallback's sentence takes `on_the_way` with a window too, for the other services.
- The wall's note gains one line for a food order on its way: "Chipotle Mexican Grill is on
  its way, 6:03 to 6:17." It goes when the order is delivered, or an hour after the window ends
  with no drop-off (cancelled, or the email never came). The food card is unchanged. The
  morning line and the chat answer still leave food out.
Tests: the confirmation fixture makes an on-the-way order with the window; then the drop-off
fixture makes the same row delivered (one row); the note line, and its going at delivery and
at window end + 1 hour; a confirmation with no window makes nothing; part HTML for the note.
Energy: none new (as FD1).

Notes:
- **Wording to confirm with Michael:** the note's line, "Chipotle Mexican Grill is on its
  way, 6:03 to 6:17." (why: "DoorDash's confirmation says so.").
- The note comes after a parcel problem and before "came today" (food is short-lived).
  Only the soonest order on its way gets the line. Its key is `food-<id>-<window start>`.
- Fixed beyond the prompt (found writing its tests): a food order joins only an open order
  from the same place that day, or the row for the very same drop-off. Before, a second
  Chipotle order the same day joined the first, already collected, and never showed; and a
  drop-off read twice is still one order.
- A window across midnight ("11:50 PM - 12:05 AM") is no window, so that confirmation makes
  nothing (the drop-off still raises the card). The rule reads `body_text` for the one
  sentence; the model still never sees the email outside its data block.
- The triage prompt's food sentence now also takes an order on its way with a delivery time;
  `on_verdict` keeps one only from a known service and only with a window.

### FD5 · Food deliveries: a Safeway order from its emails
Status: [x] 2026-12-09
Depends on: FD3
Read first: this section's Safeway paragraph; `themi_google/food_orders.py`;
`themi_google/deliveries.py` (`on_verdict`, `record`, `_numberless_target`, `_clean_up`,
`food_on_the_way`); `wall_view.py`'s note (~line 1336); `parcel_words.food_on_the_way`;
`themi_home/pantry.py` (`_teach_safeway`); `tests/fixtures/food_emails/README.md`.
- First, read every sender and subject from `safeway.com` and `albertsons.com` on the Pi since
  2026-10-20, read-only, from `emails`, and copy them into
  `tests/fixtures/food_emails/safeway_subjects.json` (names changed). Check that the four
  subjects below still hold, and note any pickup, cancellation or changed-time email in
  Notes. If a subject has changed, fix the pattern to the real one.
- Migration (the next free number): `parcels.order_number TEXT NOT NULL DEFAULT ''`. `Fact`
  and `Parcel` carry it. `number` stays a carrier's tracking number only: PT5 and PD3 look
  those up, so a Safeway order number must never go there.
- `food_orders.py`: `"safeway.com": "Safeway"` in `SERVICES` (subdomains count, so
  `p.safeway.com` and `status.safeway.com`), and `RULE_ONLY = {"Safeway"}`. `FoodOrder` gains
  `day` (the delivery day, or None) and `order_number`.
- The Safeway rule in `from_email`, by exact subject (`fullmatch`, case ignored, spaces
  tidied):
  - "Your delivery order has been placed." and "Your delivery order is ready!": the order
    `on_the_way`, for the day and window from the "Delivery Date & Time" line.
  - "Your Safeway order is on its way": the order `out_for_delivery`, with the same day and
    window.
  - "Your order has been delivered!": the order `delivered`, at the time in "Your order was
    delivered at 9:44 AM." on the email's local day. Without that sentence, or with a time
    after the email arrived, use `received_at`.
  - The "Delivery Date & Time" pattern: an optional weekday with an optional comma, the
    month written in full or shortened ("November", "Nov"), the day, a comma, the year, then
    "h:mm AM - h:mm PM". A line that doesn't parse, or a window that isn't one day's, makes
    nothing for the first three subjects. (The delivered email has no such line and needs none.)
  - The order number: the first `#` followed by digits after "Order" ("Order: #196074793",
    "Order Number: #196074793", "Order #196074793", "Order Number # 196074793" all appear).
    No number makes nothing.
  - The shop is always "Safeway". Any other subject from a Safeway sender makes nothing.
- `on_verdict`: for a sender in `RULE_ONLY`, after the rule (or without it), return: the
  model's parcels for that email are dropped, food or not.
- `_numberless_target` for food: a fact with an `order_number` joins the row with the same
  `order_number`, whatever its day or status, and nothing else. Without a match, a new row
  (the placed email usually comes first, but any of the four may). DoorDash is unchanged.
- `_apply` must not move a Safeway order back: a later `on_the_way` (ready) after
  `out_for_delivery` keeps `out_for_delivery`, and nothing reopens a delivered order. Check
  what `_apply` already does for parcels and reuse it.
- `_clean_up`: a food order not yet delivered is kept until the day after its
  `expected_day` (an order can be placed a week ahead). The day after a drop-off stays as it is.
- `food_on_the_way(now)`: only orders whose `expected_day` is today, and `out_for_delivery`
  counts as well as `on_the_way`. Before this, tomorrow's order would show on today's note.
- The wall's note, for a Safeway order on its delivery day (via `parcel_words`):
  `on_the_way` "The Safeway order comes today, 9:00 to 10:00."; `out_for_delivery` "The
  Safeway order is on its way, 9:00 to 10:00." Why: "Safeway's email says so." DoorDash's
  line is unchanged. The line goes, as FD3's does, at delivery or an hour after the window.
- Until FD6 a delivered Safeway order raises FD2's food card as it is ("Breakfast's here!"
  at 9:44). That is wrong, so FD6 follows straight after; don't deploy FD5 on its own.
- Nothing else changes: the emails keep their categories (`confirmation`, `receipt`), so
  expenses and the pantry's Safeway receipt learning (`_teach_safeway`) read them as before.
  The morning line and the chat answer still leave food out.
Tests: the four real emails, anonymised (name, address, order number, amounts, links), as
`tests/fixtures/food_emails/safeway_placed.txt`, `safeway_ready.txt`, `safeway_on_its_way.txt`
and `safeway_delivered.txt`, through `on_verdict` in order make one row: `on_the_way` for the
day with 09:00 to 10:00, then `out_for_delivery`, then `delivered` at 9:44 local. The same
four in another order (delivered read before on its way) still make one delivered row.
The date line in all three spellings parses; a window across midnight and a missing line make
nothing. Two orders on the same day (different numbers) stay two rows. A Safeway order and a
DoorDash order the same day stay two rows. The rating email, a sign-in code and every
non-order subject in `safeway_subjects.json` make nothing, even with a model verdict that
says `food` and `delivered`, and a model parcel (not food) from a Safeway sender is dropped. An
order placed six days ahead survives `_clean_up` until the day after its delivery day. The
note: nothing the evening before, "comes today" in the morning, "is on its way" after that
email, gone at delivery; FD3's DoorDash note tests still pass. Each email's category is
unchanged, and the pantry's receipt learning still runs on the delivered email.
Energy: none new. A grocery order says food is coming, not who is tired or how receptive; the
spending already reaches expenses. Whose: the account's member. No `services.energy` push, no
switch, no kinds-table row, no new outbox kind.

Notes:
- The Pi, read-only, 2026-10-20 to 2026-12-09: three whole delivery orders (Nov 3, Nov 25,
  Dec 8), all with the four subjects, the date line in its three spellings, and the order
  number in its four forms. New: Dec 8's order had "Your receipt" (after picking) in place of
  "Your delivery order is ready!". It makes nothing: the placed email already gave the
  window. Also two ratings ("Your recent Safeway online order #..."), two Albertsons sign-in
  codes. No pickup, cancellation or changed-time email yet (FD7). Triage sorts the four as
  `confirmation`, `receipt` or `routine`, varying by order; the rule doesn't read categories.
- Migration 0213: `parcels.order_number`. A food order with a number joins only the row with
  the same number and service; FD3's same-day join skips numbered rows.
- `from_email(row, tz)` takes the family's time zone for the delivered email's stated time.
  A stated time later than the email itself falls back to the email's arrival.
- `GROCERS` (FD6's) is in `food_orders.py` already: `parcel_words.food_on_the_way` words a
  grocery order its own way, and `food_why` gives "Safeway's email says so."
- The note's key gains `-out` once the order is out for delivery, so a "comes today" put off
  on the wall doesn't hide "is on its way". DoorDash's key is unchanged.
- `food_on_the_way` is today-only for every service now. A DoorDash order is always today's,
  so FD3's behaviour is unchanged.
- Emails read out of order: the delivered row keeps the day but not the window (an older
  fact only fills a blank day, as for parcels). Nothing shows a delivered order's window.
- Fixtures: `safeway_*.txt` and `safeway_subjects.json` (README says where each came from).
  Tests: `tests/unit/test_food_orders.py` (the rule), `tests/integration/test_safeway_orders.py`
  (one row, rule-only, keeping, today-only), `tests/integration/test_wall_groceries.py` (the note).

### FD6 · Food deliveries: the groceries card, and Not there for Safeway
Status: [x] 2026-12-09
Depends on: FD5, FD2
Read first: `themi_home/wall_alerts.py` (`meal`, `reach`, `food_alerts`, the `RANK_*`
constants); `wall_view.py` (~line 633, the doorstep alerts);
`themi_google/parcel_follow_up.py` (`food_missing_message`); FD2's Notes.
- `food_orders.py`: `GROCERS = {"Safeway"}` (services whose orders are groceries; Instacart
  stays a meal until its emails are seen), and `SUPPORT = {"Safeway": "1-877-505-4040"}`,
  taken from Safeway's emails. The number is a fixed constant, never read from an email.
- A grocery order gets its own card, key `groceries`, kind `parcel` (the same look, blue,
  `doorstep` scene and "Parcel's here" trill as the food card), apart from the food card, so
  Got it on the groceries doesn't answer for dinner:
  - label "At the front door"; numerals "Groceries are here!"; title "From Safeway"; sub
    "Delivered at 9:44." (Safeway's own word).
  - two grocery orders at once: rows and "Got them both", as the food card does.
  - Got it and Not there through the existing `POST /wall/alert` and `answer_parcel`.
  - It lasts as the food card does: until a tap, 2 hours after delivery, or the wall's
    bedtime. A delivery while the wall sleeps never shows.
  - ranked straight after the food card, above a running timer (renumber the `RANK_*`
    constants and say so in Notes).
  - `food_alerts` splits the orders at the door by `service in GROCERS`; `meal()` is only
    for the food card.
- Not there on a grocery order (PD5's listener, the food branch):
  - the 20-second card: "I'll let Erin know" (whose email it came from), sub "Safeway's
    support can help: 1-877-505-4040." (from `reach`).
  - one message through the outbox (kind `parcels`, normal urgency): "The Safeway order isn't
    at the door. Safeway's customer support can help: 1-877-505-4040." with Found it.
  - No page check, no Remind me task, as for food. Found it here or on the wall sets it
    collected. "Glad the Safeway order turned up." as for food.
Tests: part HTML for one grocery order (Groceries are here!, From Safeway, Delivered at 9:44.)
and two; a grocery order and a DoorDash order at the door at once give two cards, and Got it on
one leaves the other; the 2-hour end and the sleeping wall; ranking against the food card and
a running timer; one chirp per delivery; Not there's card and message with the number, no
page check and no Remind me; Found it from Telegram clears it; no items, total, address or
order number on the card (from the fixture's own text). Scenario: the four Safeway fixtures
arrive at their times; the note says "comes today", then "is on its way"; the delivered email
brings "Groceries are here!" with a chirp; Got it clears it.
Energy: none new. Not there's message uses PD5's existing outbox kind `parcels`.

Notes:
- **Wording to confirm with Michael:** "Groceries are here!", "Delivered at 9:44.", FD5's
  two note lines, Not there's card and message, and "Glad the Safeway order turned up."
- Ranks renumbered in `wall_alerts.py`: a timer that's up 0, leaving 1, food 2, groceries 3
  (new), a running timer 4 (was 3), the parcels 5 (was 4). No test changed: they use the
  constants.
- `food_alerts` builds both cards through one `_door_card`; the food card is unchanged (its
  `sound_key` stays `food-<id>`, the groceries' is `groceries-<id>`). The "looking" card
  after Not there ranks with its own card.
- `SUPPORT` and `GROCERS` are in `food_orders.py`; `reach` and `food_missing_message` take
  Safeway's number from `SUPPORT`. Found it's words ("Glad the Safeway order turned up.")
  needed no change.
- Tests: `tests/integration/test_wall_groceries.py` (the card, two orders, beside dinner, the
  2 hours, the sleeping wall, the chirp, ranks, nothing private from the fixture) and
  `tests/scenarios/test_safeway_delivery.py` (the four fixture emails through Gmail and triage
  to the note, the card and Got it; Not there, its message and Found it). The scenario's
  fixtures move to Saturday 28 November, the wall tests' day.
- In the scenario the pantry reads the delivered email as a receipt, as before (its model
  call isn't scripted there, so it logs and retries later; nothing depends on it).

### FD4 · Food deliveries: on the frame
Status: [x] 2026-12-22
Depends on: FD2 (FD3 if built)
Read first: FD1 to FD3's Notes.
- With Michael, one real DoorDash order followed end to end on the Cozyla: the confirmation
  (FD3), the drop-off email's lag behind the actual drop-off, the card and chirp, Got it. If
  one order is hand-it-to-me, check its email's subject against the rule's guess and fix the
  pattern. If an Uber Eats or Instacart email turns up in anyone's mail, add its exact rule
  to `food_orders.py` with a fixture.
Tests: notes from the frame; any fix starts with a failing test.
Energy: none.

Notes:
- Michael, 22 Dec: several real DoorDash orders on the frame went well. The Pi has them (Chipotle 5 and
  18 Dec, Sweetgreen 7 and 21 Dec): each an "Order Confirmation for Michael from ..." and a "Details of your
  no-contact delivery from ..." about 30 to 55 min later. All no-contact, so no hand-it-to-me subject to
  check; no Uber Eats or Instacart email in anyone's mail. No fixes.

### FD7 · Food deliveries: a Safeway order on the frame
Status: [x] 2026-12-22
Depends on: FD6
Read first: FD5 and FD6's Notes.
- With Michael, one real Safeway delivery followed end to end on the Cozyla: the placed
  email the night before (nothing on the wall), "comes today" in the morning, "is on its way",
  the delivered email's lag behind the doorbell, the card and chirp, Got it.
- If anyone places a pickup order, or an order is cancelled or moved, add its real subject
  to `safeway_subjects.json` with a test. A pickup must make nothing at the door. A
  cancellation should drop the order from the note; a moved order should move its day (the
  order number keeps it one row). Write the rule for each from the real email.
Tests: notes from the frame; any fix starts with a failing test.
Energy: none.

Notes:
- Michael, 22 Dec: real Safeway deliveries on the frame went well. The Pi has order #201464639 (8 Dec):
  placed 3:46 pm, receipt 6:26 pm, on its way 6:42 pm, delivered 7:12 pm, one row by its number. No pickup,
  cancelled or moved order yet, so `safeway_subjects.json` is unchanged.
- "Your recent Safeway online order #201464639" (11 Dec, a survey) is read as an order email with no
  number (`safeway_order_emails`, order_number ''); nothing showed for it. Not changed.
