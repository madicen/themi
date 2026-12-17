# Body double mode: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| BD1a | Body double: sessions in chat (Silent Anchor and Sprint Partner) | Body double | [x] 2026-11-06 |
| BD1b | Body double: Guided Step-Through in chat | Body double | [x] 2026-11-06 |
| BD2 | Body double: choosing the mode, and learning from sessions | Body double | [x] 2026-11-06 |
| BD3a | Body double: the session page and the Telegram Mini App | Body double | [x] 2026-11-06 |
| BD3b | Body double: Themi the chameleon | Body double | [x] 2026-11-15 |
| BD4a | AI layer: image generation | Body double | [x] 2026-11-06 |
| BD4b | Body double: a picture for each step | Body double | [x] 2026-11-06 |
| BD4c | Body double: better step pictures, the same Themi in each | Body double | [x] 2026-11-17 |
| BD4d | Body double: a Themi character sheet for the step pictures | Body double | [x] 2026-11-17 |
| BD3c | Body double: the session page's chameleon redrawn as the chosen Themi | Body double | [x] 2026-11-17 |
| BD5a | Body double: built-in music | Body double | [x] 2026-11-06 |
| BD5b | Spotify: playing their own music | Body double | [x] 2026-11-06 |
| BD5c | Body double: music that suits the task | Body double | [x] 2026-11-06 |
| BD6a | Body double: the page on the cook screen's shell | Body double | [x] |
| BD6b | Body double: the guided mode's rail, step and picture | Body double | [x] |

### BD1a · Body double: sessions in chat (Silent Anchor and Sprint Partner)
Status: [x] 2026-11-06
Depends on: B1, 20, F6a, 11
Read first: the plan's Module behaviour A (Communication: PDA shielding, plain phrasing) and
B (Energy: inputs, matching); this section's intro; B1's notes (the "break" pause topic).
Start by adding a short "Body double" part to the plan's Module behaviour, from this
section's intro (Michael checks the wording before it's written to the doc).
- `themi.core.body_double`: `BodyDouble` (installed like `Breaks`) with `start`, `switch`,
  `end` and `current`. One session at a time per person; a new one ends the old.
- Migration: `body_double_sessions` (member, task id or NULL, category (BD2 fills it; NULL
  until then), mode, started_at, planned_minutes or NULL, work_minutes, break_minutes,
  blocks_done, hour_of_week, energy_level at the start, ended_at, outcome: `finished`,
  `stopped`, `left` (no answer at the end), `switched`) and `members.sprint_work_minutes`
  (5-90, default 25), `members.sprint_break_minutes` (1-30, default 5), on My settings.
- Starting: "sit with me while I do X", "body double the taxes", "pomodoro the laundry",
  `/bodydouble` (with an optional mode and minutes), or a [Body double] button on a task's
  nudge. A session can have a task or just their words ("my writing"). With no mode said,
  Silent Anchor until BD2.
- Silent Anchor: a pause on a new "body_double" topic (B1's topics), one line to start
  ("I'm here. Going quiet until 3:40." or "...going quiet until you say you're done."), at
  the planned end: "That's the hour. How did it go?" [Done] [Not finished] [A bit longer].
  Open-ended sessions end after four hours with the same question.
- Sprint Partner: the same pause, with scheduler jobs at each block's end (time from
  `themi.clock` only). End of a work block: "That's 25 minutes. Break for 5?" [Break]
  [Keep going] [Stop here]. End of a break: "Break's done whenever you are." [Carry on]
  [A bit longer] [Stop here]. No answer within ten minutes: the session waits, still
  paused, for up to an hour, then ends as `left`, quietly.
- [Done] on a session with a task marks the task done, as `mark_done` would (its praise
  line too, F19b). The task's own nudges are held during the session.
- Tools: `start_body_double`, `switch_body_double_mode`, `end_body_double`. "I'm done",
  "stop", "I'm back" end it, as for breaks.
- Burnout mode (F22d) or a break wins: starting either ends the session as `stopped`.
Tests: unit tests for the timers with a frozen clock, the topic holding nudges, outcomes;
scenarios: a Silent Anchor hour ending with Done (task closed), a sprint of two blocks
with a break, a sprint left unanswered, a nudge held then delivered after. Evals: starting
phrases, "stop" mid-sprint, "pomodoro" not mistaken for a task title.

Notes (2026-11-06):
- The plan's "Body double" part is in the doc as Module behaviour "F. Body double"
  (Michael signed off the wording, 2026-11-06).
- `themi.core.body_double`: `BodyDouble` (installed after the scheduler, like
  `CookingTimers`) with `start`, `switch`, `end`, `current`, and `act` for a tap (BD3a's page
  uses it too). Migration 0126: `body_double_sessions` (as asked, plus `label`, `phase`,
  `asking`, `phase_ends_at`, `seq`, `pause_id`, `ask_outbox_id`, `switched_from`) and
  `members.sprint_work_minutes` (5-90, 25) and `sprint_break_minutes` (1-30, 5), on My
  settings ("Body double").
- Every block's end is a `body_double.tick` scheduler job carrying the row's `seq`; any
  change bumps `seq`, so an old job or button does nothing.
- A "body_double" pause topic holds what a break holds; it runs to the block's end plus
  the hour a question may wait, and is lifted (with `release_held`) when the session ends.
  A session's questions are their own outbox kind, `body_double`, an answer kind (no daily
  limit or quiet hours, not counted), as they set the times.
- Deviation, the unanswered question: the prompt's "no answer within ten minutes: waits up
  to an hour" is read as one hour from the question. It never moves on by itself; at the
  hour it ends as `left` with nothing said, and the question loses its buttons.
- Silent Anchor's [A bit longer] is 15 minutes. "That's the hour" / "two hours" / "75
  minutes" says the planned length; an open session asks at four hours.
- Sprint: a planned length (`minutes`) ends the sprint at the first block end past it with
  the end question. [Stop here] ends as `stopped`; with a task still open it adds
  [It's done], which marks the task done and makes the session `finished`. A new session
  ends the old as `stopped` (`switched` is only for a mode change: the new row keeps the
  start time and the task, and `switched_from` points back).
- [Body double] is on a task's nudge only for bigger jobs (effort 3 or more, or with
  steps), never on a medicine or a check-in, so device chores and quick errands keep
  [Done] [Later]. `TaskBoard.nudge_buttons` is the hook.
- Tools `start_body_double` (mode '', quiet, sprint, steps; minutes; task_id; what),
  `switch_body_double_mode`, `end_body_double(finished)`, in a new "body_double" tool group.
  While a session is on, the group is always sent (`Services.group_sources`, new) and an
  open item says how "I'm done" and "stop" end it. Starting refuses in burnout mode, and
  ends a break; starting a break or burnout mode ends the session as `stopped`.
