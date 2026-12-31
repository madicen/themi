# New Year: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| NY1 | New Year: the module, the drop worked out, and "when does the ball drop?" | New Year | [x] |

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
