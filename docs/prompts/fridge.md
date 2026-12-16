# Fridge: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| FR1 | Fridge: the group, the Leftovers module and its tools | Fridge | [x] 2026-12-07 |
| FR2 | Fridge: best-by days, ripening and the freezer | Fridge | [x] 2026-12-07 |
| FR3 | Fridge: meal ideas and meal reminders use it | Fridge | [x] 2026-12-07 |
| FR4 | Fridge: the morning line and the wall's note | Fridge | [x] 2026-12-07 |
| FR5 | Fridge: one check after the best-by day | Fridge | [x] 2026-12-07 |
| FR6 | Fridge: leftovers from cooking and takeout | Fridge | [x] 2026-12-07 |

Design source: the [Themi Fridge and Leftovers Plan](https://claude.ai/artifact/KMYz55TPg2JP3sPYeLcY4s).
On 2026-12-07 Michael asked for a fridge module group and a way to note leftovers to get
to: "a serving of ramen we should eat in the next 2 days", "a half block of tofu we should
use soon", "the avocados will be perfect tomorrow". The pantry knows only stock (plenty,
low, out) and an optional use-by date, so this is a module of its own. The prefix is FR.
Michael answered the plan's questions on 2026-12-07: the group is "Fridge" but any word
for it works (refrigerator, freezer, icebox...); a guessed day is said back, never asked
for; the morning line goes only to the person who added the item; dated talk about fridge
and freezer food goes to Leftovers, and the pantry's `expiry` keeps non-refrigerated
things; one line in the wall's note is enough for now; the LG fridge gets its own module
(the FX prompts, after these).

Rules every FR prompt keeps:

- Days are household days in the household's timezone (as the wall counts them), from
  `themi.clock`.
- An item is the household's unless someone said it's theirs; a person's own item is
  mentioned only to them.
- Words offer, never demand: "best by", "ready", "if anyone wants it"; never "you need to",
  "don't forget", "going bad", "wasted". A guessed day is said back and never framed as
  food-safety advice.
- Freezer items are never mentioned unprompted.
- Messages go through the outbox; the default run makes no network calls.

### FR1 · Fridge: the group, the Leftovers module and its tools
Status: [x] 2026-12-07
Depends on: none
Read first: the plan's "The Fridge group" and "The Leftovers module"; `themi_home/groups.py`;
`themi/modules/groups.py`; `themi_home/pantry.py` (tools, `PantryModule`);
`themi_home/meals.py` (`MealsModule`); `themi_home/home_groups.py` (`PANTRY`); P6's Notes
(near-twin tools).
- `FRIDGE = ModuleGroup("fridge", "Fridge", "What's in the fridge and freezer to get to, and
  when it's best.", 85, starter=("leftovers",))` in `themi_home/groups.py`. It shows only
  because Leftovers points at it. `MealsModule.also_in` becomes `(COOKING, FRIDGE)`.
- `themi_home/leftovers.py`, module `leftovers` (title "Leftovers"), migration in
  `leftovers_schema/`: `fridge_items` with the plan's fields (`what`, `kind`, `amount`,
  `servings`, `place`, `ready_on`, `best_by`, `guessed`, `for_member`, `status`, `added_by`,
  `added_at`, `done_by`, `done_at`, `source`). A `Leftovers` service under `keys.leftovers`.
- Tools, in a new `fridge` tool group (`home_groups.FRIDGE`): `add_to_fridge`,
  `fridge_update` (eaten, tossed, some used, moved, renamed) and `show_fridge` (soonest
  first; freezer only when asked). FR1 takes `best_by` as the model gives it; FR2 adds the
  guessing and saying back.
- The `fridge` group's words and examples: leftovers, "in the fridge", use soon, ripe, best
  by, eat by, and every word for it: fridge, refrigerator (and "frig", "refridgerator"),
  freezer, deep freeze, chest freezer, icebox, cooler. The module's aliases and the Modules
  page search take the same words. "What's in the freezer?" shows freezer items. "The
  chicken needs using by Wednesday" moves from `PANTRY` to `FRIDGE`.
- `update_pantry`'s and `add_to_fridge`'s descriptions tell them apart: the pantry is stock
  levels, and use-by dates for things kept outside the fridge and freezer (bread, a jar on
  the shelf); the fridge is one thing in the fridge or freezer to eat by a day.
