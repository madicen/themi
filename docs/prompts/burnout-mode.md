# Burnout mode: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| BO1 | Burnout mode: medicine stays with its person | Burnout mode | [x] |
| BO2 | Burnout mode: dated things get an owner, and "handled" is true | Burnout mode | [x] |
| BO3 | When someone sounds unsafe | Burnout mode | [x] |
| BO4 | Burnout mode: the wall | Burnout mode | [x] |
| BO5 | Burnout mode: the partner's side | Burnout mode | [x] |
| BO6a | Burnout mode: the plan made on a good day | Burnout mode | [x] |
| BO6b | Burnout mode: short versions, and routine steps handed on | Burnout mode | [x] |
| BO7 | Burnout mode: letting go, and coming back | Burnout mode | [x] |
| BO8 | Burnout mode: a gentle hello after a few weeks | Burnout mode | [x] |
| BO9 | Burnout mode: "The rest is kept" as a resting space | Burnout mode | [x] |
| BO10 | Burnout mode: "Up for something?" on the wall | Burnout mode | [x] |

Round two (Michael, 2026-12-22), after using BO1 to BO8: the wall's "The rest is kept." looks
plain and sits off the items' edge, and someone resting would like to pull one thing when
they're up to it. How it looks and works is in the interactive mock, Wall: burnout column and
one-thing card, https://claude.ai/artifact/F67Tt7PiabKMcE8ZG2azT4 (a design canvas, read with
the artifact tools). The rules in [prompts/burnout-mode.md](prompts/burnout-mode.md) hold,
above all: the wall never says or hints why a column is short.



Design source: [Burnout mode audit](https://claude.ai/artifact/2JEbBbTgmwwabPh2FcNHeC) (an
artifact, read with the artifact tools): the research, the gaps, the four groups and the before
and after mocks. Read its "Letting things slide safely means sorting first" and "Before and
after" before each prompt. It builds on F22d (the mode), F42b, F66d, EM2a and F103b, whose notes
are worth reading (`python tools/prompts.py show F22d`). The prefix is BO.

What the audit found, by running the app (2026-12-20):
- A medicine with a time due today went to the partner ("Taken already, or later?"); one with no
  time was held, so nobody was asked. `Burnout._time_sensitive` never looks at `task.medicine`.
- A bill due the next day and an overdue registration, with no time and not marked important,
  sat for four days with nobody told.
- With both partners resting nothing is handed on, and the reply is still "it's all handled".
- `/resume` ends the burnout pause while `burnout.current` still says it's on.
- The wall is the same before and after, and its note can name the resting person's chore.
- The partner got one nudge a task in four days: no overview, limit or check that it was done.
- A week later the first message back was "Was due 21 Oct: ... Done already, or later?".

Decided by Michael (2026-12-20):
- A medicine nobody answers: the partner is told. Erin hasn't seen this one yet (BO1).
- A can't-slip thing the partner can't do may be said to the person resting once, on the last
  workable day.
- The wall says "The rest is kept." under a shortened column.
- Themi checks in after a few weeks, gently (BO8).

Rules every BO prompt keeps:
- Only the person turns it on or off. Nobody is ever asked whether they're better or ready to stop.
- To the person resting: statements, short, one thing at a time, nothing that needs a reply. Rest
  is never given as a job ("Time to rest"). BO3's direct question is the one exception.
- "Handled", "covered" or "someone has it" is said only when it's true at that moment.
- The wall can be seen by guests and children: it never says or hints why a column is short.
- The partner's messages say "running on empty" at most, never "burnout mode" (F22d), and they
  can always say it's too much.
- Texts below are the drafts Michael has seen in the mocks. A changed or new text is listed in
  the prompt's Notes for his approval, and passes the PDA shield unchanged (as
  `test_the_shield_leaves_its_words_alone` checks).

### BO1 · Burnout mode: medicine stays with its person
Status: [x] 2026-12-20
Depends on: F22d, Rx1
Read first: the audit's "Sam's pill" mock; `burnout.py` (`_time_sensitive`, `hand_over`),
`tasks.py` (`prompt`, `MEDICINE_ASK`, the `not_sure` action), `channels/kinds.py`; F22d's "Known
gaps".
- A bug fix, so it starts with failing tests: a medicine is never handed on, and its nudge isn't
  held by the burnout pause, with a time or without. F22d left medicine held because it shares
  the `task` kind, which the one-nudge-at-a-time gate and reactions depend on: give it a kind of
  its own, or let the pause pass medicine tasks, whichever leaves that gate and reactions as they
  are. Quiet hours, breaks and other pauses hold it as they do now.
