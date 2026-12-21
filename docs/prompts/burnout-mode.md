# Burnout mode: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| BO1 | Burnout mode: medicine stays with its person | Burnout mode | [x] |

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
