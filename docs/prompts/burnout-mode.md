# Burnout mode: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| BO1 | Burnout mode: medicine stays with its person | Burnout mode | [x] |
| BO2 | Burnout mode: dated things get an owner, and "handled" is true | Burnout mode | [x] |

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
- Setup: Michael approves the three texts and checks with Erin about telling the partner;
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
- Texts new here, for Michael's approval: the two other covered variants, "Burnout mode's on, so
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