- One without a time goes at the usual moment for a dated task; it isn't left for the evening.
- In burnout mode the text is "<title>, whenever you're near it." with [Taken] [Not sure].
- Unanswered: asked once more after 1 hour; after 2 hours the partner gets "<name>'s <title>
  hasn't been ticked off yet. It may already be taken, so it's worth checking with <name> before
  another one." with [It's taken] [I'll check]. "Not sure" is an answer: Rx1's safe wording, and
  the partner isn't told. A medicine set aside from shared displays (`off_displays`) is private:
  the partner is told only "One of <name>'s medicines hasn't been ticked off yet...".
- The two times are constants in one place (Michael: first guesses). With no partner, or the
  partner resting too, nobody else is told.
- An open medicine already handed on when this goes live comes back to its person.
Energy: burnout is the person's own state, read through `keys.burnout`. A new kind for the
medicine nudge, if made, keeps the `capacity` row and teaches nothing in burnout (EM2a). The
partner's message is a new kind, `medicine_unanswered`, row `neither`.
Tests: with and without a time, never handed on and both sent; the hour and the two hours; Taken,
Not sure and a tick on the wall each stop it; the private one; both resting; other pauses still
hold it; the gate and reactions unchanged. Scenario: a whole day unanswered.
Setup: Michael checks with Erin that telling the partner is all right before this goes live.

Notes:
- `standard/burnout_medicine.py` (`Doses`), hung on the board's `own_nudges`: only while its
  person is resting does a medicine go as the new kind `medicine`; outside the mode nothing
  changed, so the `task` gate and reactions are untouched. A medicine on both lists isn't asked
  about here (the partner has its nudge).
- The nudge reads "Whenever it's handy: <title>." rather than "<title>, whenever you're near
  it.": titles are often "Take ...", which first in a message reads as an order. The partner's
  message puts the title first for the same reason: "Not ticked off yet: <title> (<name>'s)...".
- One due when the mode starts is asked about half an hour after the first reply, or at its time.
- `burnout_doses` is in the module's own migrations (`burnout_schema/`). `burnout.medicine` runs
  every 5 minutes. The partner is any reachable grown-up who isn't resting (`Burnout.partner`);
  tasks are no longer handed to a child.
- "It's taken" closes it without crediting the partner. A put-off one isn't followed up until
  it's asked again.
- Texts approved by Michael 2026-12-20. Setup: he checks with Erin about telling the partner;
  restart (applies the module's 0001).

### BO2 · Burnout mode: dated things get an owner, and "handled" is true
Status: [x] 2026-12-20
Depends on: BO1
Read first: the audit's four groups, "Turning it on", "When there's nobody to hand to" and
"Worrying about what's held"; `burnout.py` (`hand_over`, `SIGNAL`, the texts), `commands.py`
(`resume`), `ai/router`.
- Sorting: each of the person's open tasks is in one of four groups: `cant_slip` (safety,
  children, pets, money or legal dates with a penalty, anything marked important or with a time),
  `smaller`, `can_wait`, `let_go`. When the mode starts, one background model call sorts the
  tasks the plain rules don't settle, titles only, as data in a delimited block. The hourly
  job sorts new ones. A dated one-off it isn't sure of is `cant_slip`; an undated one is
  `can_wait`. With no model, the rules alone decide, the same way when unsure. Medicines are
  BO1's and never sorted.
- Kept in a new table beside `burnout_handoffs` (declare its owner), with who decided.
- `hand_over` hands on `cant_slip` tasks from three days before they're due, not only on the day,
  and overdue ones. `_time_sensitive` goes.
- `Burnout.covered(member)`: whether every `cant_slip` task due in the next 7 days has someone
  not resting. The first reply, "still on" and "looked after" lines, and `SIGNAL` read it:
  - covered: "Burnout mode is on. What can't wait has someone on it, and the rest is on hold."
    (and two or three variants as plain);
  - nothing can't wait: "Burnout mode is on. Nothing here has to happen this week.";
  - not covered: "Burnout mode is on, and the nudges have stopped. One thing has a real date this
    week: <title>, <day>. It's here if a good moment turns up." (at most two named).
  "Rest is the only thing on today", "Time to rest" and "resting is all that's left" go, here and
  in `email_audit.BURNOUT_REST_TEXT`.
- "What am I forgetting?" gets a real answer: who has what, one line, then what's on hold. A new
  read-only tool gives the model those facts, and `SIGNAL` says to use it when they ask, and to
  validate first when they're worried.
