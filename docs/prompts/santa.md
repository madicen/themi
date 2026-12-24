# Santa: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| SN1 | Santa: the module, his route, and "where's Santa?" | Santa | [x] |
| SN2 | Santa: the card and the tracker on the wall | Santa | [x] |
| SN3 | Santa: the grown-ups' side: jobs, waiting, "he's been" | Santa | [x] |
| SN4 | Santa: the night line and Christmas morning | Santa | [x] |
| SN5 | Santa: presents off the wall | Santa | [x] |
| SN6 | Santa: each child's choice, and "is he real?" | Santa | [x] |

Design source: the [Themi Santa Plan](https://claude.ai/artifact/9CfDznGVnCbVD9EDuksS24). Read
it with the Claude Docs tools, like the other plans. How it looks is in the mocks, Themi Santa
tracker mocks, https://claude.ai/artifact/7PsvdznikwxRKajn54cRtK (a design canvas, read with
the artifact tools); where the two differ, the plan wins. Michael asked on 2026-12-24 for a
Santa tracker, and it was built that day, with the plan's defaults for its "Decisions for
Michael", which he kept.

The prefix is SN. Rules every SN prompt keeps (the plan's "Rules every SN prompt keeps"), with
the Children track's own rules above:

- Never leverage: no naughty or nice list, no "he's watching", no "he won't come if", and no
  link to behaviour, sleep or chores. The wall never mentions bedtime.
- Themi never tells a child he's real or that he isn't.
- The grown-ups' side (jobs, presents, what a parent said about them) is never on a frame, in
  the wall's talk sheet or in a child's column.
- "He's been" needs a grown-up's word, unless the household turned waiting off.
- Where he is comes from `themi.clock`, `zoneinfo` and the fixed list of cities. No network, and
  no model decides it.
- The card goes at the end of December 25, with no countdown to the next one.
- The mocks' family (Sam, Robin, June, Portland) is made up: tests use the fakes' own names.

### SN1 · Santa: the module, his route, and "where's Santa?"
Status: [x] 2026-12-24
Depends on: KM3
Read first: the plan's "Where Santa is", "Rules every SN prompt keeps" and "Settings, data,
messages and energy"; `themi_home/flights.py` (a module, its settings and page);
`themi_home/groups.py` (`CHILDREN`); `themi/standard/sun.py` (place and time worked out offline);
`TravelHeadsUps.home` in `themi_google/travel.py`.
- `themi_home/santa.py`: `SantaModule` (`santa`, group `CHILDREN`, `optional` children, travel,
  parcels and wall), with its summary, sample, aliases and cost ("Free"), and an icon of its own.
- `SantaHousehold`, with `setting(...)` fields: he reaches us around (23:45, from 20:00 to 02:00)
  and grown-ups are up around (07:00). The other two settings come with the prompts that use
  them (SN3, SN5).
- `themi_home/santa_route.py`, with no database and no clock of its own: the stops (name,
  position, time zone), `route(year, home, arrival, tz)` and `where(route, now)`, which gives the
  stop or the two he's between, his position, the miles from home rounded to 50, and what's
  next. Same-midnight stops are 20 minutes apart, east to west. Home goes in at the arrival
  time; stops in home's zone, or within 30 minutes of the arrival, are left out. An arrival after
  midnight is on the 25th.
- No home saved: the time without a distance. No travel module: the same.
- One tool, `where_is_santa`: his place in words on December 24 and 25, and the date he sets off
  on any other day. The words are fixed text from code.
- Its page is the module's own page; nothing on More yet.
**Energy:** none. It says nothing about anyone's energy; no stream and no kind.
Tests: each stop's time against `zoneinfo`; the order never goes back east (Honolulu's and
Kiritimati's longitudes); a home in Pacific, Eastern, London and Sydney time; arrival at 20:00
and at 01:30; no home; a time before the first stop and after the last; the tool on December 23,
24, 25 and in July. A scenario: "where's Santa?" on Christmas Eve. Its eval case.
Notes:
- `santa_route.py` (the stops, `route`, `way`, `where`), `santa.py` (the module, its settings,
  `where_is_santa`). Santa isn't in the family template: turn him on in Modules, like Flights.
- `where` takes a `Way`, the visits as the grown-ups' word leaves them (SN3), not the bare
  route. The pole is the first and the last visit.
- The answer goes word for word (`ctx.asked`), with no second model call.

### SN2 · Santa: the card and the tracker on the wall
Status: [x] 2026-12-24
Depends on: SN1
Read first: the plan's "On the wall"; the mocks' Main and WallHome boards;
`themi/modules/wall.py`; `themi_home/web/flight_wall_pages.py`; `wall/_flight.html`;
`wall/_view_weather.html` (a view opened from the wall); `wall.css`'s tokens and
`tests/unit/test_wall_look.py`.
- `tools/make_land_dots.py` makes `static/santa-land.json` from Natural Earth's 110m land (public
  domain): dots about 2.25 degrees apart, run-length coded, a few KB. The tool takes a file
  already downloaded; the made file is committed, and its source noted beside it.
