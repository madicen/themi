# New Year: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| NY1 | New Year: the module, the drop worked out, and "when does the ball drop?" | New Year | [x] |
| NY2 | New Year: the banner, the countdown and the ball | New Year | [x] |
| NY3 | New Year: the fireworks and their sound | New Year | [x] |
| NY4 | New Year: the grown-ups' side: the time in chat, holding, sending it down | New Year | [x] |
| NY5 | New Year: the hidden clock | New Year | [x] |
| NY6 | New Year: the midnight drop, the night line and the morning | New Year | [x] |
| NY7 | New Year: when a child asks | New Year | [x] |

What Michael asked (2026-12-31): a ball drop on the wall on New Year's Eve, with fireworks, that parents can
set for any time for the children, working like the Santa tracker where it can (the banner at the top).
Design source: the [Themi New Year Plan](https://claude.ai/artifact/VXMYr6uDCxqwQy7iRqxqqU). Read it with the
Claude Docs tools, like the other plans. How it looks is in the mocks, Themi New Year ball drop,
https://claude.ai/artifact/2U2v4bFPbEVzucRr6kb55v (a design canvas, read with the artifact tools); where the
two differ, the plan wins. The prompts follow the defaults in the plan's "Decisions for Michael" until he
says otherwise. The Santa track ([prompts/santa.md](prompts/santa.md)) built most of these shapes first: read
the Notes of the SN prompt each one names.

The prefix is NY. Rules every NY prompt keeps (the plan's "Rules every NY prompt keeps"), with the Children
track's own rules above:

- Never leverage: the ball isn't earned, and is never tied to bedtime, behaviour or chores.
- Themi never says something untrue about the time: it names a city only when it's midnight there, and never
  says it's midnight at home when it isn't.
- The wall never gives the early drop away: its real time, a hold and what a grown-up said about them are
  never on a frame, in the talk sheet or in the morning view.
- The children's ball needs a grown-up's word, unless the household turned waiting off.
- Everything comes from `themi.clock`, `zoneinfo` and the fixed list of cities. No network, and no model
  decides it.
- No flash fills the screen, no more than three bursts begin in any second, sound is off to start, and
  `prefers-reduced-motion` is kept.
- Everything goes at the end of January 1, with no countdown to the next one.
- The mocks' family (Sam, Robin, June) is made up: tests use the fakes' own names.

### NY1 · New Year: the module, the drop worked out, and "when does the ball drop?"
Status: [x] 2026-12-31
Depends on: SN1
Read first: the plan's "The children's drop", "Settings", "How it fits the code" and "Rules every NY prompt
keeps"; `themi_home/santa.py` and `santa_route.py`; `themi_home/home_groups.py` (`SANTA`).
- `themi_home/new_year.py`: `NewYearModule` (`new_year`, in the group Santa is in, `optional` children and
  wall), with its summary, sample, aliases ("new year's eve", "ball drop", "fireworks", "countdown"), cost
  ("Free") and an icon of its own. Not in the family template, like Santa.
- `NewYearHousehold`, with `setting(...)` fields for what this prompt uses: an early drop for the children
  (on), the ball drops at (19:00, any time on December 31), comes down over (1, 2, 5 or 10 minutes; 1), say
  whose midnight it is (on), drop again at midnight (on). The others come with the prompts that use them.
- `themi_home/new_year_drop.py`, with no database and no clock of its own: the cities (name and zone, from
  Kiritimati to Honolulu, with Rio de Janeiro and San Juan among them); `drops(year, settings, tz)`, the
  evening's one or two drops; `whose(at)`, the city whose January 1 begins on that very minute, or none; and
  `state(drop, now)`: before, falling (how far, 0 to 1), landed, over. A drop carries when it was sent, for NY4.
- Where two cities share a midnight, the list's order decides, and it's always the same one. A city in the
  home's own time zone is never named for the children's drop.
- One tool, `when_ball_drops`, for adults: both drops, whose midnight the first one is, and how long that is
  from now; on any other day, when it next is. The words are fixed text from code.
**Energy:** none. It says nothing about anyone's energy; no stream and no kind.
Tests: each city's midnight against `zoneinfo`; 19:00, 19:30, 20:00 and 21:00 in Pacific time (Rio de
Janeiro, St. John's, San Juan, New York); homes in Eastern, London and Sydney time; 19:15 (none); a children's
drop at 23:59 and one at 00:05; midnight only, children only, neither; the state on each side of every edge;
December 30 and 31, January 1 and July. A scenario: "when does the ball drop?" on New Year's Eve. Its eval case.
Notes:
- `new_year_drop.py` (the cities, `drops`, `whose`, `state`), `new_year.py` (the module, its
  settings, `when_ball_drops`). Like Santa it isn't in the family template: turn it on in Modules.
- Midnight's drop is left out when a children's one is still being celebrated as it would open (one
  set for 23:59, say): one ball at a time.
- `Word` and `Plan.waits` are here already, for NY4: a drop nobody has sent makes way for midnight's.
- The settings NY3 to NY7 use come with those prompts.

### NY2 · New Year: the banner, the countdown and the ball
Status: [x] 2026-12-31
Depends on: NY1, SN2
Read first: the plan's "The evening on the wall" and "The countdown and the fireworks"; the mocks' WallHome,
Main and LastMinute boards; SN2's Notes (`WallPart.under_note`, `WallDesk.sheet`, `WallScreen.has`);
`themi_home/web/santa_wall_pages.py`; `alertSkew` in `wall.js`; `themi_home/trip_wall.py` (a layer);
`tests/unit/test_wall_look.py`.
- The banner (`WallPart` "new_year", `under_note`): December 31 from the wall's morning until the children's
  drop is over, or until midnight's when there's no children's one. "The ball drops tonight", whose midnight
  it is (or "Our own midnight"), and "In 42 min". Edged in plum, a small burst on its corner, a drawn ball.
- The ball drop, `GET /wall/view/new-year`: the city, the pole, the ball, Themi in a party hat, and the sign
  with the countdown. `static/new-year.js` and `new-year.css`, loaded only when the part is on the wall.
- The countdown runs from whenever it's opened: 5:42:18, then 42:18, then from 60 one large number. The ball
  stays at the top until its fall begins, comes down evenly over the time that's set, and lands on zero. At
  zero the sign says the year and "Happy New Year, ...!" with the children's names, or no names. There's no
  practice button.
- The page's time is the server's (`data-now`), never the frame's own clock. The page asks
  `GET /wall/new-year/ball` for the drop as it stands: every 5 seconds from two minutes before the fall until
  it lands, every minute otherwise.
- It opens by itself (`WallPart.layer`, `alerts=True`) a minute before the fall. Close closes it on that frame
  only, for that drop; the banner opens it again. It's one template, whichever way it opened, and never twice.
- It doesn't close itself while the ball is falling or the show is on (`close_after`).
- The hat and the city are drawn for this screen only. Colours are tokens; text keeps 4.5:1.
- Reduced motion: the number counts, and the ball moves once a second.
**Energy:** none. No new stream or kind.
Tests: the banner on the 30th, 31st and 1st, before and after the drop, with and without a city; no children's
drop; module off (the golden wall unchanged); a frame, a landscape frame and a phone; light and dark; the
page's sums against `state` for a table of times, in node, like `test_santa_globe.py`; the layer opening,
closed on one frame and not the other, and opened from the banner after; a frame whose own clock is ten
minutes wrong; the away screen covers it. A scenario: the banner, a tap, the last minute, zero.
Setup: Michael looks at the ball coming down on the Cozyla frame.
Notes:
- The banner (`_new_year.html`) and the ball drop (`_view_new_year.html`, one template whichever way it opened)
  are `NewYearWall`'s (`new_year_wall.py`), drawn by two parts, `new_year` and `new_year_ball`; the drawings are
  macros in `_new_year_art.html`, a scene of 1080 by 1920 kept whole on any screen, with more city beside it.
- The page isn't given a time at all, instead of `data-now`: it's told how long is left, and counts from its own
  running time (`performance.now()`), so a frame's wrong clock doesn't matter and the real time isn't in its data.
  `themiBall.at` is `new_year_drop.state` over again: change both together (`test_new_year_page.py`).
- It opens on time and not at the next minute's poll: from five minutes before, the layer says how many ms
  until it does (`data-ball-opens`).
- Closed on a frame is kept in that tab's `sessionStorage`, and only from when it could have opened itself.
  Opened hours early and left alone, it goes back to the wall after ten minutes.
- `new-year.css` has its own `--ny-` tokens (not `wall.css`'s), with the night's colours for NY6 in `.ny-night`.
- "In 42 min" counts whole minutes, like the countdown it opens; `how_long` in chat does too now.
- Setup: Michael looks at the ball coming down on the Cozyla frame.

### NY3 · New Year: the fireworks and their sound
Status: [x] 2026-12-31
Depends on: NY2
Read first: the plan's "The countdown and the fireworks"; the mocks' Zero board and its script (`launch`,
`burst`, `step`, `draw`); WA4's and WA5's Notes; `tools/make_trills.py`; the sound part of `wall.js`.
- At zero the sky is dark and empty. One rocket climbs from behind the rooftops and bursts, then another,
  closer together over the first ten seconds. A burst is only ever drawn from its beginning: a page opened in
  the middle of the show starts from a dark sky too.
- One canvas behind the city: rounds, rings, hearts and willows, bright or soft. A limit on sparks, fewer when
  frames come slowly, nothing drawn while the page is hidden, and at most 1080 pixels wide.
- "Send one up", and a tap on the sky, which sends one to that spot. Three bursts begin in any second at
  most, taps included; a tap over the limit waits its turn.
- Settings: Fireworks (bright, soft and slow, none), Sound (quiet pops, to start; or silent), Fireworks for (2, 5 or 10
  minutes; 5). When the time's up the last ones finish, and the screen closes itself.
- Quiet pops: made by code like the trills (CC0, in `LICENCES.md`), played through the wall's own unlocked
  audio, at the alerts' volume. The way to play a sound becomes something `new-year.js` can ask for, not a copy.
- Reduced motion: a still picture of fireworks, and "Send one up" draws another still.
- With "none", the sign and the ball stay lit for the same time.
**Energy:** none. No new stream or kind.
Tests, in node with its own seeded random and time: nothing in the sky at zero; the first rocket before the
first burst; the gaps shorten; never four bursts begun in a second with fifty taps; the spark limit; soft and
none; a page opened two minutes in. In a browser: a tap sends one there, reduced motion draws a still and
starts no loop, the screen closes at the end. A scenario: zero, the show, the wall back as it was.
Setup: Michael says whether it runs smoothly on the Cozyla frame, and whether the pops sound right. The spark
limit is set from that.
Notes:
- The show is a file of its own, `static/new-year-show.js` (`ThemiShow`), with its own time and random, so node
  runs it; `new-year.js` gives it the canvas, the taps and the end.
- Sound is on to start (quiet pops), not silent: Michael, 31 Dec 2026. The plan says so now. Midnight's is silent.
- Every rocket climbs for the same time, so holding launches 0.34 s apart holds bursts too. Taps go before
  the show's own, and wait their turn.
- The sparks' limit is 900, down to 260 while frames take over 40 ms, and back up when they don't.
- `themiWallSound(url, level)` in `wall.js` plays a sound for a module's own script, only through audio a touch
  has already unlocked. No report goes to the server, unlike an alert's trill.
- When its time's up the last ones finish, it closes, and the wall is drawn again.
- Setup: Michael says whether it runs smoothly on the Cozyla frame, and whether the pops sound right.

### NY4 · New Year: the grown-ups' side: the time in chat, holding, sending it down
Status: [x] 2026-12-31
Depends on: NY2, SN3
Read first: the plan's "The grown-ups' side" and "Messages and energy"; the mocks' Chat board;
`themi_home/santa_side.py` and SN3's Notes (`santa_private`, `left_out`, `aside` turns, `_would`, undo);
`themi/channels/kinds.py`.
- Migrations, in the module's own track: `new_year_nights` (`HOUSEHOLD`) and `new_year_private` (local), and the
  module's action category, `new_year_side`.
- Tools, for adults only, staged through the trust tiers and undone like Santa's: `ball_drop` (set the time,
  hold, send it down, call it off, undo). Setting the time changes the household's setting; a hold moves
  tonight's drop only, by 10 minutes unless they say how long. Each answer says when it drops now and whose midnight
  that is, worked out again.
- "Wait for a grown-up's word" (on): at the moment the fall would begin, the ball stays at the top and the
  countdown stops at the length of the fall. Sent, it starts at once and takes its whole fall. Off, it falls
  by the clock. The midnight drop never waits.
- `new_year_word` messages to each grown-up, each once a drop: ten minutes before (Hold 10 min, Leave it), and when
  the ball is waiting (Send it down, Hold 10 min). After a hold, the second is sent again at the new time. The
  first answer decides, and the other's buttons say what happened.
- No answer for an hour: the children's drop is let go, and the banner and the screen leave the wall.
- Off the wall: those messages, and both sides of a turn that used `ball_drop` or `when_ball_drops`, are left out
  of the talk sheet at once. Said at the wall, the answer goes to their chat ("I've answered in your chat.").
- What Santa's side and this one both need (the private lines, keeping an answer off the wall) moves to one
  place both use, with Santa's tests unchanged.
**Energy:** nothing said, nobody's, pushes nothing, no switch. `new_year_word` is `neither`, at once and with a
sound (no answer means a busy evening). A person would notice nothing.
Tests: held before the ten-minute message, after it, and while the ball waits; held past a city's midnight and
onto another's; two grown-ups answering at once; undo of each, and of sending it while it falls and after it lands; no
answer for an hour; waiting off; a restart while it waits; a hold that would pass midnight (refused, and says why);
neither the time nor a hold in `/wall`, any part of it, the talk sheet or the page's data; a child can't use the
tools. A scenario: the mock's chat from start to finish, with the wall beside it. Eval cases for each tool.
Notes:
- `NewYear.side` is `NewYearSide` (`new_year_side.py`); one tool, `ball_drop` (set, hold, send_down, call_off,
  undo), under the category `new_year_side`, never answered on a shared screen.
- What Santa's side and this one share is `OffTheWall` (`off_the_wall.py`), given its table's name; Santa's shops
  are what it adds itself (`also`). Santa's tests are unchanged.
- The setting is changed by `set` on any day; a hold is a time to land at, kept with the setting's time it was
  held from, so another time set on the page ends it. By the clock, the job notes `lands_at` once it's on its way.
- The job runs every 15 seconds. The button carries the time it was about: a second answer hears "That's been answered
  already" and changes nothing. After an undo of sending it, they're asked again.
- "Hold" counts from when it would land if it were sent now, once it's waiting.
- `when_ball_drops` keeps its turn off the talk sheet too, and tells a child only how long it is.
- Fixed after New Year's Eve 2026 (0.15.4): once a children's drop had landed, no new time moved it. Another time
  still to come, set on the page or in chat once the fireworks are over, is now a drop of its own, with its own
  messages. The clock stays hidden, and a frame that closed the first opens the second.

### NY5 · New Year: the hidden clock
Status: [x] 2026-12-31
Depends on: NY2
Read first: the plan's "The children's drop"; `wall/_top.html` and `.wall-stamp`; `stale` and `tick` in
`wall.js` (`.tl-now`, `.tl-past`); `WallView.screen`; `themi/modules/wall.py`.
- `WallPart.hides_clock`, given the time and answering yes or no; `WallScreen` asks every part, and nothing in
  the wall names New Year.
- "Hide the wall's clock" (on): from an hour before the children's drop until the wall's bedtime. A hold moves
  neither end earlier. With no children's drop, or once it's been called off, the clock is as always.
- While it's hidden: the weekday is where the time was, in its size, with the date above it; the day's timeline has no
  now line and no shading of what's past; a frame that can't reach Themi says "Updated a while ago"; and no
  `data-` attribute or label drawn for the page to show says the time.
- What keeps its time: an event, an alert to leave the house, a timer and a dose. Getting out of the door
  matters more than the surprise.
- The night screen and a signed-in grown-up's phone always show the time.
**Energy:** none. No new stream or kind.
Tests: a minute each side of both ends; a bedtime before the drop and one after midnight; each shape of the
screen; the timeline; a stale frame; the time appears nowhere in the wall's HTML as words to read, except in
what keeps its own; every other day the golden wall is unchanged. A scenario: 5:59, 6:01, the drop at 7:00, bedtime.
Notes:
- `WallPart.hides_clock` is asked by `WallView.clock_hidden`; the wall doesn't name New Year. `desk.view(request)`
  and `desk.views(request)` know whether it's a grown-up's own phone, which always has the time. Called without a
  request, they hide it.
- It hides an hour before the time that's set, or before it landed if it was sent down sooner. A hold, or letting it
  go, brings nothing back; calling it off, or setting a later time, does.
- While it's hidden, today's line is laid from the day's start with everything on it (`lay_out_today`, `marks`),
  and the weather's hours start with the day. The weekday is a little smaller than the time (4 rem), to fit the
  room the clock had beside the buttons.
- An alert's `data-now` still holds the server's time, for its countdown; the page never shows it.
- Setting the time in chat says when the clock hides.

### NY6 · New Year: the midnight drop, the night line and the morning
Status: [x] 2026-12-31
Depends on: NY3, NY4, SN4
Read first: the plan's "The evening on the wall"; the mocks' WallNight, Midnight and Morning boards; SN4's
Notes; `wall/_night.html`; `santa_wall.morning`.
- The midnight drop: the same screen in its night colours, opening a minute before, silent whatever the setting,
  soft fireworks for 2 minutes, then back to the night screen. It says "Happy New Year!" with no names.
- The night line (`at_night`): on December 31 from the wall's bedtime until 1 am, "It's 2027 in New York.
  Chicago's next." and a red dot between the nearest midnights, in the night's greys. After midnight:
  "It's 2027 here." It never lights the screen more than the night's own words do.
- The morning (`new_year_morning`, a layer with `alerts=True`): on January 1, only when a ball has dropped, from the
  first touch: "It's 2027.", "It's 6:20. The grown-ups are up around 8.", Fireworks again (NY3's show, silent, for a minute)
  and Close. It goes when closed, on every frame, or an hour after the grown-ups' time. It never says when
  the ball came down.
- "Grown-ups are up around" (08:00) on the settings.
- The mock's A calm story and Wake somebody, and its line on who sent up fireworks, are left out (the plan says why).
**Energy:** none. No new stream or kind.
Tests: the line before and after bedtime, with a bedtime after midnight, and at 12:59 and 1:01; a home in each
of four time zones, one with no later city; midnight on and off, with the wall asleep, awake and away; an alert over it; a
children's drop let go and midnight off (no morning); closed on one frame and gone on the other; the words of
the morning never hold the children's drop time, nor "sleep" or "bed". A scenario: the whole night with both
drops, and one with neither.
Notes:
- Close and Send one up work over the sleeping wall without waking it: any layer or view marked
  `data-works-at-night` is let through by wall.js.
- The night line shows in a home with either drop on, and not in one with neither.
- The morning waits for the wall's bedtime when that's after 1 am, so it isn't there while the
  grown-ups are still up. "Fireworks again" is there only while the morning is, and not when Fireworks is None.
- NY7 adds nothing to the wall.

### NY7 · New Year: when a child asks
Status: [x] 2026-12-31
Depends on: NY4, SN6, KS3
Read first: the plan's "When a child asks"; `themi_home/santa_children.py` and SN6's Notes;
`themi_home/school_talk.py` (`HerTalk.intents`).
- "If a child asks whether it's really midnight" on the settings: say whose midnight it is (to start), or say
  to ask one of you.
- `HerTalk` intents, by plain matching, no model: when the ball drops ("In 42 minutes.", or that it's waiting for a
  grown-up, never the time on the clock), and whether it's really midnight, or New Year yet, in a list of ways a child asks it.
  The answers are the plan's, word for word, and true at every moment.
- Set to ask a grown-up: one `new_year_asked` message to each guardian with her words. Asked again that night: the
  same answer, and no new message.
- What time it is, asked while the clock is hidden, gets the true time. Themi doesn't lie about it.
- The fixed text uses her pronouns through `child.spoken(...)`.
**Energy:** nothing said; a child's question is never evidence about anyone. `new_year_asked` teaches receptivity,
like `santa_side`. A person would notice nothing.
Tests: a table of ways to ask, and near misses ("when is New Year's Day?"); before the drop, while it waits,
after it, and after midnight; a city and none; each setting; one guardian and two; her words only in that message,
never in the logs, a journal or a report; no school module. A scenario: she asks twice at the wall, and a
guardian gets one message.
Notes:
- "It's midnight in Rio de Janeiro." is only said on that minute. Before it: "Not yet. The ball lands at midnight in
  Rio de Janeiro. Ours comes later tonight.", and after it, "It was midnight in Rio de Janeiro when the ball came down."
- On January 1 it's "It's 2027 here now.", unless she asks whether it *was* midnight.
- Once the children's ball has come down, "when does the ball drop?" says so and doesn't count to midnight's, as the banner doesn't.
- Set to ask a grown-up, with no children's drop, the plain true answer is given: there's nothing to leave.
- The answer and message a guardian gets are shared with Santa's (`asked_a_grown_up.py`).
- `new_year_asked` (0002): the child and the year, for once a night. Never her words.
- This is what the wall's mic answers. A Tween's own chat has `when_ball_drops` and otherwise the model.