- `/bodydouble [quiet|sprint|steps] [minutes]`. Evals: `body_double` cases (starting
  phrases, "pomodoro the laundry" isn't a task, "stop" mid-sprint, "I'm done"), with a new
  eval setup step `{"body_double": "sprint"}`. Routing cases: five more (the bound is now
  130).
- Setup: restart `themi run` (migration 0126).

### BD1b · Body double: Guided Step-Through in chat
Status: [x] 2026-11-06
Depends on: BD1a
Read first: F6a's and F26c's notes (steps on tasks); this section's intro.
- Guided mode uses the task's own `steps`. A task without steps (or no task) gets proposed
  steps from one structured call (a new AI task `body_double_steps`, its own route on the AI
  page): at most 12 short steps in the person's register. They're shown first: "Here's how
  I'd break it up:" [Go] [Change them] [No steps]; "Change them" takes their words. The
  steps are saved on the task only when they say so ([Keep these steps]).
- One message per session, edited in place (`Outbox.edit`): "Step 2 of 6: Clear the
  counter." [Back] [Next] [Done], and on the last step [All done]. "Next" also works typed.
- Steps tagged optional (F6a's "(Optional/Bonus)") show the tag and a [Skip] button.
- All done: the task is marked done (as BD1a's Done), outcome `finished`.
- Nudges are held as in BD1a. Twenty minutes on one step with no tap: one gentle line,
  "Still with you. Next step whenever you're ready." Never more than one, and never on an
  optional step.
- `switch_body_double_mode` into Guided keeps the elapsed time and starts at step 1.
Tests: unit tests for step navigation, skip, edit-in-place; scenarios: a six-step chore
with Back and Skip, a task with no steps getting proposed ones then kept. Evals: proposed
steps are short, concrete, in order, with no "you should".

Notes (2026-11-06):
- `themi.core.body_double_guided.GuidedSteps`, installed on `BodyDouble.guided`; taps go
  through `BodyDouble.act` as in BD1a. Migration 0127: the session's own `steps`, `step`,
  `step_since`, `steps_proposed`, `nudged` and `card_message_id` (the chat message that
  shows a session, for every mode: BD3a edits it), and `ai_routes` rebuilt for the new AI
  task `body_double_steps` (on the AI page; each person starts with their quick-jobs chain).
- Deviation, the card's words: "Step 2 of 6:" and the step on its own quoted line
  (`> Clear the counter`), as cooking does, so the PDA shield never rewords a step.
  Optional steps say "(optional)" after the count, keep their tag, and get [Skip].
- Proposed steps: one structured call with the job (and, when changing them, the earlier
  steps and their words) in delimited blocks, their phrasing register, at most 12 (trimmed,
  an optional one tagged "(Optional/Bonus)"). The card shows them numbered with [Go]
  [Change them] [No steps], plus [Keep these steps] for a task (saves them on the task, then
  goes). [Go] doesn't keep them. [Change them] asks "How would you change them?" and takes
  their next message. With no model, or [No steps], the session becomes quiet company
  (a switch, so the row says so).
- [Done] mid-way and [All done] both finish (the task too). Typed "next", "back", "skip"
  answer with a fresh card below and the old one says "(Carried on below.)"; "next" on the
  last step is All done.
- The gentle line comes at 20 minutes on a step, once a session at most, never on an
  optional step. Four hours on one step with no tap ends the session as `left`, quietly.
- Evals: `tests/evals/test_body_double_evals.py` (6 jobs, 5 to pass: at most 12 steps,
  eight words each, no advice words, in order where the job has one).
- Setup: restart `themi run` (migration 0127).
- Fix (2026-11-07, Michael on the Pi): [Go], [Change them] and [No steps] did nothing.
  Twenty minutes after the steps were proposed, the step check (`GuidedSteps.on_job`)
  bumped the session's `seq` though nothing had changed, so every button sent before it
  was out of date, and an out-of-date tap was dropped silently. The job no longer bumps
  `seq` (it only marks `nudged`), and an out-of-date tap now redraws that message as the
  session stands, with buttons that work (`BodyDouble._show_current`), never nothing.

### BD2 · Body double: choosing the mode, and learning from sessions
Status: [x] 2026-11-06
Depends on: BD1b, 19
Read first: the plan's Module behaviour B (Model, Learning); `themi.energy.outcomes` (the
same smoothing); this section's intro.
- Categories: `deep_work` (writing, coding, study, design), `admin` (paperwork, bills,
  forms, calls), `chores` (one household job), `tidy` (batch cleaning, organising,
  decluttering), `other`. A task's category is set by keywords first, then by a cheap
  structured call when the words don't settle it, and kept on the task (migration:
  `tasks.category`). The person can correct it ("that's admin"), which sticks.
- The starting table: deep_work → Silent Anchor, admin and chores → Guided, tidy → Sprint,
  other → Silent Anchor.
- Per-person defaults (migration: `task_mode_preferences`, member × category → mode):
  "always use pomodoro for tidying", and a row per category on My settings. A default always
  wins over the learned choice.
- Learning: for each person × category × part of the day (morning, afternoon, evening) ×
  mode, a smoothed rate of `finished` sessions (outcome `switched` counts against the first
  mode and for the second), with the person's energy at the start as a second split (low or
  not) once there are enough sessions. A learned mode beats the table only after at least
  three sessions in that cell and a clear lead. Kept in `themi.core.body_double_modes`,
  pure functions over the session rows, so it's easy to replace later.
- How it's used: with no mode said, the session starts in the chosen mode and says it once,
  as an offer: "Starting a sprint for this one." [Quiet instead] [Step by step instead].
  Never a reason that mentions energy or past failures.