- `static/santa-globe.js`, a plain script: the globe turned to where he is, dots lit east of him
  and dim west of him, his way so far in red and the rest dashed, home, and the sleigh. It draws
  two paths, not a circle per dot, and redraws only when the minute or the slider moves.
- The card (`WallPart` "santa", `on_phone`): December 24 from the wall's morning to its bedtime,
  where he is, the next stop and "Our house, around 11:45". Deviation from the mock: it sits
  with the other modules' cards, not in a slot of its own.
- The tracker, `GET /wall/view/santa`: the big globe, the slider over the whole night, the last
  three stops, Now, and Themi in the hat. The server gives the route once and the page works out
  each moment from it, by the same sums as `where`. Untouched for two minutes, it's back at now.
- The hat is a part of `chameleon.svg`'s kind, shown here only. `tools/draw_icons.py`'s icon
  doesn't change.
- The tracker's colours are tokens in both looks; text keeps 4.5:1. Motion is off under
  `prefers-reduced-motion`.
**Energy:** none. No new stream or kind.
Tests: the card on the 23rd, 24th and 25th, and after bedtime; no wall, no travel; light and
dark; a frame, a landscape frame and a phone; the page's sums against `where` for a table of
times; the slider keeps its label and works by keyboard; the away screen covers it. A scenario:
the card, a tap, the tracker, back.
Notes:
- `santa_wall.py`, `web/santa_wall_pages.py`, `santa-globe.js`, `santa.css`, `santa-land.json`.
  `WallDesk.sheet` is new: a module's own view over the wall. Santa's stylesheet and script are
  loaded only when his part is there (`WallScreen.has`).
- Deviations: the tracker closes itself after 10 minutes rather than 2, since people sit and watch
  (the slider goes back to now after 2); after the wall's bedtime the card is still there for a
  touch that wakes the wall, until he's been.
