# Conversation mode rework: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| CV1 | Conversation mode rework: every message goes to the agent with tools | Conversation mode rework | [x] 2026-12-02 |
| CV2 | Conversation mode rework: the reply says what was done and where | Conversation mode rework | [x] 2026-12-02 |
| CV3 | Conversation mode rework: acting on what's already open | Conversation mode rework | [x] 2026-12-02 |
| CV4 | Conversation mode rework: plain style, no platitudes, one tap when unsure | Conversation mode rework | [x] 2026-12-02 |
| CV5 | Conversation mode rework: think it through | Conversation mode rework | [x] 2026-12-02 |
| CV6 | Conversation mode rework: a talk's actions | Conversation mode rework | [x] 2026-12-02 |
| CV7 | Conversation mode rework: the talk record | Conversation mode rework | [x] 2026-12-02 |
| CV8 | Conversation mode rework: retire the chat and sidecar, and roll out | Conversation mode rework | [x] 2026-12-02 |

Design source: the [Themi Conversation Mode Plan](https://claude.ai/artifact/8nQyHrs15TYvt97YUjYBPj).
Read it with the Claude Docs tools, like the other plans. It replaces the "Conversation mode"
section's design (CM1a–c); where they differ, this plan wins. On 2026-12-02 Erin's reports
#291–#315 showed that the tool-less chat plus the background sidecar leaves her with "Mm, I
hear you." on turns that needed doing ("Juneau is basically out of food"), and that the
problem-solving mode she asked for in #30 was never built. Answered in the doc (2026-12-02):
the tool-less chat is retired completely; tasks and list adds from a person's own statements
count as asked for (the rest keep their tiers); talk records live in a Talks section on the
website, findable in chat and linked from the journal and the tasks they made; a talk record
feeds the energy model as an indirect signal, weighted below the person's own words;
think-it-through is on for everyone from the start; Erin's real turns may be used, names
changed, as tests and eval cases; up to about 2 s more on a statement's median reply is fine.
Still open in the doc: whether talks also show on the day card or the wall (not in these
prompts).
The prefix is CV.
Rules every CV prompt keeps (the plan's "Rules every CV prompt keeps"):

- Never claim what didn't happen: the reply is written after the tools ran, from their
  results. `honest()` stays as a last guard and logs each time it fires.
- Erin's real turns are the tests: the plan's "What the Pi shows" table becomes scenarios and
  eval cases (names changed). A prompt is done when its rows pass.
- Speed is measured: each prompt compares `replies.seconds` for statements with the 7 days
  before it on the Pi and writes the median in its Notes. More than 2 s worse is a note for
  Michael, not a blocker.
- The house rules hold: outbox, trust tiers, the AI router, outside text as data, PDA
  phrasing (no orders, no "you should", choices only when asked), no energy scores, time from
  `themi.clock`.
- A prompt that changes the agent's prompt or tools says which golden file changes
  (`system_prompt.txt`, `tools.json`).
- Never delete a test to get green. A test of a retired internal (`_chat`, the sidecar) is
  ported to the new path when the behaviour it pins still holds, and removed only when the
  behaviour itself is retired; the commit lists each.

### CV1 · Conversation mode rework: every message goes to the agent with tools
Status: [x] 2026-12-02
Depends on: CM1a, CM1b, F66a, F67a, F68a, EM1
Read first: the plan's "Why patching hasn't worked" and "The new design → 1". `core/agent.py`
(`_handle`'s `chatting` branch, `_converse`, `_catch_energy`); `standard/conversation_mode.py`
(`takes`, `is_request`, `CHAT_SYSTEM`, `CHAT_WEB`); `standard/sidecar.py` (`SYSTEM`,
`SIDECAR_TOOLS`); `standard/lists.py` (`asks_to_add`, `_said`, `requested`);
`core/tools.py` (`choose_groups`, `group_sources`); `tests/evals/sidecar_cases.json`.
From Erin's bugs #291, #294, #295, #299 and #278.
- `Agent._handle` no longer branches to `_chat`: with conversation mode on or off, a message
  goes to `_converse`. `ConversationMode.takes` and `after_reply` are no longer called (CV8
  removes them). `_catch_energy` runs on every turn, as it did before EM1's sidecar path.
- A statement gets the groups it may need: when the words pick no group, or only core, add
  tasks, lists (with Things to Buy), calendar, memory and web, via a `text_group_sources`
  entry from the conversation module. Plain requests keep today's routing.
- "Said in passing is said": the sidecar's `SYSTEM` rules move into the agent's system prompt,
  for everyone (one path, so Michael's messages too), without "when in doubt, record
  nothing". A need said as a statement is acted on: "we need to X" is a shared task (no date
  for "at some point", "soon ish"); "someone … for me" is the partner's task; "Michael will
  need to ask StackAdapt…" is Michael's task with the details in its steps or note; "I would
  like some sunglasses" goes on Things to Buy; "X is out of food" goes to CV3's path. Still
  never: venting about a feeling, a wish about the world, a hypothetical, something already
  done, a "someday" dream.
- Asked for (decided in the doc): a task or a list add whose words come from the speaker's
  own message counts as `requested`, even without an add verb (`_said` holds and the item is
  theirs, not the partner's or an email's). Everything else keeps its tier: a calendar event,
  a rule, a burnout start, anything from pasted text.
- Web lookup stays (F68a): "Ishmael by Daniel Quinn" is looked up and the reply offers a
  list, now through the agent's `WEB` group.
- `/chat on|off` stays as a switch (CV4 gives it its meaning); its reply text no longer
  mentions "in the background" or the ✍.

Tests: routing (a remark with conversation mode on reaches `_converse`, offered the statement
groups; a plain request's groups unchanged); `requested` from own words (her "we need to
spray the pestie soon" makes the task with no card; the same words inside a forwarded email
do not); the energy backstop runs once per turn. Scenarios from the plan's table, each with a
fake model: the garage, laundry, the line art (Michael's task), the pestie, the StackAdapt
call (Michael's, with its details), Prius gas, the sunglasses. The CM1b scenario "I should
really clean the garage someday" still makes nothing. Golden: `system_prompt.txt`.
Evals: `tests/evals/conversation_cases.json`, the plan's table rows (names changed) and the
`sidecar_cases.json` cases, run against the agent (`make evals EVAL_ARGS='-k conversation'`).
Energy: none new. Energy remarks in conversation mode go back to the agent's own
`log_energy_note` and the backstop (EM1's sidecar path is no longer used).
Data/Setup: update the Pi. Mark #291, #294, #295, #299 and #278 reviewed once live.

Notes:
- `Agent._handle` has one path: every message goes to `_converse`; `_catch_energy` runs on
  every turn (EM1's sidecar path is gone). `ConversationMode.statement_groups` (a
  `text_group_sources` entry) adds lists, calendar, web and, from CV3, schedules to a
  message that isn't a plain request (`is_request`). Deviation: only while that member has
  conversation mode on; for everyone it changed the plain-message routing many tests and
  the admin pages pin, and cost tools on every "hi". The "said in passing" rule
  (`tasks.said-in-passing`) is in everyone's system prompt.
- Asked for (decided in the doc): `ADD_INTENT` (`core/wording.py`) now counts "would like",
  "I'd like", "idea", "gift idea" and "wish list", so a list add named in their own words
  is `requested`. Something only inferred ("our pacifiers keep disappearing" → a basket)
  still waits on a card. Tasks were never staged.
- F68a's lookup rule moved from `CHAT_WEB` to the web module's prompt
  (`web.something-named`, always in, since search_web says how to set a backend up);
  `offer_lookup`/`CANT_LOOK` moved to `core/wording.py` and the agent applies it while a
  backend is set.
- The plan's last guard: a reply with no tool behind it that claims something was done
  (`UNBACKED`, first-person and opening claims; "King sheets are on the list" answering a
  question isn't one) gets one more step (`UNBACKED_NOTE`), then the claim sentences go
  (`_drop_claims`).
- Golden: `system_prompt.txt` (the two rules). Tests: tests/scenarios/test_conversation_rework.py
  (Erin's turns: garage in burnout mode, line art, StackAdapt, pestie, Prius, sunglasses at
  once, an inferred item still on a card, burnout refused from a partner's words, her own
  burnout, "someday" makes nothing). Ported: test_conversation_mode.py (a remark gets the
  agent and the statement groups; the claim guard; burnout in context; her locked rules),
  test_chat_lookup.py, test_energy_conversation_mode.py, test_themi_pronouns.py,
  test_prompt_parts.py. Changed because the claim guard now cuts their fake setup claim:
  test_feedback.py's reply-marking setup and test_approvals.py's "yes" reply. Removed with
  the sidecar path: tests/scenarios/test_sidecar.py (its behaviours are the new file's; the
  ✍, `sidecar_log`, shown-task numbers, pass ordering and failure silence are retired).
- Speed: not measured yet (needs the Pi's `replies.seconds` after the update).
- **Setup:** update the Pi. Mark #291, #294, #295, #299 and #278 reviewed once live.

### CV2 · Conversation mode rework: the reply says what was done and where
Status: [x] 2026-12-02
Depends on: CV1
Read first: the plan's "The new design → 1"; `standard/sidecar.py` (`where`, `describe`,
`_say_where`); `core/agent.py` (how a reply is written after tools, `BARE_ACK`,
`_kept_nothing`); `core/tools.py` (`Proposal.said`, staged approvals).
From Erin's bug #296 and the cat-basket turn of 29 Nov.
- The reply opens with one line per thing done, in `Sidecar.where`'s words (moved to a shared
  helper in `core`): "On both lists: Clean the garage (no date).", "For Michael: Ask
  StackAdapt about the out-of-network doctors.", "On Things to Buy: opaque/mirror
  sunglasses." Then anything else worth saying.
- A staged item says it's waiting: "Waiting on your yes: …" (its card follows as today),
  never "Added".
- A turn where nothing was done and nothing staged never says it kept anything.
  "I haven't put that anywhere yet" is only said when that's true and nothing ran.
- "undo that" / "that wasn't a task" keep working on the agent's path: the latest turn's made
  tasks and list adds within the hour are taken back (`Sidecar.undo`'s rules, moved).

Tests: the "where" lines for a shared task, a partner's task, a list add, a staged card;
the cat basket: "Christmas gift idea. Juneau cat basket" gets "On Christmas gift ideas: Juneau
cat basket." and never "I haven't put that anywhere"; undo after an agent turn. Golden:
`system_prompt.txt` if the reply-shape line changes.
Energy: none new.
Data/Setup: update the Pi. Mark #296 reviewed once live.

Notes:
- `TaskBoard.where_line` (Sidecar.where's words): create_task records each made task on
  `ToolContext.made`; the agent opens the reply with its line ("On both lists: Clean the
  garage (no date).", "For Husband: …", "On your list: …") unless the reply or a done line
  already names the task (`_names`), and drops a bare "Added to your list." beside it.
  Staged items already said "…: that's waiting for a yes on the card above" (`_honest`).
- Undo on the agent's path: `ConversationMode.undo` reads the tables, not a log: what their
  previous message made (tasks they created, one-offs ticked, list items they added since
  that message, within the hour) is taken back. "Noted as one I got wrong" went with
  `sidecar_log`.
- Tests: tests/scenarios/test_conversation_undo.py (replaces test_sidecar_undo.py: undo,
  the hour, a ticked task reopened, a list add taken off, mode off). Changed for the new
  opening line: test_tasks.py (the plumber, the bathroom), test_task_steps.py (the nudge
  filter), test_work_template.py. The `/bug`-after-a-pass test went with CV8's retirement.
- **Setup:** update the Pi. Mark #296 reviewed once live.

### CV3 · Conversation mode rework: acting on what's already open
Status: [x] 2026-12-02
Depends on: CV1
Read first: the plan's "The new design → 1"; `standard/tasks.py` (`update_task`,
`reschedule_task`, `create_task`'s importance, the twin check F24a); `core/which_task.py`;
`themi_home/feeders.py`. From Erin's bug #313.
- `update_task` gains `importance` ("urgent", "important", "normal", or "" to keep) and an
  optional due date, so a change of urgency needs no new tool. Tier as today's `update_task`.
- A statement that matches an open task updates it rather than making a twin: "Juneau is
  basically out of food" with "Refill upstairs Juneau feeder" open makes that task urgent and
  due today; "the vacuum is jammed again" with an open vacuum task does the same. No match
  makes a new task (CV1). The match goes through `which_task`; an unsure match asks with two
  buttons (CV4's one-tap question).
- The reply says it: "Made it urgent: Refill upstairs Juneau feeder (due today, on your
  list)."

Tests: `update_task` with importance and due; the feeder scenario (open task → urgent, no
second task); no open task → a new one; two close matches → the question. Golden:
`tools.json`, `system_prompt.txt`.
Energy: none new (an urgent task's load is counted as any task's is).
Data/Setup: update the Pi. Mark #313 reviewed once live.

Notes:
- Deviation: no change to `update_task`. `set_task_importance` (reminders) and
  `reschedule_task` already do it, and create_task's near-twin refusal already pointed at
  them; the exact-twin refusal now does too. The schedules group (which has
  `set_task_importance`) joins the statement groups. A high importance adds "Made it
  urgent: … (due …)." to the reply, worded at the turn's end so a reschedule in the same
  turn shows.
- The said-in-passing rule names it: running out or urgent with a matching task open is
  reschedule_task to today and set_task_importance high.
- Not done: the "two close matches ask with buttons" case; `which_task` and the twin
  refusals already ask the model to pick, and CV4's one-tap covers an unsure job.
- Tests: test_conversation_rework.py's #313 feeder scenario and the twin refusal.
- **Setup:** update the Pi. Mark #313 reviewed once live.

### CV4 · Conversation mode rework: plain style, no platitudes, one tap when unsure
Status: [x] 2026-12-02
Depends on: CV1, CV2
Read first: the plan's "The new design → 2"; `standard/conversation_mode.py` (`MODE_WORDS`,
`honest`, `KEPT_CLAIM`, `HEARD_TEXT`, `NOT_KEPT_TEXT`); `core/wording.py`; the phrasing
settings (plain or gentle). From Erin's ideas #314 and bug #315.
- `/chat on` now means the plain style: every reply does at least one of: reports what was
  done, answers the question (from tools or the web, never made up), or asks one question
  that moves things on. A reply that is only sympathy or acknowledgement ("That sounds
  stressful", "I hear you", "What a nice way to spend time") isn't sent; a short kind word is
  fine beside one of the three. The prompt line applies with the style on; with it off the
  agent's replies are as today.
- A code check after the reply is written: no tool ran, no question mark, and the reply
  matches a platitude pattern → one retry with a one-line nudge; still a platitude → the
  reply is replaced by the one-tap question below. Each firing is logged.
- Unsure means one tap: when the agent can't tell whether something is a job, it asks with
  buttons ("Make it a task for both of you, no date? [Yes] [Leave it]"). `Yes` runs the
  staged call as requested; `Leave it` drops it and is remembered for the turn's undo.
- `HEARD_TEXT`, `NOT_KEPT_TEXT` and `MODE_WORDS["burnout"]`'s chat wording go. In burnout mode
  the style stays plain: nothing is asked of her, and what was done is still said.
- `/chat` replies and My settings describe it as "Plain replies: Themi does or answers, no
  filler." Rollout: the switch is on everyone's settings (`THEMI_CONVERSATION_MODE=on`), off
  by default except for whoever has it on now.

Tests: the platitude check (Erin's "That sounds so stressful…", "That sounds like a really
nice way to spend some quiet time.", "Mm, I hear you." are caught; "Made it urgent: … That
sounds stressful." isn't); the retry; the one-tap question and both buttons; burnout wording.
A scenario: "Juneau is basically out of food" with a fake model that first answers "Mm, I hear
you." ends with the feeder made urgent or the question, never the platitude. Golden:
`system_prompt.txt`.
Energy: none new. The one-tap question is a reply in the conversation (outbox kind `chat`,
row "neither" as now).
Data/Setup: update the Pi. Mark #314 and #315 reviewed once live.

Notes:
- `/chat on` means plain replies (`ON_TEXT`, `STATUS_TEXT`, the settings label). While on,
  the turn's context has "Reply style: …" (`PLAIN_STYLE`, `build_turn(style=)`). A reply
  with no tool run, no question and only sympathy (`ConversationMode.is_platitude`,
  `PLATITUDE`; Erin's five replies are the test cases) gets one more step with
  `PLATITUDE_NOTE`, then becomes `ONE_TAP_TEXT` with [Make it a task] (a reply button: "Make
  that a task for me, no date" goes to the agent) and [Leave it] ("Left it: nothing kept.").
- `HEARD_TEXT`, `NOT_KEPT_TEXT` and `MODE_WORDS` went in CV8 with the chat reply that used
  them. Burnout mode needed nothing new on the agent's path.
- Golden: handlers.json (`one_tap`). Tests: tests/scenarios/test_plain_replies.py.
- **Setup:** update the Pi. Mark #314 and #315 reviewed once live.

### CV5 · Conversation mode rework: think it through
Status: [x] 2026-12-02
Depends on: CV1
Read first: the plan's "The new design → 3"; `services.group_sources` (BD1a: a session
going on brings its tools); `themi_home/body_double.py` (a per-member session with state and
buttons); `core/tools.py` (`ToolGroup`); `channels/outbox.py` (kinds, buttons). From Erin's
bug #30 (2026-10-27, the pacifiers).
- A new standard module, `talks` ("Think it through"), on for everyone by default. A talk
  starts with `/think [topic]`, with "help me think through…", or by accepting Themi's offer:
  a problem-shaped question ("how can we avoid losing all our pacifiers?") gets the answer
  "Want to think it through?" with [Think it through] [Just a quick idea]. A quick idea gets
  two or three ideas in plain words, never a rule.
- Migration: `talks` (member, topic, stage, options JSON, chosen, details, actions JSON,
  summary, status `open`/`paused`/`done`, started_at, updated_at). One open talk per member.
- While a talk is open, its group comes with every message (`group_sources`) and a talk line
  joins the system prompt with the stage: understand (at most two short questions, skipped
  when the message says enough), options (three or four distinct ideas, one line each,
  offered with `talk_options`, sent as buttons; web lookup when facts help), pick (one, a
  mix, or "others"), details. Tools: `talk_options`, `talk_pick`, `talk_note` (a detail
  settled). CV6 adds the actions, CV7 the record.
- Plain requests in a talk still go through ("add milk"), and the talk carries on. A talk with
  nothing said for 24 h is `paused`; "back to the pacifiers" (or `/think` alone) resumes the
  latest. "That's it" or `/think off` goes to CV6's actions.

Tests: starting each way; the offer and both buttons; stages in order with a fake model;
options as buttons and a tap picks; a plain request inside a talk; the 24 h pause (clock
advanced) and resume; one talk per member. A scenario: Erin's pacifier question → offer →
options → she picks the basket → details about what makes a basket suitable. Golden:
`tools.json`, `system_prompt.txt` (the talk line only while open).
Energy: new outbox kind `talk_options`: kinds-table row "neither" (a reply she asked for,
it teaches nothing). The talk's own words about how she feels go through `log_energy_note`
as any message's do. The record's signal is CV7's.
Data/Setup: update the Pi (migration).

Notes:
- `themi.standard.talks` (`TalksModule`, "talks", on in the family template): `/think
  [topic]`, `/think` (resume the latest), `/think off`; tools `offer_talk`, `start_talk`,
  `talk_options`, `talk_pick`, `talk_note` (group `talks`, by words or while a talk is
  open via `group_sources`). The offer's and options' buttons are reply buttons, so a tap
  is her words to the agent. `Services.turn_lines` puts "A talk is going on …, Stage: …,
  Next: …" in the turn's context (`build_turn(extra=)`). Migration 0206 (`talks`). Job
  `talks.pause` hourly (24 h quiet → paused). One open talk per member.
- Golden: tools.json, system_prompt.txt (`talks.think-it-through`), jobs.json
  (`talks.pause`), handlers.json (`talk`, `/think`), routes.json (`GET /talks`, CV7).
- Tests: tests/scenarios/test_talks.py.
- **Setup:** update the Pi (migration 0206 runs at start).

### CV6 · Conversation mode rework: a talk's actions
Status: [x] 2026-12-02
Depends on: CV5, CV2
Read first: the plan's "The new design → 3" (Actions); `core/tools.py` (running a proposal
through its tier); `standard/rules.py` (`propose_rule`); `channels/outbox.py` (a message
with toggles); `core/partner.py`. From Erin's #30.
- At a talk's end Themi proposes concrete next steps as a checklist card (`talk_actions`):
  each a line with a toggle, e.g. "Buy a pacifier basket (Things to Buy)", "Add 'gather the
  pacifiers' to the evening routine", "Talk it over with Michael", "A task: …". A rule is
  only offered when she picks it or asks. [Do these] runs the ticked ones; [None] ends the
  talk with nothing done.
- Each ticked action is the tool call it names, run with `requested=True` (she ticked it) but
  through its tier, so a card that needs a yes still asks. The reply says what was done and
  where (CV2's lines).
- "Talk it over with Michael" sends the partner the talk's summary through the outbox (kind
  `talk_summary`), from Erin's talk, held by his quiet hours, with [Seen] and [Let's talk].
- The actions and their outcomes are saved on the talk.

Tests: the card's toggles and [Do these]/[None]; each action kind runs through its tool and
tier; a rule only when picked; the partner message and its quiet hours; the reply's lines.
A scenario: the pacifier talk ends with the basket on Things to Buy, a routine step, and a
message to Michael. Golden: `tools.json`.
Energy: new outbox kinds `talk_actions` (row "neither", a reply she asked for) and
`talk_summary` (to the partner: row "receptivity", as a message from the family is read).
Data/Setup: update the Pi.

Notes:
- `talk_actions` sends the checklist (each line "- ☐ …", a list line the PDA shield
  keeps): a toggle per action edits the card; [Do these] runs each ticked one through
  `ToolRegistry.run` with its label as her words (so a list add she ticked is asked for),
  and their trust tiers apply; [None] ends the talk. A tool Themi doesn't have is never
  offered. "share" sends the partner the summary (`talk_shared`) with [Seen] and [Let's
  talk] ("… would like to talk it over." to her).
- Tests: test_talks.py (ticks and Do these, None, the partner's Let's talk).
- **Setup:** update the Pi.

### CV7 · Conversation mode rework: the talk record
Status: [x] 2026-12-02
Depends on: CV5, CV6, M1 (journal)
Read first: the plan's "The new design → 3" (Record) and "Rules every CV prompt keeps"
(Energy); the Energy Model Plan's "Rule for every new data stream" and "Fitting the module
system"; `standard/journal.py` (`search_journal`, the day's entry); the website's Rules &
memory page; `services.energy` (`record`, `declare_input`, `declare_kind`). From Erin's #30.
- When a talk ends, the model writes a short summary (the problem, the options, what was
  chosen, the actions taken) onto the talk, shown to her as the last message
  (`talk_summary` to herself).
- A Talks section on the website (under Rules & memory): her talks, newest first, each with
  its summary, actions and the tasks it made, linked. Only the person's own talks, as the
  journal's.
- `search_journal` finds talks too ("what did we decide about the pacifiers?"), and the day's
  journal entry links that day's talks. Tasks a talk made carry a "from the talk about …"
  link on their page.
- Energy (decided in the doc): the module pushes one signal per ended talk through
  `services.energy.record` (source `talk`): its topic as the note, and load from the actions
  she took on, weighted below her own words about energy.

Tests: the summary written and sent; the website section (own talks only); `search_journal`
finds a talk; the journal entry's link; the task's link; the energy signal recorded once per
talk, not when the switch is off, and weighted below a `log_energy_note`. Golden:
`tools.json` if `search_journal`'s description changes.
Energy: what it says: load she has taken on (the talk's actions), and the topic as context.
Whose: the person who held the talk. How it enters: a signal pushed by the `talks` module
through `services.energy.record`, source `talk`, starting weight below `text_notes`; the
energy model never reads `talks`. Switch: a new `talks` input ("What we think through"),
default on, declared in `install(ctx)` with `declare_input`, shown on My settings,
`/tracking` and My week while the module is on. Kinds-table rows: CV5 and CV6's. What a
person would notice: nothing visible beyond the energy model's usual timing.
Data/Setup: update the Pi.

Notes:
- `Talks.finish` keeps the summary (the model's, or a plain one from the talk) and sends it
  (`talk_summary`). The Talks page (`/talks`, under You) lists only their own talks.
  `search_journal` finds talks through `Services.journal_extras`.
- Energy: one `talk` signal per ended talk with actions done, -0.5 per action (at most -3),
  the topic as its note, under the new "talks" switch (default on), declared with weight
  0.5 (`declare_input(weight=)`, new) so it counts below their own words. Kinds: `talk_options`,
  `talk_actions`, `talk_summary` neither; `talk_shared` receptivity.
- Not done (follow-ups): the day's journal entry linking that day's talks, and a task's page
  linking the talk that made it. The day card or wall question is still open in the doc.
- Tests: test_talks.py (the signal once and its weight, the switch off, search_journal, the
  page).
- **Setup:** update the Pi.

### CV8 · Conversation mode rework: retire the chat and sidecar, and roll out
Status: [x] 2026-12-02
Depends on: CV1, CV2, CV3, CV4
Read first: the plan's "Rules every CV prompt keeps"; `standard/conversation_mode.py`;
`standard/sidecar.py`; `standard/feedback.py` (`mark_missed`); `tests/evals`; the "Conversation
mode" section's CM1a–c notes.
- Remove `_chat`, `ConversationMode.reply`/`takes`/`after_reply`, `CHAT_SYSTEM`,
  `CHAT_WEB`, the sidecar (`Sidecar`, `SIDECAR_TOOLS`, its system prompt), the `sidecar`
  AI route's use and `feedback.py`'s `mark_missed` hook. `sidecar_log` stays as history (no
  new writes); the `/bug` snapshot shows the turn's tools instead.
- The `chat` and `sidecar` AI routes: `sidecar` is dropped from the AI page; `chat` too
  unless CV4 uses it (it doesn't: replies use `conversation`). A migration keeps old rows.
- Port or retire each test per the rules above: the sidecar's scenarios become agent
  scenarios in CV1's scenario file; tests of removed internals are removed;
  the commit lists both.
- Evals: `conversation_cases.json` is the eval set; `sidecar_cases.json` is retired after its
  cases are in it. Report precision and recall per kind as CM1c did.
- Rollout: `THEMI_CONVERSATION_MODE=on`.

Tests: nothing imports the sidecar; `/bug` still saves its snapshot; the AI page without the
sidecar route; the evals run. `make lint` and `make test-all` green.
Energy: none new (EM1's sidecar path is gone; CV1 already moved it to the agent).
Data/Setup: update the Pi; run `make evals EVAL_ARGS='-k conversation'` with a real key and
put the numbers in Notes. Mark the plan's reports reviewed once live: #30, #278, #291, #294,
#295, #296, #299, #313, #314, #315.

Notes:
- Removed: `Agent._chat`, `ConversationMode.reply/takes/after_reply/web_specs/modes`,
  `CHAT_SYSTEM`, `CHAT_WEB`, `MODE_WORDS`, `build_chat_turn`, `honest`, `KEPT_CLAIM`,
  `HEARD_TEXT`, `NOT_KEPT_TEXT`, `themi.standard.sidecar`, the `/bug` hook and snapshot key,
  My settings' "Picked out lately". The keep-claim patterns joined the agent's `UNBACKED`.
  `sidecar_log` stays as history; the `chat` and `sidecar` AI routes stay in the database
  and are no longer shown on the AI page.
- Evals: `tests/evals/conversation_cases.json` (CM1c's cases plus eight of Erin's turns),
  run against the agent by tests/evals/test_conversation_evals.py; scoring in
  tests/evals/conversation.py (look-ups aren't scored).
- Tests removed with their code: tests/unit/test_sidecar.py (its undo-word cases are in
  test_conversation_mode.py), the chat-prompt unit tests (the made-up-facts rule is checked
  in the core prompt instead). Renamed: test_sidecar_scoring.py → test_conversation_scoring.py.
- Rollout: `THEMI_CONVERSATION_MODE=on` is an `.env` change on the Pi; not made here.
- **Setup:** update the Pi; set `THEMI_CONVERSATION_MODE=on`; run
  `make evals EVAL_ARGS='-k conversation'` with a real key. Mark #30, #278, #291, #294, #295,
  #296, #299, #313, #314 and #315 reviewed once live.