- Mode chips on the nudge: a task nudge with [Body double] starts in the chosen mode.
Tests: unit tests for the classifier's keyword path, the table, the learning thresholds,
defaults winning; a scenario where three good sprints for tidying in the evening change the
suggestion from the table's. Evals: category picks for 30 real task titles from the Pi
(with the owner's say-so), no energy words in the offer.

Notes (2026-11-06):
- `themi.core.body_double_modes`: pure functions (`by_words`, `settled`, `part_of_day`,
  `observations`, `rate`, `learned`, `choose`) and `ModeChooser` (installed on
  `BodyDouble.modes`). Migration 0128: `tasks.category`, `task_mode_preferences` and
  `body_double_sessions.mode_chosen`.
- The kind of job: keywords first (tidying's words beat a plain "clean"); when none or
  several match, one structured call on the quick-jobs route (`structured_misc`), the job
  in a delimited block; with no model, the first keyword match or `other`. Kept on the
  task; a session with no words at all is `other` without a call. `set_job_category`
  ("that's admin") corrects a task or the session going on, and sticks.
- Learning: the same smoothing as `themi.energy.outcomes` from an even start (0.5, which
  counts as one: steps 1/2, 1/3, ... never below 0.1). A cell is person × kind × part of
  the day (morning 5-12, afternoon 12-17, evening otherwise) × mode; the low/not-low split
  is used once it has three sessions. A mode beats the table with three sessions in its cell
  and a lead of 0.2. A switched session counts against its mode and for the one switched to;
  the new row's own outcome counts as well.
- The table, as asked: tidy is already sprints, so the prompt's "three good sprints for
  tidying change the suggestion" can't show a change. The scenario uses chores (the dishes:
  guided by the table) in the evening instead.
- Defaults: `set_body_double_default` ("always use pomodoro for tidying") and a select per
  kind of job in My settings' "Body double" row ("Let Themi choose" clears it). A default
  always wins and starts without an offer.
- The offer: with no mode said and no default, the start opens with "Starting a sprint for
  this one." / "Quiet company for this one." / "Taking this one step by step." and buttons
  for the other two ([Quiet instead] [Sprints instead] [Step by step instead]), which
  switch. Never a reason. A nudge's [Body double] starts in the picked mode the same way.
- Evals: `test_body_double_categories` (30 titles written fresh, 26 to pass) and cases
  `bd-default`, `bd-offer-no-energy`. Follow-up: swap in 30 real titles from the Pi once
  their owner says yes.
- Setup: restart `themi run` (migration 0128).

### BD3a · Body double: the session page and the Telegram Mini App
Status: [x] 2026-11-06
Depends on: BD1a, W1
Read first: the plan's "The management site" and "Reaching the site" (Funnel); W1's notes
(the shell and kit); this section's intro.
- `/session` on the website: one full-screen page per person, their own current session
  only. Signs in as the site does, or, opened from Telegram, by the Mini App's `initData`
  (HMAC-checked with the bot token, under a minute old, mapped to the member by their
  Telegram id; anything else is 403).
- Each session start message (BD1a, BD1b) gains an [Open] `web_app` button to `/session`.
- The page: mode, task title, the timer (counts down in the browser from the server's end
  time and the server's now; the server is the truth), step text in Guided, and the same
  buttons as chat (Break, Keep going, Next, Done...), which post to the same `BodyDouble`
  methods. State comes from a small JSON endpoint polled every 5 seconds (htmx), so a tap in
  chat shows on the page and the reverse.
- Phone first: no horizontal scroll at 360 px, readable in light and dark, works with the
  screen kept on (`navigator.wakeLock` where offered). No scene yet: a plain layout BD3b
  dresses.
- Nothing about energy on the page.
Tests: unit tests for `initData` checking (good, stale, forged, unknown user), the state
endpoint per mode; integration tests for page access (someone else's session is 404); a
scenario where Next on the page edits the chat message.

Notes (2026-11-06):
- `themi.web.session_pages`: `GET /session` (a page of its own, no menu bar), `GET
  /session/state` (JSON), `POST /session/{id}/act` (CSRF-checked; someone else's is 404; an
  old `seq` does nothing) and `POST /session/telegram`.
- Mini App sign-in: Telegram puts `tgWebAppData` in the page's URL fragment, so the page's
  own script posts it to `/session/telegram` (no Telegram script is loaded; the CSP stays
  same-origin). `themi.channels.mini_app.check_init_data` checks the HMAC with the bot's
  token, `auth_date` under a minute old, and the user's Telegram id against the family;
  anything else is 403. Good data starts an ordinary site session (the same cookie).
- The session page alone may be framed by `https://web.telegram.org` (Telegram's web app
  shows Mini Apps in a frame), so it has no `X-Frame-Options` and its own
  `frame-ancestors`; every other page is unchanged.
- [Open] is a `web_app` button (`Button.web_app`, kept through the outbox), added to every
  session's first message by a start decorator, only when `site_url` is https (Telegram
  refuses others, so local runs have none). No BotFather setup is needed for inline
  Mini App buttons.
- Deviation: the page polls the JSON with its own small script (`static/session.js`)
  rather than htmx, since it draws the timer from the same data. Taps post with fetch and
  redraw from the JSON reply; without the script they're plain forms. `navigator.wakeLock`
  keeps the screen on where offered.
- The state: mode, label, phase, a line (the question, the step, "Quiet until 10 am."),
  the timer (`down` to the block's end in a sprint, `up` from the start otherwise), the
  step count in Guided, and the same buttons as chat for that moment. Never the energy
  level. A page tap goes through `BodyDouble.act_from_page`, which also edits the chat
  message showing the session (the question, or the guided card).
- Checked by eye at 360px in light and dark with headless Chrome: no sideways scroll; the
  scene is a plain panel until BD3b.
- Fix (2026-11-07, Michael on the Pi): opened from Telegram, the page stayed on "Opening
  your session...". The sign-in worked (the Pi had made a website session for each try),
  but Telegram's in-app browser never sent the cookie back, so the page reloaded signed out
  and without Telegram's data. Now `/session/telegram` answers with a one-time ticket (a
  sign-in link's token: once, 10 minutes), the page loads `/session?ticket=...`, and it
  carries its session in an `X-Themi-Session` header on every request (`Kit.current` reads
  the cookie or that header; a cross-site page can't set it, and POSTs still need the CSRF
  token). Reloads fetch a fresh ticket (`POST /session/ticket`); step pictures load through
  the same header. The cookie is still set for browsers that keep it. Also fixed: a page
  showing "No session going on" reloaded itself every 5 seconds.
- Fix (2026-11-07, Michael on iPhone and Telegram Web): the page loaded and kept itself up
  to date, but every tap did nothing. The in-app browser still held a cookie from an
  earlier /site sign-in; the server took that cookie's session ahead of the page's header,
  and the page's CSRF token (its own session's) failed the check, so each tap was a silent
  403, while reads, needing no token, worked. `Kit.current` now takes the page's
  `X-Themi-Session` header first, and the page no longer falls back to a session kept in
  `sessionStorage`. Taps and refusals are logged now, and the page reports its own script
  errors and refused requests (`POST /session/report`) to the server's log.
- Fix (2026-11-07, found by that log from Michael's iPhone): the real cause of the dead
  buttons. Each tap's form has a hidden input named `action`, which shadows `form.action`,
  so the script posted every tap to "[object HTMLInputElement]" and was turned away, in
  every browser, since BD3a. The script now reads and sets the attribute
  (`getAttribute("action")`). No test had run the page's script: the others post to the
  server directly. `tests/integration/test_session_page_browser.py` now loads the page in
  headless Chrome, taps [Go] and checks the session moved (skipped where Chrome isn't
  installed), and a unit test keeps `form.action` out of the script.
- Fix (2026-11-07, on the Pi): the session page answered "Internal Server Error". The
  package's data rule `web/static/*` didn't reach into `chameleon/` or `audio/`, so the
  installed app had no chameleon art (BD3b) and no loops (BD5a); tests run from the source
  tree and never saw it. `pyproject.toml` adds `web/static/*/*`, and
  `tests/unit/test_package_data.py` checks every file under `web/` and `storage/schema/`
  is covered.

### BD3b · Body double: Themi the chameleon
Status: [x] 2026-11-15 (built 2026-11-06)
Depends on: BD3a
Read first: this section's intro (the modes' scenes, original art only).
- `themi/web/static/chameleon/`: one SVG character, original, drawn as named parts (body,
  eyes, tail, hands, props) so CSS can animate them. Props: book, mug, broom, easel and
  brush, pencil, blanket.
- Scenes per mode: Silent Anchor (a desk by a window, rain or dusk outside, the chameleon
  reading, a slow breathing pulse by the timer); Sprint (perched on the timer); Guided (on a
  branch in the corner beside the big step bubble). Colours from the site's tokens.
- Animation states come from the server as flags in the state endpoint (`idle`, `sweeping`,
  `dozing`, `painting`, `stretching`, `doodling`, `cheering`), picked in Python from mode,
  category and phase: during a chores or tidy work block, a sweep every few minutes; on a
  break with no chat, one of the relaxed states, changing every minute or two; `cheering`
  for a moment at a finished block or step. Picked in code, tested, never random in tests.
- Break chat on the page: in Sprint's break, a [Chat] button opens a bubble over most of the
  page, the countdown kept in a corner. Messages go to the agent as that member's chat
  (the same path as Telegram) and replies are copied to the page as they go out through the
  outbox, so chat and page show the same conversation.
- `prefers-reduced-motion`: the scenes stay still, only the timer moves.
Tests: unit tests for the state picker (mode × category × phase); a page test that every
flag has a CSS state; a scenario of break chat on the page reaching Telegram too. Michael
and Erin look at the scenes on their phones before it's marked done.

Notes (2026-11-06):
- `static/chameleon/chameleon.svg`: one original character as named parts (`cham-body`,
  `cham-head`, `cham-eye` with a lid, `cham-tail`, `cham-hand-front`/`-back`,
  `cham-foot`) and props (`prop-book`, `-mug`, `-broom`, `-easel`, `-pencil`,
  `-blanket`, plus a "zz"). `scenes.svg`: a desk by a rainy window (Silent Anchor), a
  floor for the timer (Sprint), a branch (Guided). Both are put into the page inline
  (`kit.inline_svg`) so the stylesheet colours them from the site's tokens and moves their
  parts; neither carries a style or script (the CSP), which a test checks.
- Scenes: Silent Anchor reads at the desk with a mug, rain on the window, and a slow
  breathing dot by a small elapsed timer; Sprint perches on the big countdown; Guided sits
  on a branch in the corner above the step, which is a large bubble.
- `themi.core.body_double_scene.pick_state` gives the state flag in `/session/state`
  (`scene`): `cheering` for 20 seconds after a sprint block or a guided step is done
  (`cheer_until`, migration 0129); on a break, dozing, painting, stretching, doodling in
  turn every two minutes, or `idle` while they've chatted on the page in the last two
  minutes (`chat_at`); during work on a chores or tidy job, `sweeping` one minute in four,
  in any mode; otherwise `idle` (blinking and breathing). No randomness.
- Break chat: in a sprint's break the page shows [Chat], which opens a panel over most of
  the page with the countdown fixed in a corner. `POST /session/chat` logs the message and
  hands it to the agent as their own chat (`InboundEvent`, the Telegram path), so replies
  go to Telegram through the outbox; the page shows the conversation since the break began
  from `message_log`. Outside a break it does nothing.
- `prefers-reduced-motion`: every animation in the scene is off; only the timer moves.
- Checked by eye at 360px, light and dark, every state, with headless Chrome. Still to do:
  Michael and Erin look at it on their phones (then this is [x]).
- Setup: restart `themi run` (migration 0129).
- Done (2026-11-15): Michael confirmed the scenes come through on the phones. The AI step
  pictures (BD4) look rough, a separate matter from these hand-drawn scenes.

### BD4a · AI layer: image generation
Status: [x] 2026-11-06
Depends on: 06, F30d
Read first: the plan's AI backend (providers, routing per task, retries); F30d's notes (the
daily cap).
- `Provider.image(prompt, size) -> ImageResult` (bytes, mime type), and `router.image(...)`
  with per-member keys, retries, the breaker, fallback and the `ai_calls` record like
  `chat`. A new AI task `step_image` with its own route on the AI page.
- Adapters where the provider offers it: Gemini's image model and OpenAI's images API;
  Claude and local backends say they can't (the router falls back or reports it).
  Check the current models and prices first and write them in the notes.
- A daily cap per person (setting on the AI page, default 12), counted in `ai_calls`;
  over it, `router.image` refuses with a clear error and nothing is called.
- Prompts built in code from data: the step's text inside a delimited block, plus a fixed
  style line (a simple, friendly illustration, no text in the picture, no people's faces).
- `tests/fakes`: a scripted image provider that returns a small fixed PNG.
Tests: unit tests for routing, fallback, the cap, the prompt's delimiting; live smoke test
(opt-in, `tests/live`) for each adapter.

Notes (2026-11-06):
- Models and prices, checked 2026-11-06 on Google's pricing page
  (aistudio.google.com/docs/pricing): no Gemini image model has a free tier.
  `gemini-3.1-flash-lite-image` is $0.0336 a 1K picture (the default; Google suggests it in
  place of `gemini-2.5-flash-image`, $0.039, which shuts down 2027-03-15);
  `gemini-3.1-flash-image` $0.067; `gemini-3-pro-image` $0.134. OpenAI: `gpt-image-2`,
  billed by tokens; third-party figures put a low-quality 1024px picture at a few cents
  (OpenAI's own page wasn't reached; check it before relying on that). `gpt-image-1` was
  retired 2026-10-23. At the default cap (12 a day) Gemini is at most about $0.40 a day each.
- So the open decision's default ("the person's Gemini key") needs billing turned on for
  that key; the free-tier key the family uses for chat can't make pictures. Without it,
  pictures fail and BD4b falls back to text, as it does past the cap.
- `Provider.image(prompt, size) -> ImageResult` (bytes, mime type) on every adapter: Gemini
  asks the route's model for an IMAGE response (1:1); OpenAI-compatible calls the images
  API at low quality (Ollama and LM Studio say they can't); Claude says it can't.
  `TaskClient.image` goes through the router like `chat` (per-member keys, retries, the
  breaker, fallback, an `ai_calls` row).
- AI task `step_image` (migration 0130 rebuilds `ai_routes`): each person's chain is their
  quick-jobs chain, with Gemini's image model or `gpt-image-2` as the route's model. On
  the AI page it's "Pictures for guided steps", with the cap beside it.
- Cap: `members.image_daily_cap` (0-100, default 12; 0 turns pictures off), counted from
  today's successful `step_image` calls in `ai_calls` (local midnight). Past it,
  `ImageCapReached` and no model is called.
- `themi.core.step_images.image_prompt(step, notes, earlier)`: a fixed style line (simple,
  friendly, no text, no faces) and the step, the old prompt and their words each in a
  delimited block.
- Fakes: `ScriptedProvider.image` returns `TINY_PNG` unless something is queued
  (`queue_image`, `queue_error(..., "image")`). Live: `tests/live/test_image_providers_live.py`
  (`THEMI_LIVE_GEMINI_IMAGE_KEY`, `THEMI_LIVE_OPENAI_IMAGE_KEY`; a few cents each). Not run.
- Setup: restart `themi run` (migration 0130); turn billing on for a Gemini key (or add an
  OpenAI backend) and put it first in "Pictures for guided steps".
- Follow-up (2026-11-06, Michael): free pictures through Cloudflare Workers AI.
  `themi.ai.adapters.cloudflare.CloudflareProvider`, a new backend kind `cloudflare`
  ("Cloudflare Workers AI (pictures only)"; chat and the rest say they can't, so the router
  moves on). It runs `@cf/black-forest-labs/flux-1-schnell` at 4 steps and decodes the
  base64 picture (JPEG). Free tier: 10,000 neurons a day per account, no card; at 4.8
  neurons a 512px tile and 9.6 a step, a 1024px picture is about 58, so some 170 a day
  (Cloudflare's pricing page, 2026-11-06; my arithmetic). Migration 0134 rebuilds
  `ai_backends` for the new kind, keeping `ai_routes` aside and putting it back (a test
  checks they survive). Live test: `THEMI_LIVE_CLOUDFLARE_TOKEN` and
  `THEMI_LIVE_CLOUDFLARE_ACCOUNT`, not run.
- Setup for Cloudflare: a free account at dash.cloudflare.com; its account ID (the
  dashboard's sidebar) and an API token with the "Workers AI" permission (My Profile → API
  Tokens → Create). On the AI page, add a backend: Cloudflare Workers AI, the account ID as
  its address, the token as its key; put it first in "Pictures for guided steps" (Gemini
  after it as a fallback). Restart `themi run` first (migration 0134).

### BD4b · Body double: a picture for each step
Status: [x] 2026-11-06
Depends on: BD1b, BD3a, BD4a
Read first: this section's intro (Guided Step-Through).
- When a guided session starts, a background job makes each step's picture in order
  (the current step first), under the daily cap. Files under `data/step_images/` (never
  committed), a `step_images` table (session, step index, prompt, file, status, made_at).
  Pictures for a task's saved steps are kept and reused next time.
- The page shows the step's picture in the big bubble, a soft placeholder while it's made,
  the text alone if it fails or the cap is reached (said once: "No more pictures today; the
  steps are all here.").
- Redoing one: "make step 3 cleaner", "show it from above", on the page (a text box under
  the picture) or in chat. One call makes a new picture from the step, the old prompt and
  their words (as data). The new one replaces the old for that step.
- Chat shows pictures only when asked ("send me the picture"), as a photo; the chat message
  stays text.
- Images are served by an authenticated route, only to the session's owner.
Tests: unit tests for the job order, reuse, cap and failure fallbacks; a scenario of a
guided session where step 2's picture is redone. Evals: redo requests read as instructions
for the picture, never acted on as anything else.

Notes (2026-11-06):
- `themi.core.step_images.StepPictures`: when a guided session's steps are settled (the
  task's own steps, or [Go]/[Keep these steps]), a `body_double.pictures` job makes each
  step's picture in turn, the current step first, then the rest after it, then those
  before. Files in `step_images/` beside the database (`data/step_images/`, not committed);
  rows in `step_images` (migration 0131), one per session and step.
- Reuse: a step of a task whose words match a picture made before for that task (and whose
  file is still there) uses it again, with no call.
- Past the cap: the step and every step left are `capped` (text alone), and the page says
  "No more pictures today; the steps are all here." under the step. A picture that fails is
  `failed`: that step is text alone, and the job goes on to the next.
- The page: the step's picture above the step's bubble, a soft pulsing placeholder while
  it's made, nothing when there's none. A text box under it ("Change the picture: from
  above") posts to `/session/pictures/redo`.
- Redo: `redo_step_picture(step, words)` in chat or the page's box queues one new picture
  from the step, the old prompt and their words, each in a delimited block; the new file
  replaces the old (the page's address changes with it). Their words never do anything
  else; evals `bd-redo-picture` and `bd-redo-not-a-task` check that.
- Chat: `send_step_picture(step)` sends the picture as a photo ("Step 2 of 6") only when
  asked; the card stays text. That needed photos in the outbox: `Outbox.send_photo` (sent
  at once as a reply, its caption shielded) and `TelegramChannel.send_photo`; the fake
  Telegram answers `sendPhoto`.
- `GET /session/pictures/{session}/{step}` serves a file only to the session's owner
  (anyone else: 404).
- Setup: restart `themi run` (migration 0131). Pictures need BD4a's setup (a key that can
  make them).
- Fix (2026-11-07, Michael on the Pi: no pictures at all). The Cloudflare backend's model
  was saved as "FLUX.1 schnell", a display name, so every call got 400 "No route for that
  URI"; the Gemini fallback has no free picture quota (429). The Cloudflare adapter now runs
  the default model for anything that isn't a Workers AI ID (`@cf/...`, `@hf/...`), and the
  AI page says to leave the model blank. Checked on the Pi with the same account: pictures
  come back.
- Change (2026-11-07, Michael): the pictures show Themi, the session page's chameleon,
  doing the step alongside them. Tried on the Pi with FLUX.1 schnell: the delimited-block
  prompt drew its tags and the step as garbled captions ("the chore.", "Scrum the sink.")
  and the scenes didn't show the chore. Now one sentence built in code ("A cosy cartoon
  illustration of Themi, ..., busy with a household chore (scrub the sink), holding the
  right tools in the room where it happens. Soft colours, simple shapes, clean flat art,
  textless."), the step and redo words cleaned to plain lower-case phrases (no markup,
  quotes or line breaks, 160 characters). Deviation from BD4a's delimited block, since a
  picture model has no tools or instructions to take over and draws whatever it's sent. Six
  test pictures (sink, mop, towels) came out text-free, with Themi doing each chore. A redo
  is the step plus their words; the old prompt isn't stacked on.
- Fix (2026-11-07, Michael: the picture's space showed but stayed empty). The pictures were
  made (session 9's all on the Pi), but the page fetches each with its session header and
  shows it from a `blob:` address, which the CSP's `img-src 'self' data:` refused. The
  session page alone now allows `blob:` images. The headless-Chrome test now also runs the
  picture job and checks the step's picture actually loads on the page.

### BD4c · Body double: better step pictures, the same Themi in each
Status: [x] 2026-11-17
Depends on: BD4a, BD4b, BD3b
Read first: BD4a's and BD4b's notes (the Cloudflare backend, the prompt built in code);
Cloudflare's FLUX.2 [klein] 4B changelog (2026-01-15: multipart form, `prompt`, `width`,
`height`, `seed`, `guidance`, `input_image_0`..`3` each under 512x512, 4 steps fixed).
Asked for by Michael on 2026-11-15: the step pictures come through but look rough, and he
wants better ones without paying.
- The Cloudflare backend's default model becomes `@cf/black-forest-labs/flux-2-klein-4b`
  (free tier: about 104 neurons a 1024px picture, so some 95 a day; Cloudflare's pricing
  page, 2026-11-15). It is sent as a multipart form (`prompt`, `width`, `height` 1024, and
  the reference pictures as `input_image_N`). FLUX.1 schnell keeps its JSON request when
  it's the backend's model.
- If klein answers 400 (other than a safety refusal), the same backend tries FLUX.1
  schnell once and logs it, so a change on Cloudflare's side leaves pictures coming.
- `Provider.image(..., references=())`: pictures the model should keep to. The Cloudflare
  klein call sends them; models that can't take them ignore them.
- The reference is the session page's chameleon (BD3b's `chameleon.svg`), drawn to a PNG
  under 512px with resvg in the site's light colours, props hidden, once per process.
  Step pictures send it, and the prompt says to keep the chameleon from image 0.
Tests: klein's multipart request (fields, the reference as `input_image_0`); schnell's
JSON request kept; the 400 fallback to schnell; a safety refusal isn't retried; the
reference PNG is a PNG under 512px in both sides; step pictures pass it.
A live check on the Pi with Michael's account before it's marked done.

Notes (2026-11-15):
- `CLOUDFLARE_DEFAULT_IMAGE_MODEL` is `@cf/black-forest-labs/flux-2-klein-4b`; a backend
  with its model blank (or a display name) runs it. Any `@cf/black-forest-labs/flux-2-`
  model is sent as a multipart form (`prompt`, `width`, `height`, `input_image_N`, built as
  file parts so it is multipart even without a reference); schnell keeps its JSON.
- Fallback: a 400 or 404 from a FLUX.2 model, other than an NSFW refusal, is logged and
  FLUX.1 schnell is asked once on the same backend (`ImageResult.model` says which drew it).
  Outages (429/5xx), bad tokens (401) and refusals aren't retried there; the router
  handles them as before.
- `ImageReference(data, mime_type, subject)` and `references=` on `Provider.image` and
  `TaskClient.image`. Only Cloudflare's FLUX.2 uses them: each adds "Draw <subject>
  exactly as in image N." to the prompt (Cloudflare counts from image 0). Gemini, OpenAI
  and schnell ignore them; Gemini could take one later as an image part.
- `step_images.chameleon_reference()`: `chameleon.svg` with the light theme's colours put
  in as a `<style>` (no CSS variables: resvg has no site stylesheet), props hidden, cropped
  to the chameleon on white, 480x310 PNG, made once per process. If it can't be drawn,
  pictures go without it.
- Tests changed: `test_ai_cloudflare.py`'s schnell request test now names schnell (the
  default moved), and the default-model asserts say klein.
- Setup: none if the Cloudflare backend's model is blank on the AI page; if it says
  `@cf/black-forest-labs/flux-1-schnell`, clear it. Restart `themi run`. Live check:
  `THEMI_LIVE_CLOUDFLARE_TOKEN=... THEMI_LIVE_CLOUDFLARE_ACCOUNT=...
  THEMI_LIVE_PICTURE_DIR=/tmp make test-live` draws one picture with each model to compare.

- Tried on the Pi (2026-11-17, Michael's account, klein): the SVG chameleon as reference
  pastes its side-on pose into every picture, and in 4 of 5 chores it isn't doing the
  chore. Words alone draw it doing each chore well, but the character changes from picture
  to picture. A chameleon klein drew itself, sent with "a new scene with a new pose; image
  0 only shows what the character looks like", kept its face and markings in a new pose;
  the reference's background leaked in. So BD4d replaces the reference.
- Done (2026-11-17): klein and the multipart form ran live on the Pi (17 pictures, none
  fell back to schnell). The reference itself is BD4d's.

### BD4d · Body double: a Themi character sheet for the step pictures
Status: [x] 2026-11-17
Depends on: BD4c
Read first: BD4c's notes (what the Pi showed on 2026-11-17).
- The chosen candidate (klein, words only: full body, standing, plain white background) is
  committed as `themi_home/web/static/chameleon/reference.png`, under 512x512, and sent in
  place of the SVG drawing (`chameleon_reference()` reads the file).
- The prompt opens "A new scene with a new pose; image 0 only shows what the character
  looks like." The Cloudflare form's added line drops "exactly" ("Keep <subject> as in
  image N."), and the subject is "the chameleon's face, colours and markings".
- `image_prompt`'s description of Themi is rewritten to match the chosen character, and
  adds "no labels or writing on anything" (a spray bottle came out with a fake label).
Tests: the reference is the committed PNG, under 512px; the prompt's wording; the form's
line. A live check: five chores on the Pi, the same character in each, doing the chore.

Notes (2026-11-17):
- Michael picked candidate 5 (teal, big round eyes, mint-striped belly, striped tail). A
  spiral tail was tried (5 as reference, "curl the tail"): klein drew it as a snail shell
  in every scene, so Michael kept the original tail. `reference.png` is candidate 5 with
  its ground shadow whitened, 480x480.
- Wording, as tried on the Pi: the Cloudflare form now opens the prompt with "Image 0 only
  shows what the chameleon looks like: draw it in a new scene and a new pose, keeping its
  face, colours and markings." (opening it, not appended; "exactly" is gone). The step
  prompt says "turned toward the work and caught mid-action": without it Themi stood
  facing the viewer holding the tools.
- Deviation: no "no labels" line. "Plain unlabelled bottles and boxes" put bottles and
  boxes in every picture, so the style names nothing to leave out (a test checks).
- Live (2026-11-17, the Pi, this code loaded from the working copy): dishwasher, towels,
  sweeping, mirror, plants: the same Themi in all five, each doing the chore. Two brooms
  in the sweeping one.
- `chameleon_reference()` reads the PNG (BD4c's SVG drawing is gone, with its tests);
  missing file: pictures go without it.
- Setup: update the Pi (the PNG ships in the package; `web/static/*/*` covers it).

### BD3c · Body double: the session page's chameleon redrawn as the chosen Themi
Status: [x] 2026-11-17
Depends on: BD4d
Read first: BD3b's notes (named parts, colours from tokens, no style in the SVG).
- `chameleon.svg` redrawn by hand to look like BD4d's chosen character (standing,
  front three-quarter, its colours as new tokens in both themes), keeping every named
  part and prop, so every state and scene still works. Original art, drawn as SVG paths.
Tests: BD3b's page tests (every flag has a CSS state, no style or script in the SVG);
checked by eye at 360px, light and dark, every state.

Notes (2026-11-17):
- `chameleon.svg` redrawn: standing, front three-quarter, a round head with two big white
  eyes, a smile, a mint belly with two darker bands, arms at its sides, stubby feet, and a
  tail curled up behind on the left with bands (a dashed stroke along it). viewBox is now
  `0 0 120 150` (portrait); props are redrawn around the new hand (book, mug, broom, easel,
  pencil, blanket, apron, spoon, zz) and may hang outside the box (`overflow: visible`).
- Same named parts as BD3b (`cham-body`, `-head`, `-eye`, `-pupil`, `-lid`, `-tail`,
  `-hand-front`/`-back`, `-foot`); `cham-spots` and `cham-crest` are gone, and the new
  ones are `cham-belly`, `-stripe`, `-outline`/`-limb` (a limb is a dark wide stroke under a
  teal narrow one), `-glint`, `-lash`, `-crease`. Arms swing from the shoulder.
- Colours: new tokens `--cham`, `--cham-belly`, `--cham-stripe`, `--cham-line`,
  `--cham-eye` in themi.css, light and dark, and in the cook page's explicit dark theme. The
  chameleon no longer takes `--accent`, so it stays teal on the cook screen (it was olive
  in CK12's light theme and yellow in the kitchen theme).
- Sized by height now, not width: 78% of the scene up to 15rem; sprint 8.5rem on the
  timer; guided 80%; cooking 74% on the stool.
- Tests: every `cham-*` class the CSS styles is drawn in the SVG; the `--cham` tokens in
  both themes and the cook page's dark theme; the chameleon's rules don't use `--accent`.
- Checked by eye with headless Chrome: every state at 240px and 344px wide, light and
  dark; the cook bar at 1024px in light, dark and kitchen. Not looked at on a phone yet.
- Setup: update the Pi and restart `themi run` (static files only, no migration).

### BD5a · Body double: built-in music
Status: [x] 2026-11-06
Depends on: BD3a
Read first: this section's intro (music).
- A few built-in loops (lofi, rain, soft piano, brown noise) under `web/static/audio/`,
  each with a free licence (CC0 or similar) written in `static/audio/LICENCES.md`. Small
  files (Opus or AAC, under 5 MB each).
- On the session page: a music control (play or pause, which loop, volume), kept per
  person (migration: `members.body_double_sound`, `members.body_double_volume`).
  Silent Anchor and Sprint default to the person's choice; nothing plays until tapped the
  first time (browsers block it anyway).
- In chat: "play rain" sets the choice for the page.
Tests: unit tests for the setting; a page test that every listed loop exists and has a
licence line.

Notes (2026-11-06):
- The loops are original, not downloaded: `tools/make_loops.py` synthesises them with
  ffmpeg's noise and expression sources (no samples), so they're ours and dedicated CC0 in
  `static/audio/LICENCES.md`. Four, about a minute each, mono AAC (`.m4a`, which every phone
  browser plays; Opus in Ogg doesn't play on older iPhones), 350-480 kB: lofi (soft keys,
  80 BPM beat, crackle), rain (filtered pink noise), soft piano (four chords at 66 BPM) and
  brown noise. Rerun the script to change them.
- `themi.core.body_double_music`: `LOOPS`, `loop_for` (chat words), and the tool
  `choose_session_sound` ("play rain"), in the body double tool group. Migration 0132:
  `members.body_double_sound` (default lofi) and `body_double_volume` (0-100, 50).
- The page: [Play]/[Pause], the loop, and a volume slider, saved to them through
  `POST /session/music` (CSRF-checked; a bad value is 400). Nothing plays until they tap
  Play; changing the loop keeps it playing. Shown in every mode.
- Setup: restart `themi run` (migration 0132).

### BD5b · Spotify: playing their own music
Status: [x] 2026-11-06
Depends on: BD5a, 21, 11
Read first: the plan's Integrations and Trust tiers; this section's intro (Premium).
- `themi.connectors.spotify`: OAuth (authorization code with PKCE) from Accounts, tokens
  encrypted at rest, refresh handled. A Spotify developer app is setup the user does
  (client id in `.env`, the Funnel callback URL registered), documented in DEPLOY.md.
- Calls: search (playlists, albums, tracks), the account's devices, start or resume a
  playlist or album, pause, next, volume. Premium is checked at link time; without it,
  "play X" sends the item's link instead.
- Tools: `play_music` and `pause_music`, a new action category "music" in the trust tiers
  (Tier 2 to start: done, then told). "Play my focus playlist" works in or out of a session.
- With no active Spotify device: one line saying to open Spotify on the phone or speaker,
  then try again; no retries in a loop.
- A session can carry its music: what played is kept on the session row (for BD5c).
- `tests/fakes`: a fake Spotify API with devices, a Premium and a free account.
Tests: unit tests for OAuth, refresh, the Premium check, no device; scenarios: "put on lofi
while I work" in a session, a free account getting a link. Live smoke test opt-in.

Notes (2026-11-06):
- `themi.connectors.spotify`: `SpotifyClient` (the wire: PKCE sign-in, `/me`, search,
  their playlists, devices, play, pause, next, volume) and `SpotifyLinks` (each person's
  own link). Migration 0133: `spotify_links` (refresh token encrypted, display name,
  Premium), `spotify_states` (the one-time state and the PKCE verifier, encrypted, 10
  minutes), the `music` category, and `body_double_sessions.music` / `music_name`.
- Linking is personal, on Accounts ("My music"): `POST /accounts/spotify/link`, then
  `/auth/spotify/callback`, which completes only for the signed-in person who started it.
  Premium is read from `/me` then; a 403 PREMIUM_REQUIRED later also marks it free.
- `themi.core.music`: tools `play_music(query)` and `pause_music`, in a new "music" tool
  group, staged through the trust tiers (`music.play`, `music.pause`) as asked in chat.
  The `music` category is household-scoped and starts at Tier 2, as the prompt says; it's
  the one category that does (the autonomy test names it). "my ..." looks in their own
  playlists first, then search (playlists, albums, tracks). Free: "Here it is on Spotify:
  <link>". No device: one line to open Spotify and ask again; no retries.
- A session's music: what Themi played, and a built-in loop the moment they tap Play on
  the page (the page posts `played`), is kept on the session row for BD5c.
- `tests/fakes/spotify.py` (`fake_spotify`): PKCE checked, devices, Premium and free
  accounts, their playlists and a catalogue. A live smoke test wasn't added: Spotify's
  sign-in needs a person at a browser, so there's no unattended way to get a token.
- Setup (DEPLOY.md and `.env.example`): a Spotify developer app with the Funnel callback
  `<public URL>/auth/spotify/callback`, `SPOTIFY_CLIENT_ID` in `.env`, each person's
  Spotify email under the app's User Management (development mode), then each links on
  Accounts. Restart `themi run` (migration 0133).

### BD5c · Body double: music that suits the task
Status: [x] 2026-11-06
Depends on: BD2, BD5b
Read first: BD2's notes (the learning model); this section's intro.
- For each person × category × part of the day, what played in their `finished` sessions
  (built-in loops and Spotify items). The best one is offered at a session's start, once:
  "Rain again, like last time?" [Play] [Not now]. With nothing learned yet: the category's
  default (lofi for deep work, an upbeat built-in for tidying).
- Never started on its own; never mentions how sessions went.
Tests: unit tests for the pick and thresholds; a scenario where the offer follows three
finished sessions with the same playlist.

Notes (2026-11-06):
- `themi.core.body_double_music.pick` (pure, over the session rows): for the session's
  kind of job and part of the day, the music that played most in their `finished`
  sessions, once it has played in at least two (the latest breaks a tie). Else the kind's
  default: lofi for deep work, and lofi for tidying too, since none of the built-ins is
  fast (they're kept at 60-90 BPM; an upbeat loop is a follow-up if wanted). Admin, chores
  and other have no default, so nothing is offered until something is learned.
- `MusicOffers`, a start decorator: one line on the session's first message ("Rain again,
  like last time?" or "Some lofi while you work?") with [Play] [Not now]. [Play] on a
  built-in sets it on the session page (browsers won't start sound by themselves; it says
  to tap play there); on Spotify it goes through the music tier like `play_music`, by the
  item's uri. [Not now] removes the line. Never started on its own; the words never say
  how sessions went.
- Spotify items need BD5b set up; when it isn't, a learned Spotify pick isn't offered.

### BD6a · Body double: the page on the cook screen's shell
Status: [x] 2026-12-16
Depends on: CK16
Read first: the Cooking Companion Plan's "The quieter screen" (the shell and its last lines); the
mock's `Session.dc.html`; the "Rules every prompt here keeps" under Cooking companion; the Build
Plan's "F. Body double".
- `session.html` takes CK16's header, ••• menu, dock and sheets, from the same files. The page
  fills the window and doesn't scroll. The scene's picture is on the left and the words on the
  right on a tablet; a phone, or a tablet held upright, stacks them.
- Header: what they're doing, the mode in quiet words, •••. The menu: Quiet company, Sprints,
  Step by step (through `BodyDouble.switch`, which keeps the session's task), text size, the
  look, [Full screen] where allowed, [Open in browser] in Telegram, [Stop here].
- Text size and look are settings of their own on `BodyDoublePreferences`, drawn in Settings
  from their `setting(...)` fields. They start at 100% and the device's light or dark, as now.
- Sprints: the countdown big beside the picture, with few words. Quiet company: no big clock;
  the elapsed time stays subtle, as the spec asks.
- Dock: Themi's face, [Music] (the sounds, volume, and their Spotify with Shuffle, in a sheet),
  [Chat] on a break only, and the moves. Every choice of today stays: sprint [Break], a break's
  [Carry on], quiet [Done] and [Not finished]. One main move shows; the others are quieter beside
  it, and [Stop here] is in the menu too.
- A question ("That's 25 minutes. Break for 5?") shows in the main area with its answers as
  large buttons (at least 60 px), from `question()`, and the dock offers no other move.
- On a break, Chat opens as a sheet and the countdown stays in sight.
- `scene.css` and the scenes are the wall's too: the wall's body double looks as it did.
- The guided mode works in the new shell as it is until BD6b.
Energy: none. Nothing the page shows or keeps is about capacity; the settings are how it looks.
Tests: the two settings kept per person; every phase's choices on the page are the same as
chat's; browser tests at the rules' sizes for quiet, a sprint, its end, a break with chat open
and a typed line through a redraw, and 200% text on a phone; switching mode from the menu; the
music goes on with its sheet closed; the wall's scene tests unchanged.

Notes:
- The page is `templates/session.html` with `session/_view.html` (drawn again from the new
  `/session/view` when the state's `drawn` changes), `_company.html` (music, chat, Themi's
  sheet: drawn once) and `_act.html`; its styles are `session.css`. `/session/prefs` keeps the
  text size and the look.
- What both screens may look like is in `session_look.py`. [Full screen], the rail's scroll, the
  toast and the countdown over a sheet moved from the cook screen's files to the shell's.
- The scene keeps the art's shape and fills its frame, Themi placed in the art's terms; a low,
  wide frame stops growing before Themi's head is cut. `scene.css` is untouched.
- A new mode from the menu no longer loses what comes after in a run, the routine or the read
  playlists: `switch` carries them over. When no steps come back for Step by step, the page says so.
- The proposal's answers are in the main area already; BD6b still has its rail, the picture's
  place and the menu's [Done].

### BD6b · Body double: the guided mode's rail, step and picture
Status: [x] 2026-12-16
Depends on: BD6a, CK17
Read first: BD6a's; `body_double_guided.py`; the Notes of BD4a to BD4d.
- The steps on CK17's rail: a short title each (`fallback_title`, no new model call), ✓ on those
  passed. A tap goes there with a new `goto` act: it moves and ticks nothing on the task, since
  only [Next] and [All done] do that.
- The step: "Step 2 of 4", its words as the headline, "(optional)" where it is; for a run of
  several tasks, the part it's in.
- The step's picture takes the scene's place on the left when there is one, with Themi small in
  its corner; while it's being made the scene shows. "Change the picture" is a small button on
  the picture that opens a sheet with the words and [Redo].
- Dock: [Back], [Skip] on an optional step, "Next: <title>", "All done" on the last. [Done],
  which ends the whole thing early, moves to the ••• menu as "I'm done with all of it".
- The first list ("Here's how I'd break it up:") in the main area with [Go], [Change them], [Keep these
  steps] when there's a task, and [No steps].
Energy: none.
Tests: `goto` forward and back ticks nothing on the task, and a stale `seq` moves nothing; the
picture's three states and Redo; the proposal's four choices; a run of two tasks; browser tests
at the rules' sizes; a guided scenario finished on the page with the chat card following.

Notes:
- `goto:N` on `GuidedSteps.act` only moves; a step jumped past shows ✓ ("passed") without being
  ticked. The chat card follows it, as any move on the page.
- A rail title is the whole step when it fits in 24 characters, else `fallback_title`'s words.
- While a picture is being made the scene shows with "Drawing this step…"; with none (the cap, a
  failure) the scene stays and "Change the picture" is still there. Redo is for the step its
  sheet was opened on.
- The time spent stays, small, under the step: the old page showed it in step by step too.
- After [Change them] the page only asks for their words, as before: they're typed in chat. A
  field for them on the page would be a small follow-up.
- On a real iPad and phone, the list in CK20's Notes goes for this page too, and: the break's
  countdown over the chat, and the step's picture with Themi in its corner.