- `/resume` (and "back to normal") with burnout mode on ends every other pause and leaves this
  one, and says so: "Everything else is back. Burnout mode is still on; /burnout off ends it."
  A burnout row whose pause has already ended (from before) gets its pause back.
- The module's summary stops saying it notices when someone is low.
- Not here: email that's time-sensitive but not urgent still waits, as Erin asked (F42b).
  Whether one with a real deadline should come through is a question for her; put her answer in
  Notes.
Energy: burnout is the person's own state, as now. No new kind or switch. The sort is about
tasks, not energy, and nothing is recorded as a signal.
Tests: the bill and the registration are handed on, "Sort the mail" isn't; the three days; the
rules with no model; a title that reads like an instruction changes nothing; each text by what's
covered; both resting; `/resume`; the row put right; the tool, with its eval case. Scenario: the
audit's four days, with everything owned.

Notes:
- `standard/burnout_sort.py` (`Sorter`): the rules are read live from the task (importance, a
  time, words such as bill, vet, daycare, or sort, clean, dishes); only what they can't tell is
  asked, by the 5-minute job `burnout.sort`, and kept in `burnout_sorted` with who decided
  ("model", or "rule" for nobody sure). A dated one waiting for its answer isn't handed over yet,
  so nothing goes to the partner and back.
- "Has someone" counts a partner who isn't resting and takes it three days before, so one due in
  five days isn't named to the person resting. Changed from the drafts: an overdue one reads
  "<title>, from Monday"; three or more read "A few things have real dates this week. The first
  two: ...".
- Texts new here (Michael approved them 2026-12-20): the two other covered variants, "Burnout mode's on, so
  all of this is on hold." (a tap on an old button), "There's nothing on your list just now.
  Nothing at all is fine.", "Nothing else was paused...", and email's "That's all sorted." in
  place of the rest line.
- `burnout_covered` is the new tool. `/resume burnout` says how to end the mode; it doesn't.
- The module is called "Burnout mode" on the Modules page (it was "Burnout watch").
- `test_burnout.py`'s "handed on when their day comes" now starts five days out, since three
  days ahead is handed on at once.
- **Open question for Erin:** should an email with a real deadline (not urgent) come through in
  burnout mode? It still waits, as F42b left it.
