# Cooking companion: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| CK1 | Cooking companion: the cook screen on /session | Cooking companion | [x] 2026-11-08 |
| CK2 | Cooking companion: amounts for this step | Cooking companion | [x] 2026-11-08 |
| CK3 | Cooking companion: the timer rail | Cooking companion | [x] 2026-11-08 |
| CK4 | Cooking companion: look-ahead | Cooking companion | [x] 2026-11-08 |
| CK5 | Cooking companion: company in the kitchen | Cooking companion | [x] 2026-11-08 |
| CK6 | Cooking companion: pantry, swaps and wrap-up | Cooking companion | [x] 2026-11-08 |
| CK7 | Cooking companion: kitchen-proof settings and energy | Cooking companion | [x] 2026-11-08 |
| CK8 | Cooking companion: push-to-talk | Cooking companion | [x] 2026-11-08 |
| CK10 | Cooking companion: full screen in Telegram | Cooking companion | [x] 2026-11-08 |
| CK11 | Cooking companion: the kitchen tablet | Cooking companion | [x] 2026-11-08 |
| CK12 | Cooking companion: the tablet layout | Cooking companion | [x] 2026-11-09 |
| CK13 | Cooking companion: quiet chat while a screen is open | Cooking companion | [x] |
| CK14 | Cooking companion: set the mood | Cooking companion | [x] 2026-11-18 |
| CK15a | Cooking companion: a mix played from its recipe | Cooking companion | [x] 2026-11-18 |
| CK15b | Cooking companion: Themi picks the mix from the title | Cooking companion | [x] 2026-11-18 |
| CK16 | Cooking companion: the shell (header, menu, dock, sheets) | Cooking companion | [x] |
| CK17 | Cooking companion: the step rail with its stages, and one Next | Cooking companion | [x] |
| CK18 | Cooking companion: one-line timers and the oven line | Cooking companion | [x] |
| CK19 | Cooking companion: ingredients, and the pencil for a note | Cooking companion | [x] |
| CK20 | Cooking companion: what the mock didn't draw | Cooking companion | [x] |

