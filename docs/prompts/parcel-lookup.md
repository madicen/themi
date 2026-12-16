# Parcel lookup: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| PD1 | Parcels: any carrier's number, the stored link, reading last month again | Parcel lookup | [x] 2026-11-28 |
| PD2 | Parcels: reading the tracking page | Parcel lookup | [x] 2026-11-28 |
| PD3 | Parcels: when Themi looks, and the monthly budget | Parcel lookup | [x] 2026-11-28 |
| PD4 | Parcels: the doorstep alert on the wall | Parcel lookup | [x] 2026-11-28 |
| PD5 | Parcels: Not there, Themi's follow-up | Parcel lookup | [x] 2026-11-28 |
| PD6 | Parcels: on the frame | Parcel lookup | [x] 2026-12-06 |

Design source: the [Themi Parcel Lookup and Doorstep Plan](https://claude.ai/artifact/U4tSzd55jRRNPauAdyaFsN),
with its mock-ups in the [Themi Doorstep Alert mockup](https://claude.ai/artifact/XWpq7o5fdZBemoZyf4RV6T).
Read the plan with the Claude Docs tools, like the other plans. On 2026-11-28 a pair of Heavys
headphones (UniUni) was due and Themi didn't know of it: its emails came before PT1, and
UniUni isn't a carrier PT1 knows. A month of the Pi's mail run through the finder missed six
parcels from other carriers; every one's email named the carrier and linked to a tracking
page, and the UniUni page read plainly gave "In Transit" (Tavily's render added "Arriving
today by 10pm"). Michael asked for one way that works for any carrier, and for a wall alert
when a parcel is delivered: Themi going out of the door to find it, pleased, with Got it and
Not there. The prefix is PD. The plan extends the Package Tracking Plan and wins where they
differ (it stores one tracking link per parcel; it reads web pages).
Rules every PD prompt keeps:

- A fetched page is untrusted data: only the stored `tracking_url`, GET, at most 3 redirects
  each checked again, public addresses only (no localhost, private, link-local), http(s) on
  80/443, 2 MB, 15 s. Its text reaches the model only inside a delimited data block.
- Tavily credits are counted on the usage card with scope `parcels`, and the plan's budget
  (200 a month share, 75% slowdown, 900 account stop, 30 a day) is never passed.
- The default test run makes no network calls: pages come from `tests/fakes/tracking_pages.py`
  and fixtures in `tests/fixtures/tracking_pages/` (anonymised, each saying where its shape
  came from); Tavily from a fake.
- Messages go through the outbox; Remind me through `themi.autonomy.stage`; time from
  `themi.clock`. The wall shows shop names only, never contents or numbers.
- Wording (the alert, the note's new sentence, the Not there message) is checked with Michael
  before a prompt is marked done.

### PD1 · Parcels: any carrier's number, the stored link, reading last month again
Status: [x] 2026-11-28
Depends on: PT2
Read first: the plan's "Any carrier: numbers from the email's own words";
`themi_google/tracking.py`; `themi_google/connectors/gmail/parse.py` (`_TextOnly`,
`html_links`); `themi_google/deliveries.py`; `themi_google/triage.py` (`parse`).
- `tracking.find` also keeps labelled numbers ("tracking number", "tracking #", "tracking
  code", "tracking no." then 8 to 40 letters and digits with at least 4 digits) and numbers in
  tracking links (host or path holds "track"). The carrier is the label's leading words (cut
  to 30) or the link's host; known patterns (UPS, USPS, FedEx, Amazon) still win and keep
  their check digits. Order, invoice and phone numbers are dropped as today.
- `Found` gains `link`: the decoded link that held the number, or the carrier link nearest a
  labelled number; a mail-tracking redirect host is kept only without a decoded target.
- Migration: `parcels.tracking_url`. Deliveries stores the link with the parcel; no other link
  is stored.
- `themi parcels reread --days 30`: the new finder over stored email text (link addresses are
  in it, in parentheses); emails with a newly found number go through triage once more for
  their parcels only (their category stays).
Tests: the plan's "month's mail" table as fixtures (UniUni labelled, 57track link host, Veho
link only, Pitney Bowes label, a UPS number as before); a redirect decoded; a mail-tracking
host; one link kept; order and phone numbers still dropped; PT1's vendored test numbers all
still pass; reread turns a Heavys-shaped shipped email into a UniUni parcel with its link and
leaves the email's category alone.

Notes:
- Checked on the Pi's mail before committing (2,326 emails since 2026-10-28, noise
  included, read-only): the finder now finds UniUni (Heavys, with its Flexport link), Veho,
  Pitney Bowes, 57track, Pertception and PledgeBox's shipments, and nothing else new. Three
  rules came from that run: Veho's numbers have one digit (10+ capitals with a digit count);
  Pitney Bowes' number is USPS-shaped with a failing check digit (kept when the label names
  another carrier; a fixed-prefix kind's bad check digit is still dropped); and a label's
  words are read with links blanked out (Kickstarter's "Tracking number ( https://... )",
  Veho's `/#/trackingId/`). The big four's own sites, click and open paths, and mail
  services' click hosts (Postmark's `track.pstmrk.it`, SendGrid, Mailchimp, ...) give no
  numbers.
- An unnamed carrier is `other` (PayPal's "Tracking number" line); a later email naming the
  carrier replaces it. Carrier keys are slugs (`uniuni`, `pitneybowes`, `shipveho`).
- Deviation: `reread` is a job, `parcels.reread`, at start and every 12 hours, not a
  `themi parcels reread` command: triage needs the running Themi's model router. It is safe
  to repeat (nothing new, no model call). Its triage pass (`EmailTriage.parcels_again`)
  feeds only `Deliveries.on_verdict`: no category, summary, message or staged action.
- Migration 0190 (`parcels.tracking_url`). `emails.tracking` items gain `link`.
- Test changed because PD1 moves what it checks: `test_gmail_sync`'s "stored without its
  links" now checks the carrier's decoded link is stored and the click link never is.

### PD2 · Parcels: reading the tracking page
Status: [x] 2026-11-28
Depends on: PD1, PT5
Read first: the plan's "Reading the tracking page" and "Rules it keeps";
`themi/connectors/carriers/base.py`; `themi/connectors/search.py` (`TavilySearch`);
`themi_google/parcel_checks.py`; `themi/ai/router.py`.
- `themi/connectors/carriers/web_pages.py`: `WebPages.read(parcels)`. Plain fetch through
  `themi.http` with the plan's guards; a page whose text holds the number and isn't a
  script-only shell is read; otherwise its link goes to `TavilySearch.extract(urls,
  depth="advanced")` (new; up to 5 links a call, `include_usage`), and the host is remembered
  in `tracking_hosts` (migration) so later looks go straight to Tavily.
- The model reads the text (cut to 6,000) inside a delimited data block and answers the
  plan's schema: status (the four), due_day, window, delivered_at, left_at, problem (80). A
  field not in the page's words is dropped. Same page hash as last time: no model call.
- The answer merges by PT2's rules with `source` "page". Three failed looks running: the
  parcel goes back to email alone, and the Parcels page says so.
- `ParcelChecks` asks `WebPages` for parcels with a `tracking_url` and no carrier API.
Tests: fake page server: a server-built page read plainly (no Tavily call); a script-only
page rendered through the fake Tavily; a not-found page changes nothing; a line in the page
telling the model to mark it delivered is ignored; private and link-local addresses refused
before connecting; a redirect to a private address refused; oversize and timeout; the hash
skip; three failures to email-only; credits counted from the fake's usage.
Setup Michael does: none (the Tavily key is already on the Pi).

Notes:
- Deviation: the reader is `themi_google/parcel_pages.py`, not
  `themi/connectors/carriers/web_pages.py`: it uses the email's HTML-to-text and the
  parcel merge, which live in `themi_google` (the core can't import them). Tavily's batched
  read is `TavilySearch.extract` in `themi/connectors/search.py`.
- Only carriers with no API here are read by page (`web_carrier`): UPS, USPS, FedEx and
  Amazon pages never are, even without keys (bot-walled, and their numbers have APIs).
- The fetch checks each hop's address before connecting (names resolved, all addresses
  public). A name that resolves differently between the check and the connect isn't
  caught; for a household's shipping links that's accepted.
- A page that loads but doesn't show the parcel (not found yet, or the model says so)
  changes nothing and doesn't count toward the 3 failures; only looks that get no page do.
- Credits: a separate meter, "Tavily for parcels" (`tavily.parcels`), beside search's on
  the usage card; counted from Tavily's own `usage.credits`. PD3 adds the budget
  (`ParcelPages.may_render` is its hook).
- "Read other carriers' tracking pages" (`PARCELS_WEB_LOOKUPS`, on) on the Parcels module;
  the key is the web search module's `TAVILY_API_KEY`. Without a key, plain fetches only.
- A window with only an end ("by 10pm") is now kept (`Deliveries._apply` took a window only
  with a start). PD3 words it on the wall.
- Migration 0191 (`page_hash`, `page_failures`, `tracking_hosts`).
- Tests changed because PD2 moves what they check: `test_parcel_checks`'s job test (the job
  now also runs for pages; both switches are covered), and the golden `jobs.json` gains
  PD1's `parcels.reread` (43200 s).
- Setup Michael does: turn on the Parcels module (Modules page) if it isn't; it's what
  runs the lookups.

### PD3 · Parcels: when Themi looks, and the monthly budget
Status: [x] 2026-11-28
Depends on: PD2
Read first: the plan's "When Themi looks" and "The monthly budget";
`themi_google/parcel_checks.py`; `themi/usage.py`; `themi_google/parcel_words.py`.
- The plan's pace table, both columns (plain fetch, needs Tavily), replaces PT5's for parcels
  with a `tracking_url`; UPS and USPS keep PT5's API pace. Looks run 7 am to 9 pm, or 30
  minutes past a later window. A
  page read plainly gets one render on the morning it's due, for its window.
- All Tavily links due in one run go in one call (up to 5 a call).
- Budget: a `ParcelsSettings` field "Web lookups a month" (credits, default 200). At 75% only
  out-for-delivery and due-today parcels are rendered, every 90 minutes; at the share, no
  renders; past 900 Tavily credits in the month on the usage card, no renders; 30 a day at
  most. The Parcels page shows the month's use and, at the share, the plan's sentence.
- `parcel_words`: "A delivery from Heavys is out for delivery, due by 10 pm." on the wall's
  note, the morning line and chat.
Tests (frozen, advanced clock): the plan's drawn delivery day as a test (each look at its time,
"delivered" seen within the pace); each pace row; a window run past 9 pm; batching six links
into two calls; each budget threshold; an email with news resetting the pace; the new
sentence on the wall.

Notes:
- `parcels.check` now runs every 5 minutes (was 15), so the 20-minute plain pace is 20 and
  not 30; a run that finds nothing due is one query. UPS and USPS keep PT5's pace.
- The plan's drawn day is `test_parcel_pace.py::test_the_drawn_delivery_day`: Tavily looks
  at 7:00, 9:00, then every 45 minutes to 3:45 pm (11, 22 credits); the plain page at 7:00
  (its one render), 8:00, 9:00, then every 20 minutes, seeing 3:42 pm's delivery at 4:00.
- `PageBudget` reads the usage card's counts (`tavily.parcels`, `tavily.credits`), so a
  restart loses nothing. `PARCELS_WEB_CREDITS` (200) is "Tavily credits a month for tracking
  pages" on the Parcels module.
- Deviation: the Parcels page shows no "share used" sentence: modules have no status line.
  The usage card's "Tavily for parcels" carries the share as its monthly limit instead, and
  the logs say when a render is held back. Parcels that gave up on their page aren't listed
  on a page either (logged); chat and the wall still follow them by email.
- Words: a parcel out for delivery says so ("A delivery from Heavys is out for delivery,
  due by 10 pm."), on the wall, in the morning line and in chat; an end-only window is "by
  10 pm". A page read counts as the carrier's own word (`why`, `came`), named from PD1's
  keys (UniUni, Veho, Pitney Bowes; "The carrier" otherwise).
- Tests changed because PD3 changes what they check (the out-for-delivery sentence):
  `test_parcel_words::test_due` (its due-today cases on a parcel still on its way),
  `test_wall_deliveries` (two), `test_parcel_news` (two), `test_parcel_emails` (one).
- Wording to confirm with Michael (with PT6a's): the out-for-delivery sentence.

### PD4 · Parcels: the doorstep alert on the wall
Status: [x] 2026-11-28
Depends on: WA7, PT6a
Read first: the plan's "The doorstep alert"; the mockup (all frames);
`themi_home/wall_alerts.py`; `themi_home/web/templates/wall/_alerts.html`;
`themi_home/web/static/chameleon/` (`chameleon.svg`, `scenes.svg`); `tools/make_trills.py`.
- A `parcel` alert kind from `Deliveries.wall_alerts(now)` (new): parcels delivered since the
  wall's last wake, not yet answered; one card for all of them, a row each when more than
  one. Ranked below a fired kitchen timer, leaving and a running timer. Any source raises it
  (email, carrier API, page): a "delivered" email needs no lookup first.
- Taps: `got_it` (all, sets `collected`), `not_there` (one parcel, sets `missing`), and
  `found` (undoes Not there) through `POST /wall/alert`. Migration: `collected_at`,
  `missing_at` on parcels; a missing parcel never returns to delivered by itself.
- Shows until a tap or the wall's bedtime; a parcel delivered after bedtime shows silently at
  the next wake; nothing older than the day before.
- The scenes `scene-parcel` (found it) and `scene-looking` (Not there's 20-second card) in
  `scenes.svg`, drawn from the chameleon's parts as in the mockup, with light and dark tokens.
  The card's blue (`--alert-parcel`) in both blocks of `wall.css`.
- The sixth trill, "Parcel's here", from `make_trills.py`; once per arrival; follows Alert
  sounds (Kitchen only silences it); half volume after bedtime. `LICENCES.md` updated.
Tests: each mockup frame as part HTML; a delivered email's verdict raises the alert on the
next wall poll with no page lookup (fake pages count calls); one parcel, two parcels, a second arrival updating the
card and chirping again; taps on two frames; ranking under leaving and kitchen; the bedtime
rule; contrast for the new token; no tracking number or contents on the card. Scenario: the
Heavys parcel from out for delivery (note) to delivered (alert) to Got it.

Notes:
- Deviation: "missing" is `missing_at` (and Got it `collected_at`) on the parcel, migration
  0192, not a fifth status: the status stays `delivered`, so triage's statuses, the merge's
  "delivered never goes back" and every reader stay as they were.
- One card, key `parcels`, for every parcel at the door; its `sound_key` is the newest
  parcel's, so a new arrival chirps and a row going (Not there) doesn't. A tap's answer is
  kept on the parcels, not in `wall_alert_answers`. Buttons carry their own key
  (`parcel:<id>`) so a row's Not there answers for that parcel; the route accepts a card's
  `parts`.
- Shown from delivery to a tap, or until the wall's bedtime; from the last bedtime, so a
  parcel delivered overnight shows at the wake without a sound, and an unanswered one from
  yesterday afternoon doesn't come back. Nothing shows while the wall is asleep. Ranked
  after a running timer (rank 3).
- The scenes are `chameleon/doorstep.svg` and `chameleon/looking.svg`, the mockup's art,
  with fixed colours (a lit picture inside the card, light or dark; the porch's colour is a
  token, `--scene-bg`). The card's blue is `--alert-parcel` in both looks; contrast tested.
- The trill `parcel.m4a` (a rising two-note ta-da), CC0 in LICENCES.md.
- "The doorstep alert" (`parcel_alerts`, on) on the wall's settings.
- `answer_parcel` tells `Deliveries.not_there_listeners` (PD5).
- Test changed: `test_every_trill_is_made_and_short` lists the sixth trill.
- Wording to confirm with Michael: the card's words (mockup frames 2 to 4).

### PD5 · Parcels: Not there, Themi's follow-up
Status: [x] 2026-11-28
Depends on: PD4, PD2
Read first: the plan's "Not there: the follow-up"; `themi/channels/outbox.py`;
`themi.autonomy.stage`; `themi_google/parcel_words.py`.
- On Not there: one message through the outbox to the member whose email found the parcel,
  normal urgency, under quiet hours, with the carrier's "left at" words when known; buttons
  Remind me and Found it.
- One more look about 3 hours later (before 9 pm), outside the budget's slowdown but inside
  its ceiling; news (a new "left at", returned to sender, attempted) sends one more message.
- Remind me stages a task through `themi.autonomy.stage` ("Ask Heavys about the missing
  parcel", 9 am next day, with the order number when an email gave one). Found it sets
  `collected` and ends the follow-up.
- Themi's note line ("The parcel from Heavys wasn't at the door. Themi's looking into it.")
  until Found it or 3 days; chat answers "Marked not there on Friday."
Tests: the message once, under quiet hours; the later look finding "left at" and saying so;
nothing sent when the page hasn't changed; the reminder staged, not done; Found it from
Telegram and from the wall; the 3-day end. Scenario: Not there at 3:51 pm, the evening look,
Found it the next morning.

Notes:
- `ParcelFollowUp` (`themi_google/parcel_follow_up.py`) is installed with email triage, so
  Not there's message and Remind me work without the Parcels module; the later look needs
  the module's page reader (`parcels.follow_up`, every 15 minutes, only with pages on).
- The later look is about 3 hours on, or 8:45 pm at the latest, or 8 am the next day for a
  Not there after 8:15 pm (`follow_up_at`, migration 0193). It reads the page once without
  merging (`ParcelPages.read_now`): the parcel stays delivered and missing. Only a new
  "left at" or a status other than delivered is sent.
- Remind me stages `parcel_remind` (migration 0193 adds the category: a member's own, can
  be made automatic) for the executor `parcels.remind`, which makes a "text" task for 9 am
  tomorrow, unless the parcel turned up. The message keeps Found it after Remind me.
- The wall's note: "The parcel from Heavys wasn't at the door. Themi's looking into it.",
  first among the parcel notes, for 3 days or until found; a parcel collected or missing no
  longer says "came today". Chat: "The delivery from Heavys says delivered, but it was
  marked not there today."
- Golden `handlers.json` gains `parcel_missing` (button) and `parcels.remind` (executor);
  `test_autonomy`'s category list gains `parcel_remind`.
- Wording to confirm with Michael: the message (mockup frame 5), the news line, the note.

### PD6 · Parcels: on the frame
Status: [x] 2026-12-06
Depends on: PD4, PD5
Read first: the plan's open questions; the mockup.
- With Michael on the Cozyla: the scene's size from across the room, the chirp's loudness,
  both taps; then one real parcel from a carrier other than UPS, USPS or Amazon followed end
  to end. Fix what it finds.
Tests: notes from the frame; any fix starts with a failing test.

Notes:
- Done 2026-12-06: Michael checked the doorstep scene, chirp and taps on the frame, and followed a real parcel end to end.
