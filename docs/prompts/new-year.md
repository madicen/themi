# New Year: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| NY1 | New Year: the module, the drop worked out, and "when does the ball drop?" | New Year | [x] |
| NY2 | New Year: the banner, the countdown and the ball | New Year | [x] |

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