Design source: the [Themi Cooking Companion Plan](https://claude.ai/artifact/YFoS2zvhe7NqJ89yR3Hoqw),
section "The quieter screen (CK16 to CK20)", and the interactive mock it was approved from,
[Themi session screens redesign](https://claude.ai/artifact/7iNscnv6RwzC2MCGsnpRT9) (read it with
the artifact tools: `Main.dc.html` is the cook screen, `Session.dc.html` the body double; its
boards show iPad at 1180×682 and a phone at 390×760). On 2026-12-16 Michael sent four pictures
of the cook screen on the iPad: the important things don't fit on one screen; timers sit side
by side instead of one line each; the chime volume and the music player always show; the step
tabs leave out preheat and prep, don't scroll and cut their titles off; the buttons at the top
right don't match the page; and every line of All ingredients has a "Note" link under it, so
the list can't be read. The body double page (BD6a, BD6b) shares most of it.

Michael approved two things on 2026-12-16: smaller taps (60 px for Back and the main move, 44 px
for rows and other buttons, where the plan had 64), and one [Next] before the steps in place of
[Done] and [Skip], so moving on no longer records whether it was done.

Rules every prompt here keeps (CK16 to CK20, BD6a, BD6b):

- The screen works after each prompt. A part a later prompt redraws keeps working in the new
  shell until then, even if it looks like its old self.
- Nothing the old screen could do goes away without the plan saying so. The mock doesn't draw
  everything: what it leaves out is in CK20's list, and a prompt that moves one of those keeps
  it working.
- No framework, build step, CDN or inline style (the page's CSP). The server draws the regions,
  `cook.js` redraws them from `/session/cook/view` and sets widths itself. The mock's code is a
  picture to match, never copied in.
- A redraw (the 5 s poll, a timer, a tap in chat) never closes an open sheet, moves the scroll,
  loses typed words or takes the focus. Music keeps playing through it.
- Nothing moves by itself under a finger: rows fold, reorder or close only on a tap or when the
  step changes. The one exception is a timer ending, which comes first.
- Sheets are dialogs: a name, focus kept inside and given back on closing, Escape, ✕ and a tap
  outside. Anything that opens says so (`aria-expanded`). Reduced motion turns off slides and
  smooth scrolling.
- The three looks (dark, light, kitchen) and every text size (up to 200%) work in each new part.
- The browser tests look at 1180×820, 1180×682 (an iPad with Safari's bars), 1024×768, 768×1024
  and 390×844: the page doesn't scroll, nothing runs off the side, nothing covers the dock, and
  taps are at least the plan's sizes. A test that holds the old layout or 64 px is changed to
  the new words, and the commit says which and why; what it protected is still tested.
- Look at each new screen in Chrome beside the mock before finishing, not only through tests.



Design source: the [Themi Cooking Companion Plan](https://claude.ai/artifact/YFoS2zvhe7NqJ89yR3Hoqw).
Read it with the Claude Docs tools, like the other plans. It is body doubling for the
kitchen: one full-screen cook screen, propped up while cooking, showing the step, that
step's amounts at the session's scale, and every running timer, with Themi quietly there.
It adds no new session engine: `themi_home.cooking.Cooking` (RC3a-c) stays the one source
of state, and the chat step card and the cook screen are two views of it. Its decisions
(2026-11-08):

- `/session` is one entry point, not one screen: it opens whatever session is going on. A
  cooking session gets the cook screen, a body-double session its own page. They share
  only the plumbing (sign-in, polling, the chameleon, music, chat). `/recipes/kitchen`
  redirects there and RC6's kitchen view is retired.
- A tablet propped up in landscape is the main screen; a phone works too. The Cozyla wall
  isn't planned.
- Two people cooking one recipe share one step, as a group session does now. Split lanes
  ("you're on the sauce, I'm on the rice") are a later CK9, not planned yet.
- A timer's end is a chime and a slow full-screen pulse of the accent colour (never a
  strobe), repeated every 30 s until tapped, plus RC3c's urgent Telegram line.
- Push-to-talk comes in V1 (CK8), only where the browser has speech recognition, and off
  until each person turns it on. No always-listening voice.
- No step pictures (BD4b) while cooking. No appliance control, nutrition or video.

### CK1 · Cooking companion: the cook screen on /session
Status: [x] 2026-11-08
Depends on: RC3c, BD3a, RC6
Read first: the plan's Summary, "What the family sees", "How it fits the codebase" and
"Data model and recipes"; BD3a's and RC3a-c's notes; `themi_home/web/session_pages.py`,
`templates/session.html`, `static/session.js`; RC6's `kitchen_values` in
`web/recipe_pages.py`.
- `Cooking.state(member)`: a dict shaped like `BodyDouble.state`, with `kind: "cooking"`:
  phase, the recipe's name and scale words, the step (label, its parts, "Step 3 of 7"),
  the peek line (the next step), the ahead / gather / prep lists with their ticks, running
  timers (label, `ends_at`, fired or not), the buttons, `seq` and `now`. Never the energy
  level. `/session/state` returns the body double's state when one is going on, else
  cooking's, else `{"active": false}` (the plan's order).
- The cook screen: its own template (`cook.html`, regions in partials) rendered by
  `GET /session` when the current session is cooking. Landscape: the step on the left with
  [Back] [Next] (or [All done]) under it; the timer rail on the right. Portrait stacks
  them. Phases ready, gather and prep show their lists, tappable to tick. Timer cards here
  are read-only countdowns from the server's `ends_at` (CK3 adds the controls), and the
  step's RC3c timer offers are chips that start one. Swipe left and right as Next and Back.
  Tap targets at least 64 px, step text at least 28 px. Wake lock as `session.js` does.
- Moves: `POST /session/cook/{id}/act` (not BD3a's `/session/{id}/act`: cooking and
  body-double sessions are separate tables, so their ids collide). Actions next, back,
  goto, tick, untick, timer start, all done, stop. CSRF-checked, an old `seq` does
  nothing, someone else's session is 404, a group session is open to either partner. Each
  calls the method the chat buttons call, then redraws the chat card through `StepCard`.
- [Open in kitchen view] on the chat card, opening the Mini App as BD3a's [Open] does.
  `/recipes/kitchen` and its `state` / move routes redirect to `/session`; `_kitchen.html`
  and `kitchen.js` go.
- One migration in the home pack's track for the whole companion: `cooking_sessions` gains
  `used`, `ahead_done`, `energy_at_start`, `hour_of_week`, `seq`; `cooking_timers` gains
  `label`; new `cooking_links` (recipe_id, hash, data, created_at). `seq` bumps on every
  move from either view; `energy_at_start` and `hour_of_week` are kept at start as BD1a
  keeps them.
Tests: unit tests for `Cooking.state` in every phase (no energy anywhere in it), `seq` on
each move; integration for the page and act route (owner only, either partner on a group
session, stale `seq`, the redirect, a page tap editing the chat card on the fake outbox);
browser test (as `test_session_page_browser.py`): Next moves the session, the countdown
runs from server times; scenario: "next" typed in Telegram shows on the page at the next
poll.

Notes:
- The Cooking Companion Plan couldn't be read from this session (the Docs and Artifact tools
  both refused it: not shared with this account), so CK1 to CK8 follow the prompts and the
  decisions above. Worth a look against the plan when it's readable.
- `themi_home/cooking_screen.py` holds the screen's `state` and `act`; `Cooking.state` and
  `Cooking.act_from_page` call them. The state: `kind`, `id`, `seq`, `now`, `phase`, `recipe`,
  `heading`, `scale_words`, `group`, `line`, `step` (index, label, text, group, words "Step 2
  of 3", first, last), `peek`, `ahead` / `gather` / `prep` (each with its tick), `offers` (the
  step's timer chips), `timers` (id, label, ends_at, fired, text), `buttons`, and `drawn`, a
  fingerprint of what's shown: the page polls `/session/state` and fetches its regions from
  `GET /session/cook/view` only when `drawn` changed (a move, or a timer firing).
- A partner sees and taps a group session's screen (`session_for`: their own, else the
  group's). Ticks on the ahead and prep lists are kept as `done` in those JSON lists, not
  new columns. A timer chip on the page starts the timer without the chat's "Timer set"
  line (the card is redrawn).
- `_save` bumps `seq` on every move (so `show` does) and `end` bumps it too; a new phase or
  step sets `step_since`.
- The one migration is the cooking module's own track (`themi_home/cooking_schema/0001`),
  and carries every column the companion needs, not only CK1's: also `step_since`,
  `stuck_said`, `line`, `line_at`, `page_at` and `wrap` on `cooking_sessions` (CK3, CK5,
  CK6) and `cleared_at` on `cooking_timers` (CK3's "until the card is tapped").
- `cook.js` is its own script; it copies `session.js`'s plumbing (session header, reload with
  a ticket, the error report, wake lock) rather than sharing a file, so the body double page
  is untouched. A body double page that sees a cooking state reloads into the cook screen.
- Tests changed: RC6's `test_the_kitchen_view_moves_the_chat_card` became
  `test_cook_this_opens_the_cook_screen` (the kitchen view is gone; [Cook] lands on
  /session); `test_a_packs_static_files_are_served_under_its_name` reads `session.js`
  instead of the deleted `kitchen.js`; `page_in_chrome` takes the selector it waits for and
  a window size. `routes.json` gains the two cook routes.
- Browser tests run where `google-chrome` or `chromium` is on PATH (on a Mac, a two-line
  wrapper for Chrome.app does it).

### CK2 · Cooking companion: amounts for this step
Status: [x] 2026-11-08
Depends on: CK1, RC2b
Read first: the plan's Features "Amounts"; RC2b's notes (`scale_for`, `scale_line`);
RC3a's prep notes (the cached call and the dropped-line check, which this copies).
- Step links: which ingredient lines a step uses. Rule first: the line's item name (by
  `name_key` and `stem`) is in the step's words. When the rule finds nothing for a step
  that has amounts or ingredient words, one structured call (`cooking_links`, on the
  `recipes` route through `themi.ai.router`) maps steps to line numbers, recipe in a data
  block, cached in `cooking_links` until the recipe's words change. A link whose item isn't
  in its line is dropped. No model: rule links only.
- The Amounts panel in cook: "This step uses" with only the linked lines, scaled; [All
  ingredients] opens the full list in a drawer, grouped as the recipe groups it. A tap
  marks a line used (struck through, kept in `used`); a second tap unmarks.
- The scale switcher (½, 1, 2, "for N") on the screen, the `scale` act. Every amount
  rescales; the screen says once "Now for 6.", and the chat card's next redraw uses it.
- Units: a preference (CR7a) "As written" or "With grams"; the latter shows a weight only
  where the line already gives one ("1 cup (130 g)"). No conversion the recipe doesn't
  state.
Tests: rule links for every fixture step; model links kept and dropped; the cache by hash;
scale mid-session; used ticks shared by both views; evals: links for 15 recipes (each
really used in that step, none added).

Notes:
- `themi_home/cooking_links.py`: `rule_links`, `gaps`, `StepLinks` (`links`, `ensure`,
  `ask`), `with_grams`. The rule takes every word of the item, or its last word when that
  names a food alone (not "powder", "sauce", "oil", "milk"... in `GENERIC`): every word only
  missed "the flours" for "white whole wheat flour". The model's links fill only the steps
  the rule left empty (a gap: no link, and amount or "ingredients" words); its item must
  share a stemmed word with its line.
- The links call is made only for the screen: `Cooking.prepare(member)`, from `GET
  /session`, `/session/cook/view` and the act route, and only in the cook phase. The chat
  card doesn't use links, so chat-only cooking makes no new call. Tests that reach the steps
  of a recipe with a gap (Ranch) queue a `{"steps": [...]}` response.
- `CookingPreferences` (module `cooking`): `cooking_units` ("written" or "grams") for now;
  `on_form` shows the cooking fields only inside the body double section (CK7 adds them
  there). No conversion: "With grams" moves a weight the line gives ("(130g)") next to its
  amount as "(130 g)", keeping "1 Tbsp + 1 tsp" together.
- The state's `amounts` (in the cook phase): `uses` (this step's linked lines, scaled,
  each with `used`), `groups` (every line for the drawer) and `units` (the viewer's).
  `scales`: the ½ / 1× / 2× options with `on`, `makes`, `for`. A tap's one-off line comes
  back as `said` beside the state ("Now for 6.", or why not), shown for 4 s; `act` returns
  a `Tapped(ok, said)`.
- "for N" on a recipe that doesn't say how many it makes says so and changes nothing (the
  chat's set_recipe_yield is the way to give it one).
- Eval: `tests/evals/test_cooking_links_evals.py`, 15 recipes (the fixture's 12 with steps
  and 3 written in the eval); passes at 13 clean. Not run here (no eval backend).
- Tests changed: CK1's page test and RC6's [Cook] test queue the links call (Ranch's one
  step is a gap); the browser countdown test picks the timer chip under `.cook-offers`
  (the scale switcher's chips come first now).

### CK3 · Cooking companion: the timer rail
Status: [x] 2026-11-08
Depends on: CK1
Read first: the plan's Features "Timers"; RC3c's notes (`CookingTimers`, the
`cooking.timer` job, urgent delivery).
- Timer cards: label ("Sauce, step 3", or a custom label), a big countdown, [+1] [+5]
  [Cancel]: the same methods as typed "add 2 minutes" and "cancel the timer", the job
  rescheduled on `themi.clock`.
- [+ Timer]: presets 1, 3, 5, 10, 15, 30 min and a number field; the label is the current
  step unless they type one (`cooking_timers.label`).
- When `fired_at` appears in the state: the card turns accent, says "Time's up", and the
  page plays a short chime and pulses the whole screen in the accent colour (slow, never a
  strobe; reduced to a steady border under `prefers-reduced-motion`). Both repeat every 30 s
  until the card is tapped (`timer clear`). RC3c's urgent Telegram line is unchanged.
- Chime volume: a preference beside the music volume. The soonest timer shows in the
  header while a drawer is open.
- Ending a session with timers running asks [Keep timers] [Cancel them] on the screen as in
  chat; kept timers stay on the screen until they fire and are cleared.
Tests: unit tests for custom labels, +1/+5 rescheduling, clear; browser test: chime and
pulse when `fired_at` appears (audio faked), repeating until tapped, the reduced-motion
form; scenario: Pancakes with two timers running at once, firing in order on a frozen
clock, both shown and cleared on the page.

Notes:
- `CookingTimers.add`, `cancel` and `clear` take one timer (the owner's only); typed "add 2
  minutes" now goes through `add`. A moved timer's queued job sees the later end and queues
  itself again (as before). `start(..., label=)`: their own label (40 characters), else
  `default_label` ("Sauce, step 3" when the step has a group, else "Step 3").
- Screen taps: `timer` (`minutes` from a preset button, or `typed`, and `label`),
  `timer_add` (`timer`, `minutes`), `timer_cancel`, `timer_clear`, `timers_keep`,
  `timers_cancel`. Timer taps don't bump `seq` (nothing on the chat card changes); `drawn`
  changes, so the screen redraws.
- The ending: an ended session stays on the screen (`Cooking.recent_ended`, up to 3 hours)
  while it has timers to show. The state then has `phase: "done"`, `ended`, `outcome`, and
  `ask_timers` until [Keep timers] or [Cancel them] is answered, on the screen or in chat
  (`Cooking.answer_timers`, kept in `wrap["timers"]`, asked once). Only timer taps work on
  an ended session. A [Stop] in the screen's header ends it, as typed "stop" does.
- The alert, in `cook.js`: when a fired timer is drawn, `ring()` (a WebAudio chime at the
  chime volume, and the `.cook-pulse` overlay's 3 s fade to 35% accent, twice) and again
  every 30 s (`themiCook.alertEvery`) until no fired timer is shown. Under
  `prefers-reduced-motion` the overlay is hidden and the screen gets a steady 12 px accent
  border. `themiCook.playChime` replaces the chime (the browser test fakes it).
- Chime volume: `CookingPreferences.cooking_chime_volume` (70), saved from the rail's slider
  by `POST /session/cook/chime` (new in routes.json, as `/session/music` saves the music's
  volume). CK7 puts it in Settings too.
- The soonest running timer shows in the header while the All ingredients drawer is open.

### CK4 · Cooking companion: look-ahead
Status: [x] 2026-11-08
Depends on: CK2
Read first: the plan's Features "Look-ahead" and "Phrasing and energy"; RC3a's
`ahead_of_time` finders in `cooking.py`.
- RC3a's finders run over the steps still to come (preheat, boil water, soak, rest,
  marinate), each item tied to the step it's for. The strip shows the nearest one as an
  offer: "Step 5 wants the oven at 400°F. Start it now?" [Done] [Later]. [Later] hides it
  until the step before that one; both are kept in `ahead_done`. Nothing to say, no strip.
- "While that simmers": when a timer of 10 min or more is running, the strip may name what
  the next step uses, from CK2's links and RC3a's prep words only ("Step 4 uses the
  scallions, sliced."). Never a model's advice.
- Phrasing as the plan's table: offers, never "you should" or "don't forget".
Tests: unit tests for later-step finding on the fixture (Alfredo Sauce's soak and
preheat), [Later] returning at the right step, the simmer line only with a long timer;
scenario: Alfredo Sauce, the preheat offered from a later step and brought back after
[Later].

Notes:
- `themi_home/cooking_ahead.py`: `look_ahead(recipe)` finds, per step part, a preheat (RC3a's
  `PREHEAT`), water to boil, a soak ("soak", "soaking", not "soaked": that was done before),
  a marinade and a rest, each keyed `kind:part`. `offers` keeps those for parts still to
  come (all of them before the steps), nearest first; `strip` shows the nearest offer, else
  the simmer line, else nothing. Must-do kinds (CK7): preheat, soak, marinate.
- The ready phase already lists every preheat and soak (RC3a, unchanged). What it listed
  and they said [Done] to (or ticked on the screen) isn't offered again; what they skipped
  comes back, tied to its step. For that the ready phase's [Skip] now sends `skip` (it sent
  `next`, the same move); [Done] marks the ready list done. Typed "skip" there does too.
- [Later] keeps `{"status": "later", "at": <part>}` in `ahead_done`; the offer is back only
  on the part just before its step, and only when [Later] was said earlier than that.
  Answers save through `Cooking.save` (`seq` bumps; the chat's card isn't edited).
- The simmer line: a timer of 10 min or more running, and the next step (not the second
  half of this one) has CK2 links: "Step 4 uses the scallions, sliced." (item, plus the
  line's note when it has RC3a's prep words).
- Deviation: the fixture's Alfredo Sauce has no oven step, and every fixture preheat is in
  step 1, so the tests use "Alfredo Sauce" baked over pasta (the fixture's lines plus
  scallions, and a fourth step that preheats and bakes), defined in
  `tests/unit/test_cooking_look_ahead.py`.

### CK5 · Cooking companion: company in the kitchen
Status: [x] 2026-11-08
Depends on: CK1, BD3b, BD5c
Read first: the plan's Features "Company" and "Phrasing and energy"; BD3b's and BD5's
notes; `body_double_scene.py`. BD3b is `[~]`: if its chameleon isn't there yet, build the
rest and leave the scene's cooking states in Notes for BD3b.
- The chameleon in a cooking scene (apron, a stool by the counter). `pick_state` gains
  cooking states: watching, stirring while a timer runs, cheering on [All done].
- Themi's lines only at boundaries, through the outbox and shown on the screen's line:
  the start ("I'm here. Pancakes for 4, whenever you're ready."), a phase change, a timer's
  end, All done. BD1b's stuck line once a session, after 20 min on one step with no tap and
  no timer running.
- Music and Spotify as on the body double page, with BD5c's suggestion for cooking.
- Ask Themi: the chat drawer, the message going to the agent as typed chat does, with
  RC3a's open item (recipe and step as data). Answers show in the drawer and in Telegram as
  now.
Tests: unit tests for the cooking scene states, the stuck line's once-only rule and its
silence while a timer runs; scenario: "how much garlic?" asked in the drawer answered from
the scaled recipe; evals: the companion's lines against the plan's phrasing table.

Notes:
- BD3b is still `[~]`, but its chameleon and scenes are there, so the cooking scene is built
  on them: `scene-cooking` in `scenes.svg` (tiles, a counter with a hob and a steaming pot,
  a stool) and `prop-apron` / `prop-spoon` on the chameleon. `pick_cooking_state`:
  `cheering` for 20 s after [All done], `stirring` while a timer runs, else `watching`.
  `FLAGS` gains the two new states; their CSS is in `themi.css` beside BD3b's.
- The company bar (`cook/_company.html`: the scene, Themi's line, music, Ask Themi) is
  drawn once with the page and kept live by `cook.js` from the state; it's left out of
  `drawn` (`UNDRAWN`), so redrawing the regions never stops the music.
- Lines (`Cooking.say`): the start ("I'm here. Alfredo Sauce for 4, whenever you're
  ready."), each phase (`PHASE_LINES`), a timer's end ("Time's up: Step 3.") and All done.
  All show on the screen's line. Deviation: they go through the outbox only while the
  screen is open (it asked for its state in the last 2 minutes, `page_at`), as
  `cooking_company` messages; a chat-only session's card already says each of these, so
  chat stays as it was. A timer's end and All done never send (RC3c's urgent line and the
  card already did).
- The stuck line: `cooking.stuck`, every 5 minutes (jobs.json): in the cook phase, 20
  minutes since the step began and since the last tap, no timer running, once a session
  (`stuck_said`), BD1b's `STUCK_TEXT`.
- Music: the body double page's loop player (`BodyDouble.music_state`, saved by
  `/session/music`), with BD5c's suggestion: `DEFAULTS["cooking"]` is lofi ("Some lofi
  while you cook?"), or their own sound again. Cooking sessions don't record what played,
  so there's no learned pick yet. Spotify: their playlists read once a session in
  `Cooking.prepare` (kept in memory) and ranked with `FITS["cooking"]` (kitchen, cook,
  dinner, dance...); `/session/spotify` now serves a cooking session too.
- Ask Themi: `POST /session/cook/chat` (routes.json) sends the text to the agent as their
  own chat, like BD3b's break chat; RC3a's open item carries the recipe at the session's
  scale as data. The drawer lists the conversation since the session began, without the
  step card's and timers' messages.
- Evals: the companion's lines are fixed words, not a model's, so their phrasing is a unit
  test (`test_the_lines_are_offers_or_plain_words`), not an eval.
- Test changed: `test_home_modules`' Cooking row lists the new `cooking.stuck` job.

### CK6 · Cooking companion: pantry, swaps and wrap-up
Status: [x] 2026-11-08
Depends on: CK2, 25
Read first: the plan's Features "Pantry and groceries" and "What the family sees" step 7;
prompt 25's notes (`update_pantry`, `grocery_list_add`); RC5's save offer.
- Gather marks a line "might be out" when the pantry has its item out or probably low.
  A tap offers [Add to groceries] (staged as `grocery_list_add` through
  `themi.autonomy.stage`) and [Ask for a swap] (a chat question in the drawer, the pantry
  as data).
- After [All done]: the warm line, RC5's save offer for a web recipe, then "Anything used
  up?" with the session's ingredient items as chips; each tap stages `update_pantry` as
  "used the last olive oil" does. Then "Want company for cleanup?" [Yes] [Not now]: Yes
  starts a BD Sprint Partner session "Clean up after Pancakes" (with the dishwasher's
  status line if that module is on), and `/session` turns to it.
- All offers once, none repeated, nothing said if they leave the screen.
Tests: unit tests for "might be out", staged grocery add and pantry updates (nothing
applied before its tier allows), the cleanup handoff; scenario: Pancakes ending with
butter marked used up and cleanup company accepted.

Notes:
- `themi_home/cooking_wrap.py`. "Might be out": the line's item (CK2's reading) is `out` or
  `low` in the pantry (low is what prompt 25's prediction sets, so "probably low" is
  covered). A tap on "Might be out" opens [Add to groceries] (`grocery_list_add` through
  `autonomy.stage`, or "already on the grocery list") and [Ask for a swap], which sends "I
  might be out of miso. What could I use instead in the Alfredo Sauce?" to the agent as
  their own chat and opens the drawer; `wrap["swap"]` then adds the pantry, as data, to
  the cooking open item.
- The wrap-up after [All done] is on the screen only, one offer at a time, each once, kept
  in `wrap`: CK3's timers question first, then RC5's save offer (a web recipe; [Save to
  cookbook] calls `CookbookSave.offer`, whose preview and approval go to chat), then
  "Anything used up?" (chips of the recipe's items, not water; [That's all] moves on), then
  "Want company for cleanup?". An ended session stays on the screen while one is open.
- A used-up chip does what `update_pantry` does for "used the last olive oil": the item is
  `out` at once (as in chat), and a staple is staged for the grocery list through the tiers
  (nothing on the list before a yes). Not a staple: only marked out.
- [Yes] to cleanup: `BodyDouble.start(mode=SPRINT, label="Clean up after <recipe>")`, its
  start sent to chat with `Dishwasher.status_line()` ("The dishwasher is running now.",
  "...last finished at 7 am.") when that module is on; the cook screen's state goes
  inactive and the page reloads into the sprint.
- Deviation: the fixture's Pancakes has no butter, so the scenario marks the almond milk
  used up.
- Test changed: CK1's state test expects the gather lines' new `maybe_out` and `item`.

### CK7 · Cooking companion: kitchen-proof settings and energy
Status: [x] 2026-11-08
Depends on: CK1, CK2, CK3, CK4
Read first: the plan's Features "Hands-free and kitchen-proof" and "Phrasing and energy";
CR7a's preferences and CR7d's settings sections.
- Preferences under "Cooking" in the Body double settings section: text size (A- A+ on
  the screen too), theme (light, dark, kitchen high-contrast), steps view (one at a time,
  or the whole list with the current one marked), units (CK2), chime volume (CK3).
- Low energy at start (as BD1a reads it): the screen leans lighter. The strip shows only
  must-do items (preheat, soak), optional steps fold under "(Optional) 1 more", and gather
  offers [Skip the checklist]. Nothing says why; the state carries only the effect.
- Layouts checked at 1024 px landscape (the main one), 768 px portrait and 390 px.
Tests: unit tests for each preference in the state, the low-energy effects with no energy
word anywhere; browser tests at the three widths (nothing cut off, no horizontal scroll).

Notes:
- `CookingPreferences` now: `cooking_units`, `cooking_chime_volume`, `cooking_text_size`
  (80-200%, stepped by A- A+ through `TEXT_SIZES`), `cooking_theme` (`auto`, as the device,
  is the default, beside light, dark and kitchen), `cooking_steps_view` (`one` or `all`).
  They're the viewer's own, so two people on one group session each get theirs.
- Settings: a "Cooking" part inside the Body double section (`id="cooking"`).
  `test_the_family_form_is_as_it_was` now lists the five fields added since CR7a, by
  prompt, beside the CR7a snapshot (still exact).
- On the screen: A- A+ post to `POST /session/cook/prefs` (routes.json), which also takes
  `theme` and `steps_view`. The CSP allows no inline styles, so the size is
  `data-text-size` on the body with a CSS rule per step, and the theme `data-theme` with
  its tokens. Kitchen: black, white and a yellow accent, thicker borders, bold step text.
- The whole list: `steps` in the state (label, text, current, done, folded), the current
  step at full size and marked.
- A low level at the start (`energy_at_start == "low"`, kept as BD1a keeps it): the strip
  offers only must-do items (preheat, soak, marinate); an optional step ("optional", "if
  you'd like", "if desired", "if using"...) is folded under "(Optional) 1 more"; gather
  has [Skip the checklist]. The state carries `skip_checklist` and each step's `folded`,
  never the level or the reason.
- Browser tests: 1024×768, 768×1024 and 390×844 (no horizontal scroll, nothing past either
  edge, step text at least 28 px, move buttons at least 64 px, the rail beside the step in
  landscape and under it in portrait, the drawer open too), and a phone at 200% text in
  the kitchen theme with the whole list.

### CK8 · Cooking companion: push-to-talk
Status: [x] 2026-11-08
Depends on: CK1, CK3
Read first: the plan's Features "Hands-free and kitchen-proof" (push-to-talk) and the
decision above.
- A large mic button on the cook screen, shown only where the browser has speech
  recognition (`SpeechRecognition` or `webkitSpeechRecognition`) and only once the person
  has turned on "Voice on the cook screen" in Settings, whose words say Chrome sends the
  audio to Google to recognise it. Hold or tap to talk; one phrase per press.
- The text goes to the same handler as a typed line (`POST /session/cook/{id}/say` into
  RC3's text handlers): "next", "back", "repeat", "go to step 4", "add two minutes", "how
  long left", "cancel the timer". Anything else goes to Ask Themi. The words heard show
  briefly under the button.
- Telegram voice notes keep working as now.
Tests: integration for the say route (each phrase, the opt-in off is 403); browser test
with a faked recognizer: the button hidden without support or the setting, "next" moving
the session.

Notes:
- `CookingPreferences.cooking_voice` (off), a checkbox "Voice on the cook screen" in the
  Cooking part of Settings, whose words say Chrome sends the audio to Google to recognise it
  and that nothing listens until the button is pressed.
- `themi_home/cooking_voice.py`: `plain` turns the words into a typed line (lower case, no
  end punctuation, "two" as 2, "a minute" as 1 minute, "5 more minutes" as 5 minutes);
  `say` puts it through `Cooking.on_text` and `CookingTimers.on_text`, the handlers a typed
  line meets, with `in_group` set for a partner on a group session. "How long left" also
  comes back on the screen (`said`). Anything else is Ask Themi (the drawer opens).
- `POST /session/cook/{id}/say` (routes.json): 404 for a session that isn't theirs or has
  ended, 403 while their setting is off. The answer is the state with `heard`, `said` and
  `open_chat`.
- The button is only on the page with the setting on, hidden until the script finds
  `SpeechRecognition` or `webkitSpeechRecognition`. Hold to talk (stops when let go, after
  400 ms) or tap (the recognizer stops itself after one phrase); `continuous` off. The
  recognizer is looked up at each press. The words heard show under the button for 4 s.
- Telegram voice notes are untouched.
- Tests changed: the settings form list and CK7's view dict gain `cooking_voice`.

### CK10 · Cooking companion: full screen in Telegram
Status: [x] 2026-11-08
Depends on: CK1, CK7
Read first: the plan's Features "Hands-free and kitchen-proof"; Telegram's Mini App events
(core.telegram.org/api/web-events); `static/session.js`'s sign-in; `web/site.py`'s CSP.
- `static/miniapp.js`, loaded by `session.html` and `cook.html`: a small bridge to Telegram
  (`TelegramWebviewProxy.postEvent`, else `window.external.notify`, else a message to the
  parent frame), and `window.Telegram.WebView.receiveEvent` for what comes back. Not
  Telegram's own script: the page carries a session token and its CSP stays `'self'`.
- It only acts inside Telegram (`tgWebAppPlatform` in the address's hash, or the proxy
  present). Both pages send `web_app_ready` and `web_app_expand`. The cook screen also,
  from Mini App version 8.0 (`tgWebAppVersion`): `web_app_request_fullscreen` and
  `web_app_setup_swipe_behavior` with vertical swipes off (7.7). Older versions only expand.
- Safe areas: `web_app_request_safe_area` and `web_app_request_content_safe_area`; their
  insets become `--tg-safe-*` and `--tg-content-*` on the page, and the cook screen's
  padding keeps clear of them (Telegram's close and menu buttons float over full screen).
- The cook screen's [Full screen] button (CK11's) works in Telegram too: it asks to leave
  or re-enter full screen, its label following `fullscreen_changed`.
Tests: browser test with a faked `TelegramWebviewProxy` (events recorded): the cook screen
asks for full screen and no swipes on 8.0, only expands on 7.0, the body double page only
expands, a `content_safe_area_changed` moves the header down; outside Telegram nothing is
sent.

Notes:
- `themi_home/web/static/miniapp.js`, loaded before each page's own script. Inside Telegram
  is `tgWebAppPlatform` in the hash or `TelegramWebviewProxy` present; what it found is kept
  in `sessionStorage` (`themi_tg`) for a reload whose address lost the hash. It exposes
  `window.themiMiniApp` (`inTelegram`, `canFullscreen`, `isFullscreen()`,
  `toggleFullscreen()`, `onChange(fn)`, `send`), which CK11's button uses.
- Swipe behaviour from 7.7, full screen and safe areas from 8.0, as Telegram's docs version
  them. Orientation isn't locked: a phone turned on purpose should still turn.
- `cook.css`: `--cook-top` / `--cook-bottom` / `--cook-left` / `--cook-right` take the
  larger of the browser's safe area and Telegram's (`--tg-safe-*` + `--tg-content-*`); the
  page, the ingredients drawer, Ask Themi and the soonest-timer badge use them.
- `page_in_chrome` gained `before` (a script run before the page's,
  `Page.addScriptToEvaluateOnNewDocument`) and `hash`.
- Check on a real phone and tablet: the faked proxy can't show what Telegram's floating
  buttons cover.

### CK11 · Cooking companion: the kitchen tablet
Status: [x] 2026-11-08
Depends on: CK10
Read first: the plan's Features "Hands-free and kitchen-proof" and its open question on a
kitchen device sign-in.
- A [Full screen] button in the cook header where the browser offers the Fullscreen API
  (`document.fullscreenEnabled`, or webkit's on an iPad), hidden where it doesn't
  (iPhone Safari) and when the page already runs full screen as an installed app. It toggles
  "Full screen" / "Exit full screen" with `fullscreenchange`. The wake lock is taken again
  after the change.
- Installable: `/session/manifest.webmanifest` (name Themi, start `/session`, scope
  `/session`, `display: standalone` with `display_override: ["fullscreen"]`, the theme's
  colours), PNG icons 192 and 512 (and maskable) plus an apple-touch-icon, the iOS
  web-app metas. Both `/session` pages link it.
- Sign-in in a plain browser: `/session` opened signed out and not in Telegram shows how to
  sign in (/site in Telegram, or [Sign in] to the signed-out page with Google), not "Opening
  your session…".
- No new kind of sign-in: the tablet is signed in as a person (the plan's open question).
Tests: the manifest route and its fields, the icons served; browser test: the button shown
and toggling with a faked Fullscreen API, hidden without it; the signed-out page in a plain
browser shows the sign-in help. `tests/golden/routes.json` gains the manifest route.

Notes:
- `GET /session/manifest.webmanifest` (`id`, `start_url` and `scope` all `/session`;
  `display_override` fullscreen then standalone; the light theme's colours). Icons in
  `themi_home/web/static/icons/`: `icon.svg` (the chameleon's parts in fixed colours) and the
  PNGs drawn from it with ImageMagick (the command is in the SVG). One 192 and one 512, both
  "any maskable": the art sits inside the maskable safe zone.
- Both `/session` templates link the manifest, the apple-touch-icon and the web-app metas.
  The iOS status bar stays "default" (the body double page has no top safe-area padding).
- The button is in the cook header beside A- A+, and is set again after each redraw. It is
  hidden when an installed app already runs `display-mode: fullscreen`. It calls
  `requestFullscreen({navigationUI: "hide"})` on the page, or the webkit form on an iPad.
  The wake lock is taken again on `fullscreenchange`.
- Signed out in a plain browser (no `tgWebAppData`), `/session` hides "Opening your
  session…" and says how to sign in: /site in Telegram, or a link to `/signed-out` (Google).
  Signing in lands on `/`, so they come back to `/session` themselves.
- Setup for the tablet: sign in in its browser, open `/session`, then "Add to Home Screen"
  (Android Chrome: "Install app"). On an iPad, the home-screen app keeps its own cookies, so
  it needs a sign-in inside it, and a link opened in Safari doesn't reach it. Whether Google's
  sign-in finishes inside an iPad home-screen app is untested; until then, use the [Full
  screen] button in Safari on an iPad. A kitchen device sign-in is the plan's open question,
  not planned yet.

### CK12 · Cooking companion: the tablet layout
Status: [x] 2026-11-09
Depends on: CK11
Read first: the plan's Features "The tablet layout (CK12)", "Amounts" (ticks) and "Phrasing
and energy" (the timer bar exception); Michael's reference design of 2026-11-09 (a dark
two-column cook screen: step strip on top, the step card on the left, "On the stove" and
"Ingredients for this step" cards on the right, a footer with the wake-lock note, Voice
control and Need help?). Decisions with Michael on 2026-11-09: step titles come from a
model call; ingredient ticks show on the screen only; the timer bar stays.
- Step titles: `themi_home.cooking_titles.StepTitles`, one structured call per recipe on
  the recipes route (`themi.ai.router`, the recipe in an `as_data` block), cached in a new
  `cooking_titles` table (recipe_id, hash, data, created_at; the hash is `cooking_links`'
  digest) in the cooking track's own migration. Each title is 1 to 3 words, at most 24
  characters; one that's longer, missing, or a failed call falls back to the step's first
  words (`fallback_title`). Ensured in `Cooking.prepare` in any phase, so the titles are
  ready by the steps. No model: fallbacks only.
- `Cooking.state` gains `strip_steps` (one per recipe step: number, title, done, current)
  in the cook phase, and the step gains `title`, `headline` (its first sentence) and `rest`.
  The timers gain `minutes` (their whole length) for "of 8:00" and the bar. Amounts gain
  `added` and `total` for "2 of 5 added".
- Ticks on the screen only: a `use` tap saves the session (`Cooking.save`) without
  redrawing the chat card.
- Layout from 700 px wide in landscape: the step strip across the top (tap to `goto`),
  the step card on the left (pill, timer chips, headline, body, tip from the look-ahead
  strip, [Back], "Next: <title>", the main move), and on the right "On the stove" (timers
  side by side, the bar emptying as it counts, +1 +5 Cancel, [+ Add]) and "Ingredients for
  this step" (checkboxes, amounts on the right). A footer: "Screen stays awake while you
  cook" once the wake lock took, [Voice control] (CK8's button), [Need help?] (Ask Themi).
  Phones and portrait keep the stacked layout with the same parts.
- Look: a warm dark palette as the default dark theme, with a serif display face (a
  vendored woff2, served from the site, no font CDN) for the recipe name and headline.
  Light and kitchen themes keep the layout. 64 px taps, 28 px headline at least.
- No framework or build step: `cook.js` keeps drawing the regions from the server, and
  also moves the timer bars each second.
Tests: unit tests for titles (cached, too long falls back, failed call falls back, the
recipe in a data block, a changed recipe asks again), the strip in the state, a `use` tap
not editing the chat card (fake outbox), headline and rest split; browser tests at 1180,
1024, 768 and 390 px (no sideways scroll, the strip on one row, the cards side by side
in landscape and stacked in portrait), a strip tap jumping to that step, a timer bar
shrinking. Existing layout tests keep passing.

Notes (2026-11-09):
- Deviation (plan updated): the titles come with the prep call (`PREP_SCHEMA` gained
  `titles`, `PREP_SYSTEM` asks for them with `cooking_titles.TITLES_RULE`), so a recipe costs
  no extra call; whatever it gives is checked and stored in `cooking_titles` (migration
  `cooking_schema/0002_titles.sql`), a missing or bad title as the step's first words. A
  recipe whose prep was cached before CK12 gets one titles-only call from
  `Cooking.prepare` (cook phase); a failed one stores first words, so it never asks again.
  A prep call that failed stores nothing and shows first words.
- Deviation (plan updated): the side-by-side layout starts at 700 px in landscape, as CK7's
  did, not 900, so a small landscape tablet keeps it. On a tablet in landscape the step card
  sizes to its words and is sticky, so Back and Next stay on the screen while the side
  cards scroll.
- State: `strip_steps`, `next_title`, `meta` ("for 4 · 6 steps · Dinner"), `section`,
  `step_total`; the step's `headline` (first sentence, at most 90 characters) and `rest`;
  each timer's `seconds` and `of`; amounts' `added`, `total`, and each line's `name` and
  `amount` (`name_and_amount`, which keeps "1 Tbsp + 1 tsp" together).
- A `use` tap now saves the session without redrawing the chat card (the card never
  showed those ticks, so this only drops a silent edit).
- Look: `cook.css` gained warm light and dark palettes (`auto` follows the device with
  them), `--step` colours for the current step, cards, and DM Serif Display (OFL, vendored
  at `themi_home/web/static/fonts/` with its licence) for the recipe name and headline. The
  kitchen theme keeps its high contrast.
- Layout parts: the scale switcher is now a small menu in the header ("As written ⌄");
  a timer's Cancel shows as ✕ (its label says "Cancel <timer>"); the look-ahead is a tip
  in the step card (`cook/_tip.html`); Peek is "Next: <title> ›", tapped open for the
  text; [Need help?] opens Ask Themi; the footer's "Screen stays awake" shows only while
  the wake lock holds. Phones and portrait show the strip as numbers with this step's title.
- `cook.js` sets the timer bars' widths each second (the CSP allows no inline styles),
  ticks an ingredient before the server answers, and keeps the current step in view when
  the strip scrolls. No framework, no build step.
- Tests: `tests/unit/test_cook_tablet.py`, `tests/integration/test_cook_tablet_browser.py`,
  and 1180 x 820 added to the layout test. Changed: `test_the_state_in_every_phase`'s exact
  step dict gained the three new keys (`headline`, `rest`, `title`).
- Checked by eye in headless Chrome at 1180, 1024, 768 and 390 px, light and dark. Worth a
  look on the real tablet.
- Setup: none beyond a restart (the migration runs at start).

### CK13 · Cooking companion: quiet chat while a screen is open
Status: [x] 2026-11-10
Depends on: CK12, BD3a
Read first: the plan's "How it fits the codebase" ("Quiet chat while a screen is open")
and Company; `Cooking.say`, `Cooking.seen`, `BodyDouble._ask`. Decision with Michael on
2026-11-09: chat stays quiet while a mini app is open, but a timer's urgent "Time's up"
still goes to Telegram. Michael's bug #192 (2026-11-09, 9:47 pm, "I was using kitchen view
from the site and the messages were still coming through on telegram") is this prompt:
sessions 11 and 12 sent "Gathering first", "Prep next" and "On to the steps" to chat while
the screen was open. Mark #192 reviewed once CK13 is live.
- While the cook screen is open (`screen_open`), Themi's lines go to the screen only: the
  boundary lines, the stuck line, "what's after this?" when asked from the page, and the
  wrap-up offers (today `Cooking.say` sends to chat only when the screen is open: turn
  that round). The chat card is still edited in place.
- The body double page records when it last asked for its state, as the cook screen does.
  While it's open, the block-end check-in is shown on the page and not sent. If the page
  goes quiet with the question unanswered, it's sent to chat then (a job, on the clock).
- A timer's "Time's up" Telegram line is unchanged.
Tests: unit tests for each line with the screen open and closed; a scenario: a body
double sprint with the page open ends its block, nothing reaches chat, the page closes,
and the check-in arrives; a cooking timer firing with the screen open still sends.

Notes:
- `Cooking.say` now only sets the screen's line; it never sends (the `cooking_company`
  kind is gone). Read with the plan ("Themi's lines go to the screen only" while open), the
  prompt's "turn that round" was taken as: open, screen only; closed, the chat card says
  enough, as CK5 had it. So nothing new reaches a chat-only cook. With the screen open, the
  "There's a timer still running" question isn't sent either (the screen asks it,
  `ask_timers`).
- `InboundEvent.from_page`: set by `Cooking.page_chat_event` (Ask Themi) and the mic
  (`cooking_voice.say`). From the page, "what's after this?" is the screen's line, a typed
  or said move edits the chat card in place rather than sending it again, and a timer
  phrase ("cancel the timer") is answered on the screen. Typed in Telegram, all of these
  are answered in Telegram as before. Other Ask Themi questions still answer in both places
  (the model's reply goes through the outbox).
- Body double: migration 0160 adds `page_at` and `ask_held`. `/session/state` records the
  page as seen (`BodyDouble.seen`). A block-end question asked while the page is open is
  held (`ask_held`) and re-checked by a job just after the page could have gone quiet (2
  minutes, `PAGE_OPEN`). If unanswered by then, it goes to chat. Guided mode's stuck nudge
  is unchanged.
- Changed tests: two CK5 asserts in `test_cook_company.py` (lines to chat while open, the
  behaviour this prompt reverses) and CK8's voice "Repeat" in `test_cook_voice.py` (it sent
  a fresh step card; from the screen it's now an edit). New: `test_quiet_page.py`.
- Mark #192 reviewed once live.

### CK14 · Cooking companion: set the mood

Status: [x] 2026-11-18

Asked for directly (Michael, 2026-11-18, with a mock-up): the cook screen's bottom bar as a
"Set the mood" card, more built-in music so it isn't always the same lofi or piano, a way
to play another track of the same kind, and a link that opens Spotify itself.

Depends on: CK5, CK12, BD5a, F34i.

Build:
- Each built-in sound becomes a kind with a few tracks (`body_double_music.Track`,
  `Loop.tracks`; `Loop.file` stays the first, so the session page and saved choices are
  unchanged). New original tracks from `tools/make_loops.py` (CC0, LICENCES.md): lofi 5,
  soft piano 4, rain 3, brown noise 2.
- The card: Themi's chameleon and line stay to its left. A heading with BD5c's offer, tabs
  for "Cooking mixes" and "Spotify playlists" (the second only with their playlists), the
  kind and track now chosen with Ready to play / Playing / Paused, the kind, Play, Next
  (another track of this kind at random, never the one just playing), and the volume.
- A random track of the chosen kind to start. Nothing plays until a tap.
- Spotify: their playlists with Play, Pause and Next as before, plus "Open in Spotify" at the
  chosen playlist (`open.spotify.com`; in the Mini App through `web_app_open_link`).

Tests: every track exists, is small and CC0; each kind has more than one track; the page
lists each kind's tracks, with tabs and the link only with Spotify; in Chrome, Next changes
the track within the kind and starts it.

Notes:
- Only the cook screen gets Next and the tabs. The body double page keeps its single picker
  and still plays the first track of each kind; it could share this card later.
- The chosen tab is kept on the device (localStorage), not as a preference.
- `make_loops.py` takes track names now (`make_loops.py lofi-simmer`), so adding a track
  doesn't remake the others (their noise is random each run).
- The cooking companion plan doc doesn't describe this card yet.

### CK15a · Cooking companion: a mix played from its recipe

Status: [x] 2026-11-18

Asked for directly (Michael, 2026-11-18): music made on the fly from the recipe's title,
starting with Themi's own synth rather than a hosted music model (that's a later option,
and none has a usable free tier). This half moves the synth into the page; CK15b has the
model choose what it plays.

Depends on: CK14.

Build:
- A mix as data: a recipe of settings, not a file. `themi_home/music_mix.py`: a `Mix`
  dataclass (name, kind, bpm, beats per bar, key, a progression of chords by name, strikes
  per bar, decay, echo, beat on or off, crackle, noise colour and level), with `check()`
  that keeps every value in a safe range (60-90 BPM, chords only from `CHORDS`, a list of
  named chords in the module; levels capped so nothing is loud or harsh) and raises on
  anything else.
- The page's player: `static/home/mix.js`, Web Audio only (no library, the CSP stays
  'self'). It plays a `Mix` as `make_loops.py` renders one: chords as a sine with a
  quieter octave and a soft attack, the kick and hat, noise through filters, an echo, all
  looped by whole bars. Starts only on a tap (browsers block anything else). Volume and
  pause as the audio element had them.
- The built-in tracks as mixes too: each `Track` gets its `Mix` (the settings
  `make_loops.py` already uses, moved into `music_mix.py` and read by the script), so
  the page can play either. The `.m4a` files stay as the fallback where Web Audio is
  missing, and for the body double page.
- The card shows a generated mix like any track ("Lofi · Mushroom Simmer · Playing").
- Changed while building: the built-in tracks keep playing their recorded files, on every
  page; only a mix without a file (CK15b's) plays through `mix.js`. The recordings are known
  to play on the kitchen iPad, so nothing anyone hears today depends on the new player.

Tests: `check()` refuses an out-of-range or unknown value; every built-in track's `Mix`
passes `check()` and matches what `make_loops.py` renders (the same settings object); in
Chrome, with the audio context's output faked, a mix starts on Play, its tempo and chords
are the mix's, and Pause stops it; the layout tests still fit.

Notes:
- `themi_home/music_mix.py`: `Mix`, `Noise`, `CHORDS` (31 named voicings; some chords come
  twice, as the built-in tracks voice them, e.g. "Cmaj7 low"), `check()`, `from_data()`,
  `for_page()` (chords as notes) and `to_data()` (chords by name, for keeping), and
  `BUILT_IN`. Standard library only, so `make_loops.py` imports it without the venv.
- `make_loops.py` renders from `BUILT_IN`: its ffmpeg arguments were compared with the old
  hard-coded ones for all 14 tracks and are identical, so the files weren't remade.
- `body_double_music.Track` has its `mix`; `LOOPS` is built from `BUILT_IN`.
- `static/mix.js` (`window.themiMix`): `events(mix, from, to)` is the pure timing (strikes,
  kick, hat) the scheduler and the test read; `play(mix, {volume})` returns a player with
  `stop`, `setVolume`, `playing`, `scheduled`. It looks 0.3 s ahead every 60 ms. Noise is
  an 8 s looped buffer (white, pink by Paul Kellet's filter, brown).
- `cook.js`: a track `<li>` with `data-mix` (JSON from `for_page()`) and no `data-src` plays
  through it; `window.themiCook.music` exposes `load`, `tracks`, `playing`, `player`.
- Not heard yet: the live player's loudness and tone against the recordings need a listen
  on the iPad once CK15b makes a mix. The test checks timing and chords, not sound.

### CK15b · Cooking companion: Themi picks the mix from the title

Status: [x] 2026-11-18

Depends on: CK15a.

Build:
- A new `AITask.MUSIC_MIX` and one structured call through `themi.ai.router`, cheap and
  in the background: given the recipe's title (or a body double task's title, later), the
  kind they chose (lofi, soft piano...), and the list of allowed chords, return a `Mix`
  and a short name for it. The title is data inside a delimited block, never
  instructions. The answer goes through `Mix.check()`; a refusal or a bad answer falls
  back to a built-in track, silently.
- Asked when the cook screen first plays a kind with chords (Play), not when the session
  starts: the built-in track plays at once and the mix takes over when it comes (a second
  or two). Changed while building: asking at the start spent a call for cooks who only use
  chat, and an extra model call in the start or draw path takes answers queued for other
  calls in many existing tests. From the second time on the recipe's kept mix plays at once.
- Kept: a table `music_mixes` (migration in `cooking_schema`) by recipe and kind, so the
  same recipe gets the same mix next time. Next on the card: another built-in track or a
  fresh mix for this recipe (one new call, at most a few a session).
- No energy scores or anything about the person go to the model: the title and the kind
  only.

Tests: with the fake model, starting Creamy mushroom pasta asks once and the state carries
the mix; a second start of the same recipe doesn't ask; a bad answer (a chord not in the
list, 140 BPM) falls back to the built-in track; Next asks for a fresh one and keeps it;
a scenario: the card says the mix's name after the session starts.

Notes:
- `themi_home/cooking_mixes.py`: `CookingMixes` (on `Cooking.mixes`) with `kept(recipe_id)`
  and `make(...)`; `Cooking.mix(member, kind, fresh=)` for the page. The model chooses only
  name, bpm, beats, chords (an enum of `CHORDS`), strikes and decay; `mix_from_answer` puts
  them on the kind's fixed sound (lofi: beat, crackle, tone 2600; soft piano: one echo) and
  `check()` refuses anything off. `ASKS = 4` calls a session. Only lofi and soft piano get
  mixes; rain and brown noise have no chords to choose.
- `AITask.MUSIC_MIX`, labelled on the AI page; core migration `0170_music_mix_ai.sql` gives
  everyone a route copied from their quick-jobs chain (as EX1b's 0164 did). Home migration
  `cooking_schema/0003_mixes.sql`: `music_mixes` (recipe, kind, the mix as data).
- `POST /session/cook/mix` (`kind`, `fresh`) answers `{"mix": {id, name, page} | null}`.
  `tests/golden/routes.json` gains that route, and nothing else changes.
- The page: a recipe's mixes come first in their kind's list (`data-made`) and the first
  one is chosen to start. Next asks for a fresh one ("Making another") until the server
  says no more, then picks at random as CK14 did.
- Changed tests: CK14's Chrome test of Next now uses rain, since Next on lofi asks for a
  made mix now; CK14's markup check names the new `data-musical` attribute.
- To check by ear on the iPad: the live player's loudness against the recordings, and
  whether the made mixes sound good. Mixes can be tuned in `mix_from_answer` (the kinds'
  fixed sound) and `MIX_SYSTEM`.

Notes for later (option 2, not planned): a hosted music model behind the router (an
`audio()` call with a daily cap, as `image()` has `image_cap`), its mix's settings as the
text prompt, the file kept under `data/`. As of 2026-11-18 none had a free tier usable
for this: ElevenLabs' free plan has no music downloads or API, Google's Lyria needs a
paid key, Stability gives 25 credits (about one clip). A free route is a model run at
home on a computer with a GPU (MusicGen, Stable Audio Open), reached over the network as
Ollama is; check their licences for the family's use first.

### CK16 · Cooking companion: the shell (header, menu, dock, sheets)
Status: [x] 2026-12-16
Depends on: CK12, CK15b
Read first: the plan's "The quieter screen" (Shell, What this replaces), "Company" and
"Hands-free and kitchen-proof"; the mock's `Main.dc.html`; the rules above.
- `cook.html` and `cook/_main.html` become header, rail (today's step strip, until CK17), main
  and dock, filling the window (`100dvh`, with CK10's safe areas). Only the main area scrolls.
- Header: the recipe's name in the display face on one line, its scale in quiet words on a
  tablet, and a ••• button. "With her" nights keep their line. The old row of tools
  goes; the scale switcher moves to Gather and the All ingredients drawer (CK19 redraws it).
  [All steps] comes with CK17.
- The ••• menu: text size A− and A+, the look (as the device, dark, light, kitchen:
  `/session/cook/prefs` already takes `theme`), the timer chime's volume, [Full screen] where the
  browser allows it, [Open in browser] in Telegram, and [Stop cooking]. The wake-lock note is a
  quiet line at its foot.
- Dock: Themi's face (the chameleon drawn small, keeping its states), Themi's line, [Note],
  [Music], [Ask], [Back] (an icon, named "Back" for a screen reader) and the main move. The
  main move says where it goes: "Next: <title>", "All done" on the last step. Push-to-talk, when
  turned on, is a button in the dock. On a phone the dock is the face, [Back] and the main move,
  whose words may take two lines; the face opens a sheet with the line, Music, Ask, Note and
  Hold to talk.
- The other phases' own choices stay in the dock until CK17: [Done], [Skip], [All here],
  [Skip the checklist], [Prep done], [Skip prep], [Cook anyway], [Remind me tomorrow].
- One sheet component for every later prompt and for BD6a: its script and the shell's styles go
  in files both pages load (`sheets.js` and a stylesheet of its own), not in `cook.js` and
  `cook.css`. One open at a time; a panel by its corner on a tablet, from the bottom on a phone.
- Into sheets: Set the mood (mixes, the recipe's own mixes, Spotify with Shuffle and [Open in
  Spotify]), Ask Themi, and Note with its chips and words. The Music button says what's playing
  ("Lofi on"). The audio element stays outside the sheet, so closing it doesn't stop the music.
  The soonest timer still shows in the header on a phone while a sheet covers the timers.
- Layout: the tablet's two columns in landscape from 760 px wide; a tablet held upright stacks
  like the phone at the tablet's sizes; below 760 px, the phone.
Energy: none. The low day's lighter screen (CK7) works as before, and nothing says why.
Tests: the state carries what the menu shows; browser tests at the five sizes (the rules
above), each sheet opens and closes three ways, gives the focus back, and survives a redraw
with typed words; music goes on with its sheet closed and through a redraw; the looks and text
size from the menu are kept; the biggest text on a phone; Telegram's bridge and safe areas;
push-to-talk from the dock and from the phone's sheet.

Notes:
- The shared files are `shell.js` (`window.themiShell`: `open`, `close`, `current`, `redraw`),
  `shell.css` and `templates/shell/_parts.html` (`icon`, `sheet`, `face`), not `sheets.js`: the
  redraw is in there too. A sheet opens from `data-sheet-open="name"` and is `#sheet-name`.
- `/session/cook/view` now returns `cook/_view.html`: `#cook` and `#cook-sheets`. The page is
  brought up to date in place, so an open sheet, the scroll, the focus, typed words and the
  music stay. `data-key` names a child of a list that changes, `data-live` is never redrawn,
  `data-hold` is kept while its sheet is open, `data-keep-hidden` leaves `hidden` to the page.
- The narrow layout goes by the page's width in rem (47.5), so the biggest text on a tablet
  gets the phone's dock. Two columns need that width and landscape.
- State: `batch` ("For 4") for the header, `words` on a button ("Next: Simmer the sauce").
  `HEADLINE_MAX` is 140: a longer first sentence is set smaller before it's all body text.
- Left for later prompts: the timers' look (CK18), the amounts card and its drawer (CK19).
  `cook.css` says "until CK18" and "until CK19" there.
- Themi's scene, the line and the phone's Music, Ask, Note and Hold to talk are in one sheet,
  opened by the face.

### CK17 · Cooking companion: the step rail with its stages, and one Next
Status: [x] 2026-12-16
Depends on: CK16
Read first: the plan's "The quieter screen" (Step rail, Before anything else) and "Look-ahead";
`Cooking.advance`, `after_prep` and `advance_more`; the rules above.
- `Cooking.state` gains `rail`, in every phase until the end: Preheat, Gather, Prep, then one per
  recipe step, each with its title, done, current and the move that goes there. It replaces
  `strip_steps`. Preheat is left out when the recipe needs nothing ahead of time, Prep once
  it's known to be empty. Titles are ensured before the steps too (today `prepare` returns
  early unless the phase is `cook`), and the fallback titles show until they're there.
- Moves: `goto:N` works from any phase, and a new move goes to a stage. Both go through
  `Cooking.advance`, so the chat card follows. Going back keeps the ticks, the prep jobs already
  worked out (no second model call), the used amounts and the timers. Jumping past Prep doesn't
  make its jobs until someone opens it. Themi's phase lines are said the first time a stage is
  reached going forward, never again on a jump back.
- [Back] goes one pill to the left from anywhere (from step 1 to Prep, or Gather when there's no
  Prep); there's none on the first pill. A step split in two (3a, 3b) still moves by halves.
- The rail: pills as wide as their titles, never cut off, scrolling sideways on their own with
  the current one brought to the middle. A person's own scroll is left alone until the step
  changes.
- [All steps] in the header: every step's whole words, the current one marked, its halves
  together. Reading moves nothing; a tap goes there. It replaces the "Next:" peek under the
  step. The "All steps" view setting keeps its list in the step card. A low day's "(Optional)
  1 more" folds stay.
- "Before anything else": each line with its tick, [Upper oven] and [Lower oven] where the oven
  is linked, and one [Next: Gather]. `next` there marks nothing done: only a tick or a started
  oven does, so CK4's look-ahead can offer the rest at its step. The chat card keeps [Done] and
  [Skip]: [Done] gets its own action, and the typed or spoken "done" means it too, while "next"
  and "skip" leave the lines as they are. An overnight need keeps [Cook anyway] and [Remind me
  tomorrow].
- Gather: two columns by group on a tablet, the tools line, the scale, [Next: Prep] (and [Skip
  the checklist] first on a low day). Prep: the list, and one [Next: <step 1>]; [Skip prep]
  goes, since both did the same.
Energy: none. The level at the start still only folds and shortens, and is never in the state.
Tests: unit: the rail in every phase, with nothing to preheat, no prep, and split steps; each
jump forward and back keeps ticks, jobs and timers and calls the model once; `next` leaves
lines to be offered later, a tick or a started oven doesn't, the chat card's [Done] marks them
all; [Back] from every pill; a stale `seq` moves nothing. Browser: a 12-step recipe's rail
scrolls, the current pill is in view, no title is cut. Scenarios: Biryani from the Preheat pill
to a step and back on the page, the chat card following; "go to step 4" typed while gathering.

Notes:
- State: `rail` (`n` 0 for a stage, `title`, `done`, `current`, `move`, `to`), `every_step` for
  the All steps sheet, `next_title` in every phase. `strip_steps` and `peek` are gone.
- `Cooking.advance` takes `goto:N`, `stage:ready|gather|prep` and `back` from any phase, and
  `done`. The page's acts are `goto` and `stage`, with `to`. The chat card's [Done], and "done"
  or "all done" typed or said, are the action `done`; "next", "ready" and "skip" tick nothing.
- A new column, `cooking_sessions.reached` (`cooking_schema/0009_reached.sql`): the stages been
  to, for Themi's lines said once and for a prep that came out empty. `Cooking.no_prep` also
  looks at the kept prep, so a recipe known to have none has no Prep pill from the start.
- The first pill is "First" when what comes first isn't an oven (a soak, say).
- Opening Prep when it turns out empty says "Nothing to prep for this one." and the pill goes.
- [Skip the checklist] is above the list on a phone: its dock has no room for three moves.
- What comes first, Gather and Prep have a box to tick, like the ingredients card.
- The scenario uses Pancakes: the fixture's Biryani has nothing to preheat.

### CK18 · Cooking companion: one-line timers and the oven line
Status: [x] 2026-12-16
Depends on: CK16
Read first: the plan's "The quieter screen" (Timers), "Timers: always visible"; the Oven Module
Plan's parts on the cook screen; the rules above.
- `cook/_rail.html` becomes a stack of lines: the label, the countdown, a thin bar emptying
  under it. Soonest first; one that ended comes before them. Three lines at most, then "2 more"
  opens the rest; ended ones always show. No timers, no card and no space.
- A tap on a line opens [+1 min], [+5 min], [Cancel] and, where the oven can, [Oven timer].
  One line open at a time, kept open through a redraw. An ended line says "Time's up" in the
  accent colour and one tap clears it. The chime, the slow pulse and their 30 s repeat stay.
- [+ Timer] sits with the step's own offers ("Timer 10 min") on the step card, and opens a sheet:
  a label, 1, 3, 5, 10, 15, 30, any number of minutes, and "Oven timer too" (F59h). The step's
  offers past three stay behind "More timers".
- The oven as one line ("Upper oven · Set to 350°F"), its words from `cooking_oven.oven_line`,
  with [Turn off] behind a tap. A step's [Preheat] and [Proof] buttons stay on the step.
- On a phone the lines stick to the top of the main area. With a sheet open, the soonest shows
  in the header.
Energy: none.
Tests: unit: the order, the "more" count, a timer ended among four. Browser: three timers are
three lines and less than a third of the main area on the iPad and on a phone; open, +1, +5,
cancel and clear; the bar's width follows the clock with no inline style in the page; the open
line survives a redraw; the oven line's [Turn off]. `test_cook_timer_rail.py`'s behaviour
holds.

Notes:
- `cook/_rail.html` is a line each: a `<details name="cook-line">`, so one opens at a time and
  stays open through a redraw; one that ended is the same line as a button. State:
  `timers_shown` (three, or every one that ended) splits off "2 more".
- `oven_line` is now `cooking_oven.oven_lines` and the state's `ovens`: one for each oven the
  session started, with a new act, `oven_stop`, for [Turn off]. It isn't the ending's question,
  which still asks when an oven is on at the end.
- [+ Timer] is beside the titles of what comes first, Gather and Prep as well as on a step: the
  old card had it everywhere. Return in the sheet's label doesn't start the first preset.
- With nothing counting and no step, the main area is one column (`solo`).

### CK19 · Cooking companion: ingredients, and the pencil for a note
Status: [x] 2026-12-16
Depends on: CK16
Read first: the plan's "The quieter screen" (Ingredients) and "Amounts"; the Cooking Feedback
Plan's part on the note on a line; the rules above.
- For this step: a card on the tablet with "For this step · 2 of 8 added" as its head, 44 px
  rows, the amount and the name on one line where they fit. A ticked row is dimmed and struck
  where it stands. [Hide] folds the ticked ones into "2 added · Show"; they fold by themselves
  only when the step changes. The head closes the card.
- On a phone: a bar above the dock ("Ingredients · 2 of 8 added") opening the same list as a
  sheet. No bar for a step that uses nothing.
- All ingredients: a sheet with ½, as written, double and "for N" at the top, the groups in two
  columns on a tablet, one row a line. At the end of each row a small pencil (its tap at least
  44 px, named "Note on 2 cups flour") in place of the [Note] link under it. A tap opens
  `LINE_CHIPS` ("Not used here", "Wrong amount") and a field for that line only; saving says so
  there, and the sheet stays open.
- `notes_state` gains which lines have a note, so their pencil is lit. A line's note can't be
  seen by anyone who couldn't see it before.
- The scale still says "Now for 6." once, and works from Gather too.
Energy: none.
Tests: unit: the lines with notes in the state. Browser: All ingredients for a 20-line recipe
shows one row a line with no words under it, at both sizes; a note on one line lights only its
pencil and leaves the sheet and its scroll alone; ticking moves no row; Hide, Show and the fold
on a new step; the phone's bar; the scale from the sheet.

Notes:
- `cook/_amount.html` has the row and this step's list, used by the tablet's card
  (`_amounts.html`), the phone's `uses` sheet and the `all` sheet (both in `_sheets.html`).
- A folded row is the page's own (`data-folded`, kept through a redraw by `shell.js`), so a
  second screen on the same session folds for itself. [Hide 2 added] and [2 added · Show] share
  the line with [All ingredients], so the first tick doesn't change a phone's sheet's height.
- The pencil opens under its own line, one at a time; a note is `line_note` with a chip or
  words (`said`), and the state's `notes.lines` are the lines that have one this session.
- A step that uses nothing has [All ingredients] on the step instead of a card or a bar.
- The scale's choices are in `_scales.html`: Gather opens them from its title's button.

### CK20 · Cooking companion: what the mock didn't draw
Status: [x] 2026-12-16
Depends on: CK17, CK18, CK19
Read first: the plan's "The quieter screen"; the Notes of CK16 to CK19; the rules above.
- Give these the new look, one sheet or one line each, and check each still works:
  - two recipes at once (F64e, F64f): one slim row under the header, the one in front marked, the
    other with where it is and its soonest timer; a tap brings it to the front;
  - "Might be out" in Gather: quiet words at the end of the row, [Add to groceries] and [Ask for
    a swap] behind a tap;
  - the end: the oven and timer questions, then the wrap-up's offers one at a time (save, keep,
    "Anything used up?", leftovers, cleanup, the note to the cookbook), their buttons in the main
    area and nothing to move to in the dock;
  - her recipe night and a step tagged as hers (KS8, KL7, KT7), "From last time", a step's note,
    the look-ahead tip with its oven buttons and [Later].
- Then go through the old templates' history for anything that was lost, and remove styles,
  template parts and state that nothing uses any more.
- In the Notes: a short list for Michael to look at on the real iPad (Safari and the home screen
  app, both ways up) and a phone in Telegram, since the tests only run Chrome.
Energy: none.
Tests: browser tests for each part above at the iPad's and a phone's size; the scenarios for two
recipes, a swap and the wrap-up pass on the new screen; `test_session_page_assets.py` finds no
unused rule it checks for.

Notes:
- "Might be out" is words at the end of its line and opens as the pencil does (`cook-under`).
- Back from the old screen: how much it makes can be changed during Prep too.
- Her recipe night is under the recipe's name on a phone, so neither is cut off; a step of hers
  is at the biggest size however long it is, with a bar beside it. The oven's buttons in a tip
  are plain: the only filled button is the main move, or the answer to a question.
- [+ Timer], and [All ingredients] when a step uses nothing, are on the line with the step's
  number; the step's own offers have the line under it.
- Gone: `soonest` from the state, `data-keep-open`, and the old styles for all of it.
- For Michael, on the real iPad (Safari, and from the home screen; both ways up) and on a phone
  in Telegram, since the tests run only Chrome:
  1. the header and the dock clear the clock, the home bar and Telegram's own buttons;
  2. the page doesn't scroll or bounce, only the step and the lists do;
  3. opening a timer's line closes the one that was open (an iPad before iPadOS 17.2 leaves
     both open, which is harmless);
  4. typing a note, a timer's label or a question: the keyboard doesn't cover the field;
  5. the rail scrolls under a finger and a swipe on the step still moves one step;
  6. music goes on with its sheet closed, with the screen locked, and through Next;
  7. Hold to talk, from the dock and from Themi's sheet on the phone;
  8. the text at 140% and 200%, and the kitchen look from across the room.