- `tests/unit/test_santa_globe.py` runs the page's sums in node against `where`.
- 2026-12-24, after Michael saw it: the card left Together for a strip of its own under Themi's note
  (`WallPart.under_note`, `WallScreen.notices`; the phone's Today tab), edged in red with holly on
  its corner. This replaces the deviation above and `on_phone`. It has a drawn sky and not the
  globe, and no miles: the tracker has both. The mocks: Themi Santa passive card mocks,
  https://claude.ai/artifact/Nc4nBHqGsXWqSwqaEx1gd8 (he chose the solid edge with the holly).

### SN3 · Santa: the grown-ups' side: jobs, waiting, "he's been"
Status: [x] 2026-12-24
Depends on: SN1
Read first: the plan's "The grown-ups' side"; the mocks' ChatEve board; `themi_home/wall_talk.py`
(`lines`, `_put_away`) and how BO3 marks a turn `aside`; `themi/channels/kinds.py`;
`themi/channels/buttons.py`; `themi/autonomy/stage.py`; how a tool's change is undone.
- Migrations: `santa_nights` and `santa_jobs`, both `HOUSEHOLD`. A job's words never reach a log.
- Tools, for adults only: add a job, take or give one, mark it done, list them (from December 1 to
  25), hold him, send him on, and say he's been. Each change goes through the trust tiers under
  the module's own `actions`, and can be undone.
- Holding: `where` circles the last stop before home. Sent on, he takes 20 minutes, and the later
  stops move by the same amount. The card and the tracker follow.
- "Wait for a grown-up's word" (on): from the arrival time he circles until he's sent on. Off, he
  arrives and has been by the clock.
- 7 pm on the 24th: one `santa_side` message to each grown-up with the open jobs and a button to
  take each; none when there are no jobs. A job one takes goes from the other's buttons.
- At the arrival time with no word yet: one `santa_word` message each, "He's nearly here. Shall he
  come?", Send him on and Not yet. Never repeated. Once he's sent on, the reply has He's been.
- Off the wall: `santa_side` and `santa_word` messages, and both sides of a turn that used a job
  or waiting tool, are left out of the talk sheet at once. Said at the wall itself, the answer
  goes to their chat and the sheet says "I've answered in your chat."
- Jobs are never tasks, and are never on the wall, in a column, in the last call or in the
  children's registry.
**Energy:** nothing said, nobody's, pushes nothing, no switch. `santa_side` teaches receptivity;
`santa_word` is `neither`, at once and silent (no answer at midnight means they're asleep).
A person would notice nothing.
Tests: jobs taken from each side; hold before and after the arrival; not yet, then sent on; two
grown-ups answering at once; undo of each; an arrival after midnight; a restart while he's held;
no job words in the logs, the talk sheet, `/wall` or any part of it; a child can't use the tools.
A scenario: the mock's evening from start to finish. Eval cases for each tool.
Notes:
- `santa_side.py`: tools `santa_night` (hold, send_on, been, undo), `santa_job` and `santa_jobs`; one
  action category, `santa_side`. A tap goes through the tiers too.
- A fourth small table, `santa_private`: the ids of the chat lines the talk sheet leaves out
  (`WallPart.left_out`, new). An edit is logged with its message's id, so it's left out as well.
- A job's words are never in the audit trail: it says "Add a job to Santa's side".
- If a hold, a "send him on" or a "he's been" isn't what they plainly wrote, it waits for a yes.
- He isn't asked about more than an hour past his time.

### SN4 · Santa: the night line and Christmas morning
Status: [x] 2026-12-24
Depends on: SN2, SN3
Read first: the plan's "On the wall"; the mocks' WallNight and WallMorning boards;
`wall/_night.html` and F96's and F105's Notes (as little as will do at night);
`themi_home/web/baby_wall_pages.py` (`at_night`); `themi_home/trip_wall.py` (a layer).
- The night line (`at_night`): on December 24 after the wall's bedtime, one sentence and a red dot
  between the nearest stops, in the night's greys. Once he's been, it goes. It never lights the
  screen more than the night's own words do.
- The morning (`WallPart.layer`, `alerts=True`): on December 25, from the first touch, only when
  he's been: "He's been.", around when, "It's 5:52. The grown-ups are up around 7.", See where he
  went and Close. It goes when closed, or an hour after the grown-ups' time. If he was held, it
  says so ("after a while circling Denver").
- No word from a grown-up: no morning view, and no Santa on the wall at all that day.
- The mock's A calm story and Wake somebody are left out (the plan says why).
- The scene is drawn for the page, with tokens for its colours, and is the same in light and dark.
**Energy:** none. No new stream or kind.
Tests: the line before and after bedtime, with a bedtime after midnight, and on the 23rd and
25th; the morning with and without the word, with waiting off, closed on one frame and gone on
the other; an alert over it; no "sleep", "bed" or "good" in any of its words. A scenario: a night
with the word, and one without.
Notes:
- The line and the card go at 4 am when nobody has said he's been, so a child up early finds "He's
  been" or nothing of him.
- The morning is a second `WallPart`, `santa_morning`, under the alerts and the tracker. It's
  there from the first touch; after the grown-ups' time it only says what time it is. Close is
  kept in `santa_nights.closed_at`, for every frame.
- `_night.html` draws its card box only when a card has something to show.

### SN5 · Santa: presents off the wall
Status: [x] 2026-12-24
Depends on: SN1
Read first: the plan's "Keeping presents off the wall"; `themi_google/parcel_words.py`;
`parcel_alerts` in `themi_home/wall_alerts.py`; `_deliveries` and `note` in
`themi_home/wall_view.py`; `themi_home/wall_talk.py`; PD4's and FD2's Notes.
- `Deliveries` gains one question the wall asks: may it name the shop? Yes, unless something
  registered says no. Santa registers its answer; the parcels code knows nothing of Santa.
- "Keep presents off the wall" (on) on `SantaHousehold`: no, from December 1 to 25 in the family's
  time.
- While it's no: the note says "A parcel is due today."; the doorstep alert has no title, its rows
  are "Parcel 1" and "Parcel 2" with their times, and Not there's card is "Parcel · not at the
  door"; the "why this note" line and a parcel's `aria-label`s don't name it either.
- Themi's parcel messages are left out of the wall's talk sheet then.
- Food and groceries keep their names. Telegram, the morning message and the website don't change.
**Energy:** none. No new stream or kind.
Tests: every sentence in `parcel_words` that the wall uses, each day around both ends; one parcel,
two, a problem, one to sign for, one not there; food at the door; Santa off or not installed
(the golden wall unchanged). One test draws every part of the wall with a parcel in each state and
finds no shop's name in the HTML. A scenario: a toy shop's parcel on December 10, on the wall and
in chat.
Notes:
- `Deliveries.wall_may_name` and `for_wall`: a parcel the wall doesn't name has no shop, and
  `parcel_words` says "a parcel". Its carrier is "the carrier" (Amazon carries its own), and a
  carrier's own words about a problem are left out, since they can name what it is.
- The talk sheet also leaves out a line that names the shop of a parcel Themi knows of, theirs or
  Themi's; asked at the wall, it says "I've answered in your chat."

### SN6 · Santa: each child's choice, and "is he real?"
Status: [x] 2026-12-24
Depends on: SN3, KS3, KS9
Read first: the plan's "Each child, and the question"; the mocks' ChatAsked and Settings boards;
`themi_home/school_talk.py` (`HerTalk.intents`); `themi_home/school_privacy.py`; `Children.keeps`
and `guardians` in `themi_home/children.py`; KM4's Notes (what may be said to a child).
- Migration: `santa_children` (`HOUSEHOLD`): the choice (coming, in on it, not for us; coming to
  start), who made it, when her guardians were last told. Set on the module's page under her
  name, or in chat, by a guardian only.
- `HerTalk` intents, by plain matching, no model: where Santa is (the same words as SN1's, or
  nothing for "not for us"), and whether he's real, or whether it's her parents, in a list of ways
  a child asks it. The answer to the second is fixed: "Good question, and one for ... . I'll let
  them know you asked."
- One `santa_side` message to each guardian: her words, that Themi said neither yes nor no, and
  the three choices as buttons. Asked again within a week: the same answer, and no new message.
- "In on it" lets a guardian put her name on a job. She isn't messaged and gets no list; the wall
  answers her as before.
- `Children.keeps`: "how your family does Christmas". From 13 her privacy page shows the choice.
- The fixed text uses her pronouns through `child.spoken(...)`.
**Energy:** nothing said; a child's question is never evidence about anyone. `santa_side` is SN3's.
Tests: a table of ways to ask, and near misses ("is Santa in Nuuk?" is about where he is); each
choice; one guardian and two; a second question in the week and one after it; her words only in
that message, never in the logs, a journal or a report; the registry before and after 13; no
school module. A scenario: she asks at the wall, a guardian picks "in on it", and she's put on the
cookie. An eval case for the tool that sets the choice.
Notes:
- `santa_children.py`; the choice is on its own page, `/children/christmas`, linked from a child's
  card on Children (a module's settings page is drawn from fields and has no place per child), or
  in chat with `santa_child`.
- She can ask only once she talks at the wall (School age). The household's child is a baby, so
  for now only the choice can be used.
- "Not for us" is about what Themi says to that child: the wall's card is the whole family's, and
  goes when the module is off.