- Places (the plan's "Places"; Michael, 2026-12-07: "we have 3 total fridges"): a household
  setting `places` on `LeftoversSettings`, each with a name, a kind (`fridge`, `freezer`,
  `aging`), its words, and one default. It starts with Kitchen fridge (default), Kitchen
  freezer, Flex drawer, Garage fridge, Garage freezer and Cheese fridge, with the plan's
  words ("the garage" alone fits both garage places, so it asks). The Cheese fridge only
  gets the `aging` kind here; its aging-cheese features come under a later plan.
  `fridge_items.place` is the place's id. "In the fridge" with no place goes to the default;
  the tools take the place by its words and ask "which one?" only on an equal match.
  `show_fridge` lists by place and takes one place. Removing a place moves its items to the
  default; the default can't be removed. The `fridge` group's words include fridge, freezer,
  drawer and cheese; the settings page flags a place whose words contain none of them.
Tests: the Modules page lists Fridge with Leftovers in it and Meal ideas as a guest; the
three sentences make the plan's three rows (scripted model); some used lowers servings, and
at zero it's eaten; eaten and tossed leave `show_fridge`; the six starting places and
their words, "the garage" asking which one, the default, "what's in the garage fridge?" showing only that place, a new
place, and removing one; routing evals for the fridge
examples and for each word for it, and the pantry near-twins sent both ways ("the bread is
good till Friday" stays pantry). Scenario: "we put a serving of ramen in
the fridge, eat in the next 2 days", then "what's in the fridge to use up?".
Energy: none new. What it says: food in the house and when it's best, nothing about anyone's
energy. Whose: the household's, or a member's. No `services.energy` push, no switch, no
kinds-table row, no outbox kind.

Notes:
- `themi_home/leftovers.py`, migration `leftovers_schema/0001_fridge_items.sql` (packaged in
  pyproject), `keys.leftovers`. The module is after `meals` in `family_modules` and
  `family.toml`, and has an entry point (a fresh checkout needs `make install` again).
- Places are a household setting of lines, `Name (kind): words, words` (the Modules page
  shows a tuple as one per line; there's no form for a list of records). The first is the
  default; a place's id is its name as a slug, and an item whose place is gone (removed or
  renamed) counts as the default's, so nothing is lost. "Flags a place Themi may not
  notice" is a refusal on save, with the reason, since a household setting can't warn.
- Matching: the longest of a place's words found in what they said wins; none found, a
  word of a place's name that isn't fridge/freezer/drawer/kitchen ("garage", "cheese");
  two equally, `ToolAsks` "Which one". `add_to_fridge` works out every item's place before
  saving any. `show_fridge` with "fridge", "the fridge" or "refrigerator" lists every
  place but freezers.
- Days come as their words ("in the next 2 days", "Thursday", "tomorrow", "3 weeks", an ISO
  date) and are worked out in code from the household day (`day_from`), not by the model.
- `Module.aliases` (new, core): words the Modules page search also matches. Leftovers has
  fridge, refrigerator, freezer, deep freeze, chest freezer, icebox, cooler, leftovers.
- `add_to_fridge` joined the "food and buying" twin set (now five places), so it's sent
  whenever `update_pantry` is. `update_pantry`'s and `suggest_meals`' descriptions point at
  it; "The chicken needs using by Wednesday" and "What do we have in the fridge?" moved from
  `PANTRY`'s examples to `FRIDGE`'s.
- Tests changed: routing case `pantry-expiry` ("The yogurt goes off Friday") now expects
  `add_to_fridge` (yogurt is fridge food, Michael's answer) and `pantry-expiry-shelf` ("The
  bread is good till Friday") keeps `update_pantry`; the live eval `pantry-spinach-expiry`
  likewise, with `pantry-bread-expiry` new. The routing-case count's bound went from 170 to
  190 (15 fridge cases) and the key count from 79 to 80. Golden `tools.json` regenerated:
  three new tools, and new specs for `update_pantry`, `suggest_meals` and `more_tools`.

### FR2 · Fridge: best-by days, ripening and the freezer
Status: [x] 2026-12-07
Depends on: FR1
Read first: the plan's "The best-by day"; FR1's Notes.
- A day they gave is kept (`guessed` false). "Soon" or no day: the tool's guidance gives the
  model plain household guesses (cooked leftovers 3 days, opened tofu 3, cut fruit 2, ripe
  avocados 2), kept with `guessed` true; the tool's result tells the model to say the day
  back ("I'll call it Thursday").
- Ripening: `ready_on` as said, `best_by` 2 days later unless given. "Another day" moves
  both by one.
- Freezer: moving an item to a `freezer` place keeps its row, `best_by` 3 months on.
- Aging (the Cheese fridge): the ready day as said ("ready in 3 weeks"), no guessed
  best-by day, and never checked after its day (FR5).
Tests: "next 2 days" on Monday is Wednesday, also at 11:30 pm and across a DST change; tofu
"soon" is guessed and said back; avocados ready tomorrow, then "another day"; a frozen item
keeps its row and leaves the default `show_fridge`; a cheese in the Cheese fridge gets
its ready day and no best-by guess.
Energy: none new (as FR1).

Notes:
- `Leftovers.best_by_for` is the one rule, for adding and moving: a day they gave is kept
  (`guessed` as the model says: true when it picked from the tool's guidance); none, an
  aging place has no best-by, a freezer is 90 days on, a ripening item 2 days after it's
  ready, and anything else the kind's household guess (`GUESS_DAYS`, 3 days). A guessed day
  in a fridge comes back with "say it back... never as food-safety advice"; a freezer's
  isn't said back.
- `add_to_fridge` has `guessed`; `fridge_update` has `not_ready` with `days` ("another day"
  moves the ready day, from today if it had none, and the best-by day by as much). Moving
  to a freezer sets best-by 90 days on.
- Golden `tools.json`: `add_to_fridge` and `fridge_update` specs changed (the new fields).

### FR3 · Fridge: meal ideas and meal reminders use it
Status: [x] 2026-12-07
Depends on: FR2
Read first: the plan's "Where the list shows up"; `themi_home/meals.py` (`pantry_lines`,
`Meals.prompt`, `Meals.nudge`, `log_meal`).
- With Leftovers on, `Meals.prompt` lists fridge items above the pantry, soonest first, as
  "eat first". A ripening item counts only from its ready day; freezer items not at all.
- A meal reminder that's going anyway may add one line for the soonest item: "There's ramen
  in the fridge if you want something quick." A reminder is never sent for the fridge alone.
- Marking an item eaten "just now" also logs a meal (`Meals.log_eaten`) when Meal ideas is
  on.
Tests: prompt order and the ripening rule; at most one item in a reminder, and none
without a reminder due; someone's own item only in their reminder; eaten-now logs a meal,
eaten-yesterday doesn't. Scenario: ramen in the fridge, "what should we have for lunch?".
Energy: none new. Eaten-now goes through the existing `meal` kind (EM2b); no new kind,
switch or row.

Notes:
- `Leftovers.for_meals(member, today)`: ready (a ripening item from its ready day), not in
  a freezer, the household's or this person's own; an aging place's item counts once it's
  ready. `Meals.prompt` puts "In the fridge, eat first:" above "The pantry:", each line
  naming its place ("(the garage fridge)"). The meal system prompt gains one sentence; its
  "Strongly prefer items marked "use soon"" stays as it was (a test reads it).
- A reminder that's going anyway gets one line after its first, for the soonest item; the
  no-ideas reminder gets it too. Nothing new is ever sent for the fridge alone.
- `fridge_update` has `just_now`: eaten or some eaten with it logs a meal
  (`Meals.log_eaten`, source chat). Golden `tools.json`: `fridge_update`'s spec.

### FR4 · Fridge: the morning line and the wall's note
Status: [x] 2026-12-07
Depends on: FR2
Read first: the plan's "Where the list shows up"; `themi/standard/morning.py` (`text`,
`parcels_line`, `_worth_sending`); `themi_home/wall_view.py` (`note`, `_deliveries`).
- `Leftovers.morning_line(member, day)`: "In the fridge: the ramen is best today, and the
  avocados are ready." Items best by that day or ready that day that this member added
  (Michael's answer: only the person who added it). For an `aging` place, only the ready
  day. The line names the place unless it's the default ("In the garage fridge: the
  lasagna is best today."). After the parcels line; counts in `_worth_sending`. A member preference
  (default on) turns it off.
- The wall's note: one line after parcels and before chores ("The tofu is best used by
  Thursday."), keyed per item and day so Got it and Later work as for other notes. Only the
  household's items (the wall is shared).
Tests: the line appears for best-today and ready-today and not otherwise; only in the
morning message of the person who added the item; the preference; the wall note's order, Got it, Later, and never
someone's own item. Scenario: the morning message the day the ramen is best.
Energy: none new. The line rides the morning message and the wall's note, which exist; no
new outbox kind.

Notes:
- `Leftovers.morning_line(member, day)`: what that person added (`added_by`) that's best
  or ready that day, a sentence per place in the Places order ("In the garage fridge: the
  lasagna is best today."); a freezer's never, an aging place's on its ready day only.
  `MorningMessage.fridge_line` puts it after the parcels line and counts it in
  `_worth_sending`. `LeftoversPreferences.fridge_in_morning` (default on) is on the module's
  page. "is"/"are" is a plain guess from the last word (`plural_verb`).
- The wall's note (`WallView._fridge_note`): the household's items (`for_member` null) best
  or ready on the household day, keyed `fridge-{id}-{day}`, after parcels and before chores.
  Words: "The tofu is best used today." / "The avocados (garage fridge) are ready today."
  The plan's "best used by Thursday" example is for an item due that day, so it says
  "today".
- Other non-chore notes had only Got it; a fridge note (`WallNote.later`) also has Later
  tonight, back at 9 pm. Its Got it and ✕ last until the next morning, not 12 hours, so
  it doesn't come back at 9 pm the same day.
- Also fixed FR1–FR3 lint left in `leftovers.py` and the scenario file (a long line,
  `datetime(...).date()`).

### FR5 · Fridge: one check after the best-by day
Status: [x] 2026-12-07
Depends on: FR2
Read first: the plan's "Where the list shows up" (the check) and "Energy"; the Energy Model
Plan's kinds table; how another module sends buttons through the outbox (e.g. meals'
`on_button`).
- Never for an item in a `freezer` or `aging` place.
- The morning after `best_by`, to the person who added it, once: "The ramen's past the day
  you gave it. Still there?" with Eaten, Tossed, Still good. Still good asks for a new day.
  No answer leaves it; 7 days after `best_by` it's marked `gone` quietly. Freezer items are
  never checked.
- New outbox kind `fridge_check`, with its kinds-table row: low stakes, waits for a good
  window that day, dropped rather than stacked if none comes.
Tests: sent once, the morning after; each button; Still good then a day; never a second
check for the same item; gone after 7 days; freezer items never; the row is declared in
`install(ctx)`.
Energy: one new outbox kind, `fridge_check`. What it says: nothing about energy (a yes/no
about food). Whose: the person who added the item. How it enters: not as an input; its
kinds-table row sets its timing only. No switch.

Notes:
- `Leftovers.check`, periodic `leftovers.checks` hourly: an item in a `fridge`-kind place
  past `best_by` (household day) is asked about once, to `added_by`, kind `fridge_check`,
  `Priority.LOW`, expiring at that day's end (dropped, not stacked), dedupe per item.
  `checked_at` (migration 0002) is set when it's queued, so a dropped check isn't sent again
  either. 7 days past `best_by` it's `gone`, with `done_by` null and no message. Freezer and
  aging places are neither checked nor marked gone.
- Words: "The ramen's past the day you gave it. Still there?"; "The avocados are past the
  day you gave them."; a guessed day is Themi's, so "past its best-by day".
- Buttons (handler key `fridge_check`): Eaten, Tossed, Still good. Still good edits the
  message to "Best by when, for the tofu? Or tell me a day." with Tomorrow / 2 more days /
  3 more days, which set `best_by` from today (`guessed` false). Saying a day in chat goes
  through `fridge_update` as before. There's no second check after a new day, as the prompt
  says.
- `energy_kinds = (("fridge_check", "receptivity"),)` on `LeftoversModule`.

### FR6 · Fridge: leftovers from cooking and takeout
Status: [x] 2026-12-07
Depends on: FR1 (FR2 for the guessed day)
Read first: the plan's "Where items come from besides chat"; `themi_home/cooking_wrap.py`;
`themi_home/takeout.py`.
- When a cook-screen session ends with servings left (the recipe's yield more than were
  eaten, or they say so), the wrap-up asks once: "Any going in the fridge?" with Yes, N
  servings and No. Yes adds a `leftover` named for the recipe, best by 3 days, source
  `cooking`.
- "Half the pad thai is left" after a takeout entry or a food delivery adds it through
  `add_to_fridge`, source `takeout`. Themi doesn't ask after every order.
Tests: a session with servings left asks once and only once; Yes adds the row; No adds
nothing; a session with nothing left doesn't ask; takeout talk adds an item. Scenario:
cooking the lasagna, then "two servings going in the fridge".
Energy: none new (as FR1).

Notes:
- The cook screen's wrap-up (`cooking_wrap.offer`) asks "Any going in the fridge?" after
  "Anything used up?" and before cleanup, once, when Leftovers is on and the recipe has a
  yield: what it makes at the session's scale less one serving per household member
  (`servings_left`). There is no record of how many ate, so the household's size stands
  in. The template shows "Yes, N servings" and "No" (`wrap_fridge`, `wrap_fridge_no`). Yes
  adds a `leftover` named for the recipe, best by 3 days on (guessed), source `cooking`,
  and the screen says it back once.
- `add_to_fridge` items take `source` (said, cooking, takeout), and its description covers
  takeout ("half the pad thai is left"; don't ask after an order). "Two servings going in
  the fridge" after cooking reaches the same tool with source `cooking`.
- Golden: `tools.json` (`add_to_fridge`'s spec); `handlers.json` and `jobs.json` gained
  FR5's `fridge_check` handler and `leftovers.checks` job, regenerated here.