- Setup: restart (applies the module's 0002).

### BO3 · When someone sounds unsafe
Status: [x] 2026-12-20
Depends on: F22d
Read first: the audit's "Sounding unsafe" mock and "It can become dangerous";
`core/listening.py`, `core/agent.py` (where the overwhelm and burnout signals are added),
`burnout.SIGNAL`; KT4 (the tween's safety signals: a child's chat is that prompt's, not this).
- For every adult, in burnout mode or not. Nothing in Themi covers it today, and burnout mode's
  own guidance (no questions, mention rest) is the wrong answer here.
- Before building, read current public guidance on what to say (988 Lifeline, #BeThe1To, WHO) and
  put the links and what they changed in Notes.
- A backstop in code, as `listening.py` does for overwhelm: plain first-person words of wanting
  to die, being better off dead or gone, or hurting themselves, and not figures of speech
  ("this traffic is killing me", "dead tired"). A match, or the model's own reading through a
  standing instruction, replaces the overwhelm and burnout signals for that turn and the next few.
- Draft reply: "I'm really glad you told me. Are you thinking about ending your life? You can call
  or text 988 right now, any hour. If you're in danger, call 911. I can also let <partner> know
  you'd like some company." with [Tell <partner>]. On a code match the numbers are always in the
  reply, whatever the model writes, and when the model can't be reached the fixed text goes.
- No tasks, lists, jokes or rest advice in that turn. The PDA shield leaves the text alone.
- The partner is told only on the tap: "<name> would like some company now." Nothing about why.
  Themi never tells anyone by itself, and says it isn't watching all the time if asked.
- The words aren't kept as a fact, a feedback report or an energy note, and are redacted in logs.
- Numbers are a household setting with the US ones as the default.
Energy: none, on purpose: what's said here is never read as an energy signal. The partner's
message is a new kind, `company`, row `neither`, sent at once and held by nothing.
Tests: the phrases that match and the ones that don't; in and out of burnout mode; the numbers
always there; the model down; the tap and its words; nothing recorded; nothing for a child's
chat. Eval cases for plain, indirect and figure-of-speech messages.
Setup: Michael approves the final text before this goes live.

Notes:
- Read for this (2026-12-20): [#BeThe1To's five steps](https://www.bethe1to.com/bethe1to-steps-evidence/),
  988's [Get help](https://988lifeline.org/get-help/) and
  [Help someone else](https://988lifeline.org/help-someone-else/), and
  [WHO's fact sheet](https://www.who.int/news-room/fact-sheets/detail/suicide) (policy, nothing on
  what to say). What they changed: the direct question stays in the first reply; one question
  only; no lecture, shock or "it'll be fine"; and Themi never promises secrecy (both say never
  to), it only says what it does.
- `core/unsafe.py` (`services.unsafe`), in the core so no template or Modules switch leaves it
  out; the words are in `themi/unsafe_words.py`. The plain ones get the approved text at once,
  without the model (the prompt let the model write it): it can't be late, reworded or missing.
  Less plain ones come through the new tool `sounds_unsafe`, which sends the same text.
- The next four messages (within three hours) go to a small prompt of its own with no tools, not
  through the agent, whose guards would swap a warm reply for a question. An ordinary request
  goes the usual way. Said plainly again, the numbers are added if the model left them out; with
  no model, a second fixed text goes.
- `MessageKind.as_written`: the kind `safety` skips the PDA shield, which would reword "right
  now". `company` (row `neither`) goes at once.
- Not kept: the message is set aside in `message_log` ("aside"), left out of later turns, the
  journal, reports and, after ten minutes, the wall's talk sheet. That it happened is only in
  memory, so a restart ends the follow-up. Said in the family group, it's answered privately.
- In a child's chat nothing of this happens (KT4).
- The numbers are on Settings, Household, "If someone sounds unsafe".
- Michael approved the texts in `core/unsafe.py` 2026-12-20 (`REPLY_TEXT`,
  `OFFER_TEXT`, `STILL_TEXT`, `NUMBERS_TEXT`, `COMPANY_TEXT`, `TOLD_TEXT`, `NOT_TOLD_TEXT`). The
  eval cases (`unsafe-*`) haven't been run against a real model.

### BO4 · Burnout mode: the wall
Status: [x] 2026-12-20
Depends on: BO2
Read first: the audit's first pictures and "The wall at night"; the Wall Plan's "What the family
sees"; `wall_view.py` (`_person`, `_with_last_chance`, `_chore_note`, `last_call`), F96, F105,
F106.
- While someone's resting their column leaves out chores and to-dos other than a can't-slip one
  nobody has taken, and their routine. Under what's left (or alone): "The rest is kept." The
  summary is the part of the day, as for anyone: no icon, colour or word of its own. BO6b adds
  the short version of the routine.
- "View full day" still opens everything, unchanged, and ticks work there.
- Themi's note never names a held task of theirs. While anyone's resting it also leaves out
  either-of-you chores that can wait, and moves on to the next kind of note.
- Together shows can't-slip chores and today's, with "The rest is kept." when some are left out.
- The night's last call and the last chance leave out the resting person. A name isn't shown
  with nothing under it, and "Last call" goes when nobody has a step.
- Dragging a task onto the column still works: it's kept, and the line stays.
- The same on the phone's People page, landscape and four or more people; a school age child's
  column is untouched. The wall reads the mode through `keys.burnout`, and works without the
  module.
Energy: none written. The wall reads the person's own state and never shows it.
Tests: the column before and during; the rest line; the note; Together; the night, the last
chance; a dropped task; no module; no "burnout", "rest mode" or "quiet day" anywhere in the
page. Browser: portrait, landscape and phone. Scenario: on, a day, off.

Notes:
- `WallView.resting()` reads the mode through `keys.burnout`; the column's foot line is
  `WallColumn.rest` (`REST_KEPT`). Shown while they rest, whether or not much is left out.
- What stays in their column: what `Sorter.coverage` says nobody has, and their medicines (tasks),
  which are theirs to tick. A medicine that's a routine step isn't shown until BO6b's short
  version.
- Their own ticks aren't counted in the column's summary while they rest ("This evening", as for
  anyone with none yet).
- Together keeps today's and what can't slip; the strip for four or more people says the line when
  it's empty.
- The phone's People tab opens the short page (`?short=1`) with "View full day" under it.
- Themi's note passes over anything assigned to the person resting, even one that can't slip.
- An open wall draws itself again when the mode goes on or off (`day_mark`).
- Nothing to set up. "The rest is kept." is the text Michael approved.

### BO5 · Burnout mode: the partner's side
Status: [x] 2026-12-20
Depends on: BO2
Read first: the audit's "What Alex gets" and "If Alex says it's too much"; `burnout.py`
(`hand_over`, `_why_yours`), `outbox.bundlers`, `focus.py` (`partner_signal`).
- One message a day at most, in place of a nudge a task: "Two of <name>'s things can't slide this
  week:" with each and its day, then "The rest is on hold and can stay there." [I've got them]
  [That's too much]. One whose time is today still gets its own nudge at its time.
- At most two new things in a day, the soonest first (a constant). More than that waits for
  tomorrow unless it's due sooner; the message then says there's one more and when.
- [That's too much] offers a way out for each: a later date when it can move, the page where an
  extension or a renewal is done (web search, only when tapped), or [Tomorrow]. Themi never says
  an extension is allowed, only that there may be one.
- Following up: a handed-on task still open the day before it's due is said once, plainly. On its
  last workable day, open and turned down or unanswered, the person resting hears it once:
  "The water bill is due today and nobody could get to it. It's here if there's a moment." with
  [Pay it later]; then no more about it. Not done by its day: the partner's message says so.
- The partner's own optional chores don't change by themselves, but the first message says they
  can wait too.
- If the partner turns burnout mode on as well, what they held is worked out again (BO2's
  "covered") and neither is told it's handled.
Energy: the partner's message is a new kind, `burnout_partner`, row `capacity_half` (the
partner's own), held by "tasks", breaks, cooking, a body double, "burnout" and a trip. A tap on
"That's too much" is the partner's own overwhelm: `services.energy`, as "Too much today" is.
Tests: one message for several; the two a day; due today; each way out; the day before; the last
workable day (a Friday for one due on Sunday); once only; done by either; both resting. Scenario:
a week with three things, one turned down.

Notes:
- `burnout_partner.py` (`Carrying`), tables `burnout_carried` and `burnout_partner_days`. The
  first message goes as the mode goes on; after that, one a day from 09:00.
- A task handed on has no nudge of its own unless it has a time. One due today that turns up after
  the day's message gets its own nudge.
- Given back by hand, or turned down, it isn't handed on or brought up again, and it no longer
  counts as "covered".
- [Move] is offered for what isn't a bill, a medical or legal matter or marked important; a week
  later. The search is made from the title only, without numbers or addresses.
- Two kinds, not one: the last workable day is `burnout_slip` (row `neither`), as burnout mode
  holds `burnout_partner`. It goes from 14:00, never on the day the mode started with nobody to
  hand to (it was just said).
- Michael approved (2026-12-20): the texts at the top of `burnout_partner.py`.

### BO6a · Burnout mode: the plan made on a good day
Status: [x] 2026-12-20
Depends on: BO2
Read first: the audit's "A plan made on a good day"; `accounts/setting.py`, the module page
(MP8 to MP14), `burnout.keep_check_in`.
- "When I'm running on empty", a part of the module's page for each member, theirs alone to
  change: what still comes to me, what goes to my partner, the short version, everything else.
  Settings are `setting(...)` fields; the lists are the module's own table and page part.
- Themi fills in a first guess from their medicines, repeating chores, routines and check-ins (the
  `habits.burnout` ones show here too, one source). Every line can be moved, changed or removed.
- `burnout.sort` (BO2) reads the plan first, then the rules. Who can be told about a medicine is a
  line here, with BO1's default shown in words.
- In chat: "when I'm burnt out, the cat stuff goes to Michael" changes the plan (a tool, with its
  eval case).
- Offered once, on a steady day and never in burnout mode, on a break or sick: "There's a page for
  what happens when you're running on empty. Themi's made a first guess." It isn't offered again.
- The partner sees only the "goes to my partner" part.
Energy: the offer is a new kind, `burnout_plan`, row `neither`, held by breaks, cooking, a body
double, "burnout" and a trip. It reads the person's own band for a good moment. No score or band
is shown. No new switch.
Tests: the first guess; the plan outranks the rules; what the partner can see; the offer once and
when not; the tool. Scenario: a plan made, then the mode on.

Notes:
- `burnout_plan.py` (`Plan`), tables `burnout_plan` and `burnout_plans` (0004), the page
  `/running-on-empty` on More, tool `plan_burnout` with its eval case (not run on a real model).
- A line is words, not a link to a task: it fits any chore, routine or step whose title has them
  ("the cat stuff" is the litter too), so it still holds when a chore is made again. The one with
  the most to say wins, then the newest.
- The first guess is made once: at the offer, when the page is opened, or when the mode first goes
  on. From repeating chores and routine steps: pets, children, bills to the partner; basics to the
  short version. The rest is left to the rules. Taken off stays off.
- `me` for an ordinary chore: its nudge comes as "Whenever it's handy: ..." (kind `burnout_kept`,
  row `capacity`, which the prompt didn't list), and it stays in their column on the wall.
- A repeating chore carried by the partner: the first round is in the day's message, later ones
  nudge as any chore's do (BO5 left them silent).
- Who hears about a medicine is a setting (`medicine_told`), on Settings and the page. The page
  saves it by itself: the Settings form reads what's missing as turned off.
- The offer waits until someone's been here two weeks, 10:00 to 18:00.
- Michael approved (2026-12-20): `OFFER_TEXT`, `KEPT_TEXT` and the page's words.

### BO6b · Burnout mode: short versions, and routine steps handed on
Status: [x] 2026-12-20
Depends on: BO4, BO5, BO6a
Read first: the audit's groups ("Smaller is enough") and first pictures; `routines.py`,
`meals.py` (the nudge and its offers).
- A routine's short version: the steps the plan keeps. In burnout mode the wall shows those under
  "<Routine>, the short version", and routine messages stay held.
- Steps the plan gives the partner (the lunches) show in the partner's routine for that part of
  the day, on the wall and the night's last call, with nothing saying whose they were. A tick
  counts for the day. They go back when it ends.
- Chores with a short version ("one load, unfolded") show that wording to whoever has them.
- Meals: the nudge's offers are the easiest there are (leftovers, freezer, takeout within the
  budget), one or two, as a statement.
Energy: none new. A step done by the partner is the partner's `done`, as any.
Tests: the short column; a handed-on step in the partner's routine, ticked, back again; a partner
with no such routine gets it as a chore for the day; the meal offers. Scenario: an evening as the
audit's picture.

Notes:
- `burnout_routines.py` (`Steps`), table `burnout_steps` (0005). It works through
  `Routines.today_items` (`shown_as`), so the wall, the night's last call, the evening check, chat
  and the guided page agree. The resting person's whole day (a tap away) still has every step.
- The heading is "Evening, the short version". No line in the plan means left out; a medicine
  step always stays. The first guess (BO6a) now runs when the mode starts, so everyone has one.
- A step handed on goes to the partner's routine of the same name, else the one going on when it
  starts, else it's a chore for that day (one a day; yesterday's open one goes).
- Added: the partner's first message names the steps ("In your day for now: Make the lunches."),
  and "That's too much" puts them back in the short version. With nobody to have it, it stays
  there too, so it isn't lost.
- A chore's short version is under its title on the wall and in its nudge ("A smaller version is
  fine: one load, unfolded.").
- Meals: in burnout mode the reminder makes no AI call: something in the fridge, takeout that fits
  the month, else the plan's words for dinner or "toast or cereal".
- Michael approved (2026-12-20): `STEPS_TEXT`, `STEPS_BACK_TEXT`, `SHORT_TEXT`, `SHORT_VERSION`, and the
  meal reminder's lines.

### BO7 · Burnout mode: letting go, and coming back
Status: [x] 2026-12-20
Depends on: BO5
Read first: the audit's "Coming back"; `burnout.end`, `outbox.release_held` and `take_back`
(VA2's welcome home), `tasks.py` (`MISSED`, `task_runs`), the morning message.
- Let go: while it's on, rounds of `let_go` chores that pass undone are skipped without a trace:
  not missed, not owed ("catch_up" too), not on the last chance. The next round starts fresh.
- `can_wait` tasks show no "since" or overdue date to anyone while it's on, and on coming back
  they have no due date (the old one is in the task's history).
- Ending: held nudges are taken back, not released. One line: "Burnout mode is off. Nothing piled
  up: the chores start fresh, and three things are still open whenever you'd like to see them."
  [Show me]. The count is real; with nothing open the last part goes.
- Easing back for two weeks: at most one task nudge a day in the first week and two in the second,
  the lightest first: "The mail's there if it suits today. It can stay put, too." [Done]
  [Not now]. No "Was due". Can't-slip things and their own reminders come as usual. The wall's
  column comes back the same way, with "The rest is kept." until then. "Give me everything back"
  ends the easing.
- What the partner holds comes back only as it fits: one due within the easing stays with the
  partner unless they say otherwise, and the partner's message says so.
- Going back into burnout mode during the easing is one word, with the first reply and nothing
  about last time.
Energy: easing back is not a state and changes no capacity read; nudges in it teach at half
weight (`capacity_half`), since few are sent. The rest is as EM2a has it.
Tests: each `missed` kind let go; dates; the ending line by count; the one and two a day; the
wall; "everything back"; back in again; what the partner keeps. Scenario: ten days on, three
weeks after, with no message saying "Was due".

Notes:
- `burnout_easing.py` (`Easing`), 0006 (`burnout_easing`, `burnout_eased`, `burnout_stays`,
  `burnout_dates`), kind `burnout_easing`, job `burnout.ease`, tool `everything_back` with its eval
  case (not run on a real model).
- `TaskBoard` has three new hooks: `let_go`, `fresh_from` (a chore's clocks start when its person
  is back) and `kept_back` (left out of a day's list).
- Every round of theirs that passes is let go, not only `let_go` ones: the ending says the chores
  start fresh. Not what can't slip, a medicine, a chore the plan leaves with them, or one of
  "either of you". It goes on through the easing.
- A one-off loses its date once it's past, not as the mode ends: one still ahead keeps it.
- On for less than a day is taken as a try: dates, nudges and tasks go back as they were, with no
  easing. "Nothing piled up" isn't said when something with a real date is past it.
- What's still held and wanted after (approvals, email, notes, expenses) is let go out as before;
  nudges are taken back.
- What's added after it ended comes as usual. Nothing is brought up on the day it ends; 10:00, and
  14:00 in the second week. A day's list shows only what's back so far.
- Routines stay in their short version for the first week. What the partner kept goes back after
  two weeks, or on "Give them back".
- A model's sorting answer (`burnout_sorted`) now holds after the mode ends, and next time.
- Michael approved (2026-12-20): the texts at the top of `burnout_easing.py`.

### BO8 · Burnout mode: a gentle hello after a few weeks
Status: [x] 2026-12-20
Depends on: BO2, BO5
Read first: the audit's "Checking in after a few weeks" and "Rest can become a task".
- To the person resting, once after three weeks, then monthly at most: "Just saying hello; no
  reply needed. What can't wait still has someone on it. If anything would make the days easier,
  this is a fine place to put it." [Something would help] [No more of these]. The middle sentence
  goes only when BO2's `covered` is true. It's sent without a sound when Telegram allows, at a
  good moment, and never the same day as another Themi message that wasn't asked for.
- It never asks how they are, whether they're better or when it ends. No answer means nothing: no
  second one, nothing recorded. [No more of these] ends them for good (a setting on the plan's
  page, on by default, turns them back on).
- [Something would help] says: "Anything at all, in any words." What they say goes through the
  agent as usual, with BO3's signal over it.
- To the partner after a month, once a month at most: "You've been carrying extra for about a
  month. How is it on your side? Some of it can be put down. If this goes on, a doctor or
  therapist can be a real help, for either of you." [It's fine] [It's a lot]. The last sentence is
  only in the first one. "It's a lot" goes to BO5's ways out, and says they can use burnout mode
  too. Nothing said here is passed to the person resting.
- The intervals are constants (Michael: first guesses).
Energy: two new kinds. `burnout_hello`, row `neither`, held by "everything" and breaks and not by
"burnout". `burnout_partner` (BO5) for the partner's; "It's a lot" is the partner's own overwhelm,
as in BO5. Not answering teaches nothing.
Tests: three weeks and the months; the middle sentence; no follow-up; turned off, in the plan and
by the button; not on a day with another message; the partner's, once with the doctor; ended and
started again begins the count afresh; no question mark to the person resting. Scenario: seven
weeks on, unanswered.

Notes:
- `burnout_hello.py` (`Hello`), 0007, job `burnout.hello`, the `burnout_hello` setting (on
  Settings and the plan's page). A `MessageKind` can now be `silent` (Telegram only).
- It goes from 11:00 to 18:00, when the outbox would send it at once and nothing unasked has gone
  that day. A medicine, a check-in or chore they kept, and their own reminders don't count; with
  any other message every day (a meal reminder), the hello never comes.
- "What can't wait still has someone on it." is said only when something can't wait and all of it
  has someone; with nothing due it's left out.
- The partner is asked only while they carry something. It's their one message from burnout mode
  that day. "It's a lot" also takes the routine steps off them (BO6b).
- Michael approved (2026-12-20): the texts at the top of `burnout_hello.py` and `YOU_TOO_TEXT`.
  Still his to say: the three intervals.

### BO9 · Burnout mode: "The rest is kept" as a resting space
Status: [x] 2026-12-22
Depends on: BO4
Read first: the mock's "Resting space" (its Tweaks › Rest note, the default); BO4's Notes;
`_columns.html`, `_view_person.html`, `wall.css` (`.wall-col-body`, `.wall-empty`).
- The line is no longer a loose `wall-empty` paragraph. It fills what's left of the column's
  body: a box with a soft dashed edge in the column's tone, an archive icon in a tint circle,
  and the words under it, centred. It lines up with the items' edges, and has room above it.
- With a full column it is a short box (never under the fold alone, never pushing the foot).
  The same on landscape, four or more people (Together's strip keeps its one line), compact
  heads, the phone's People page and the dark look. The words stay "The rest is kept.".
Energy: none. Nothing new is read or written.
Tests: the box's place and size in portrait, landscape and phone (browser), with an empty and a
full column; its words unchanged; still nothing about why.

Notes:
- `wall/_rest.html`, included by `_columns.html` and `_view_person.html`; its look is `.wall-rest`
  in `wall.css` (the box grows with `flex: 1 0 auto`, at least 6.5rem). Its edge is the column's
  `--ring`, its icon circle `--tint`.
- A full column scrolls as before, with the short box at its end; the foot never moves.
- Together's strip (four or more people) keeps its one line, as the prompt says.
- No new words: "The rest is kept." is unchanged.

### BO10 · Burnout mode: "Up for something?" on the wall
Status: [x] 2026-12-22
Depends on: BO9
Read first: the mock (Play it); BO4 and BO7's Notes; `Burnout.lightest` and `burnout_task`;
`wall_view.py` (`_person`), `_baby.html` and `baby_wall_pages.py` (a card that redraws its
column), `wall_desk.tick`.
- While someone's resting, the top of their column has a card, "Up for something?" with "Only
  if you'd like" under it and one button, [Show me one]. Nothing else on it says why.
- [Show me one]: the lightest thing they have that the column isn't already showing: open,
  theirs alone, not a medicine, not what can't slip, not handed on; a chore only when a round is
  due. Least effort first, then the soonest due, then the oldest. It shows as a wall item with
  its ring (no "since" or due date) and, under it, the short version their plan gives it, if
  any. [Something else] shows the next one; after the last it starts again at the first.
  [Not now] (top right) puts the card back as it was and leaves no trace.
- The ring ticks it, as any tick on the wall (`desk.tick`, the trust tiers). The card then says
  it's done, with [Undo], for an hour, and [Another, if you'd like] under it. After the hour
  it's as before. Undo unticks it and shows it again.
- Nothing to offer: no card. Easing back (BO7) or not resting: no card. What's offered is only
  today's: the next day the card starts fresh.
- The same card on the phone's People page (the short page). A tap on a frame answers with the
  columns; on the phone, with the short page.
- Burnout keeps what's offered (its own table, `burnout_offers`, owned through `burnout`); the
  wall reads it through `keys.burnout` and works without the module.
Energy: none new. A tick is the task's own `done`, as any. Show, Something else and Not now are
never read as energy, capacity or a declined task, and nothing about them goes to the partner.
Tests: the card's states (unit, with the order and the wrap); what is never offered; Not now
leaves no row; the tick, the hour, Undo; no card easing back or with nothing; the next day; no
module; no "burnout" on the page. Browser: the card in portrait and on the phone. Scenario: Erin
rests, asks for one, passes one by, ticks the next.

Notes:
- `burnout_offers.py` (`Offers`, `Offer`, at `Burnout.offers`), table `burnout_offers` (0008).
  The card's words travel on `Offer`, so the wall never imports the module. The wall's side is
  `WallView.offer` and `WallOffer` (on `WallColumn.offer` and the phone's `PersonView.offer`),
  `wall/_up_for.html`, `.wall-up-for` in `wall.css`, and `POST /wall/up-for` in
  `wall_task_pages.py` (`op` show, other, not_now, tick, undo; `part=person` on the phone).
- Differs from the mock's note: "Something else" goes to the next lightest, which can be
  heavier; after the last it starts again at the lightest. "Never heavier" would leave nothing
  to offer after the first.
- What can't slip and nobody has, and medicines, are already in the column (BO4), so they're
  never offered. A due chore round may be offered ("Clean the bathroom"): it's let go if it
  passes (BO7).
- A task ticked on the card shows only there (with Undo) for the hour, not struck through in
  the column as well.
- No new outbox kind, tool or setting: nothing to set up.
- Michael approved (2026-12-22): the texts at the top of `burnout_offers.py` ("Up for
  something?", "Only if you'd like", "Here it is", "Done", "Show me one", "Something else", "Not
  now", "Another, if you'd like").
