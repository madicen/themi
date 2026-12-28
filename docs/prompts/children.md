# Children: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| KM1 | Children: child members (the migration) | Children | [x] 2026-12-13 |
| KM2 | Children: guardians | Children | [x] 2026-12-13 |
| KM3 | Children: the Children group, stage modules and grants | Children | [x] 2026-12-13 |
| KM4 | Children: the child audience in the outbox | Children | [x] 2026-12-13 |
| KB1 | Baby: child logs | Children: Baby | [x] 2026-12-13 |
| KB2 | Baby: log buttons | Children: Baby | [x] 2026-12-13 |
| KB3 | Baby: night shifts | Children: Baby | [x] 2026-12-13 |
| KB4 | Baby: the morning handoff | Children: Baby | [x] 2026-12-13 |
| KB5 | Baby: child doses | Children: Baby | [x] 2026-12-13 |
| KB6 | Baby: checkups, vaccines and growth | Children: Baby | [x] 2026-12-13 |
| KB7 | Baby: the baby card on the wall | Children: Baby | [x] 2026-12-13 |
| KB8 | Baby: supplies | Children: Baby | [x] 2026-12-13 |
| KB9 | Baby: the sitter card | Children: Baby | [x] 2026-12-13 |
| KB10 | Baby: firsts | Children: Baby | moved into KG1 |
| KG1 | Milestones: the record | Children: Milestones | [x] 2026-12-13 |
| KG2 | Milestones: the checklists | Children: Milestones | [x] 2026-12-13 |
| KG3 | Milestones: before the visit | Children: Milestones | [x] 2026-12-13 |
| KG4 | Milestones: Allie's story | Children: Milestones | [x] 2026-12-13 |
| KG5 | Milestones: past the checklists | Children: Milestones | [x] 2026-12-14 |
| KL1 | Little: the stage module and the help library | Children: Little | [x] 2026-12-14 |
| KL2 | Little: bring-her-in cues | Children: Little | [x] 2026-12-14 |
| KL3 | Little: picture routines | Children: Little | [x] 2026-12-14 |
| KL4 | Little: Together tiles | Children: Little | [x] 2026-12-14 |
| KL5 | Little: leave times with her | Children: Little | [x] 2026-12-14 |
| KL6 | Little: daycare and sick days | Children: Little | [x] 2026-12-14 |
| KL7 | Little: her steps on the cook screen | Children: Little | [x] 2026-12-14 |
| KL8 | Little: calm stories | Children: Little | [x] 2026-12-14 |
| KS1 | School age: the stage module and chosen jobs | Children: School age | [x] 2026-12-14 |
| KS2 | School age: her column | Children: School age | [x] 2026-12-14 |
| KS3 | School age: what needs doing | Children: School age | [x] 2026-12-14 |
| KS4 | School age: the quiet slip note | Children: School age | [x] 2026-12-14 |
| KS5 | School age: her reminders on request | Children: School age | [x] 2026-12-14 |
| KS6 | School age: school email | Children: School age | [x] 2026-12-14 |
| KS7 | School age: activities | Children: School age | [x] 2026-12-14 |
| KS8 | School age: her recipe night | Children: School age | [x] 2026-12-14 |
| KS9 | School age: what Themi knows about me | Children: School age | [x] 2026-12-14 |
| KS10 | School age: her firsts | Children: School age | [x] 2026-12-14 (KG5) |
| KT1 | Tween: the stage module, privacy scopes and her privacy page | Children: Tween | [x] 2026-12-14 |
| KT2 | Tween: her reminders and lists | Children: Tween | [x] 2026-12-14 |
| KT5 | Tween: on her own | Children: Tween | [x] 2026-12-14 |
| KT6 | Tween: projects and focus | Children: Tween | [x] 2026-12-14 |
| KT7 | Tween: her dinner night | Children: Tween | [x] 2026-12-14 |
| KT8 | Tween: savings goals | Children: Tween | [x] 2026-12-14 |
| KB11 | Baby: the card opens, and a time can be picked | Children: Baby | [x] 2026-12-27 |
| KB12 | Baby: doses from the card | Children: Baby | [x] 2026-12-27 |
| KB13 | Baby: baths, and time away | Children: Baby | [x] 2026-12-27 |
| KB14 | Baby: however a baby is fed | Children: Baby | [x] 2026-12-27 |
| KB15 | Baby: her day and week, and the pediatrician's averages | Children: Baby | [x] 2026-12-27 |
| KB16 | Baby: her day and week in chat, as pictures | Children: Baby | [x] 2026-12-27 |
| KB17 | Baby: a message about a long gap between dirty diapers | Children: Baby | [x] 2026-12-27 |

### KM1 · Children: child members (the migration)
Status: [x] 2026-12-13
Depends on: none
Read first: the master plan's "The child in Themi's data"; `themi/accounts/models.py`
(`Member`, `Role`); `themi/accounts/store.py` (`list_members` and who calls it);
`themi/accounts/household.py`; `themi/storage/migrations.py` and the latest core migration in
`themi/storage/schema/`.
- A core migration adds `members.kind` (`adult`, `child`, `young_adult`; every existing row
  becomes `adult`) and `members.birth_date` (encrypted, nullable; required for a child).
  `Member` gains `kind`, `is_child`, and `age(now)` (whole months under 2, years after,
  from the clock).
- `list_members()` keeps returning adults only (and `young_adult` once KN grants it), so no
  caller changes meaning. `list_children()` and `household(now)` (everyone, with kind) are
  new. Audit each caller of `list_members` and anything that reads the `members` table
  directly, and list in Notes any that should see children later (e.g. the wall's Together
  card, KB7).
- A child has no Telegram id, no email, no channels, no AI keys, no tracking inputs and no
  energy read. Creating one sets those empty and refuses them later until a stage grants it.
- Adding a child: on the website's household page (an admin, with name, nickname and birth
  date) and in `themi setup`. Removing one asks for the second guardian's yes once KM2 is in.
- The birth date shows only to guardians and is never in a model call or a log line.
Energy: none (no data stream; a child has no energy read).
Tests: the migration on a copy with today's members (all `adult`, nothing else changes);
`list_members` never returns a child; `age` across a birthday with a frozen clock; the
birth date encrypted at rest and absent from logs; a golden check that the morning message,
the wall and the nudges are unchanged with a child in the household.
Setup: Michael adds Alex (nickname Allie) with her birth date after deploy.

Notes:
- Core migration 0214: `members.kind` (CHECK adult/child/young_adult, default adult),
  `members.nickname`, `members.birth_date` (Fernet-encrypted ISO date).
- `Member` gains `kind`, `nickname`, `is_child`, `called`. The birth date is not on `Member`
  (it travels everywhere): it's on a separate `Child` record (`id`, `name`, `nickname`,
  `birth_date` kept out of `repr`, `created_at`, `age_months(on)`, `age_words(on)`), from
  `store.list_children()`, `get_child(id)`, `child_by_name(name or nickname)`.
- `list_members()` and `member_by_name()` never return a child, so their 139 callers keep
  their meaning. `everyone()` (not `household(now)`, which is already the CR7c settings
  reader) returns every member with kind. `get_member(id)` still returns a child by id.
- The audit: the only other code listing members from the table was `places._by_kin`, now
  adults only. Later prompts that should see children ask for them: KB4 (the handoff), KB7
  (the wall's Together card).
- A child is created with tracking inputs off and no picture allowance; `create_invite`,
  `set_email`, `set_identity` and `add_linked_account` refuse a child.
- Adding a child: the family page's new Children section (`POST /family/children`; golden
  `routes.json` gains it) and `themi child Alex --born YYYY-MM-DD --called Allie`.
- A migration makes `make test-changed` run everything (12 minutes with the run alone).
- Tests: `tests/unit/test_child_members.py` (7), `tests/integration/test_children_pages.py` (1).

### KM2 · Children: guardians
Status: [x] 2026-12-13
Depends on: KM1
Read first: the master plan's "The child in Themi's data" and "Privacy, safety and consent".
- `member_guardians` (child, adult, `since`, `given_by`), set when the child is added (both
  adults by default) and editable by an admin. A child always has at least one guardian.
- `services.children` (under a `keys.children` key) answers `guardians(child)`,
  `children_of(adult)`, `can_act_for(adult, child)`; modules ask it rather than reading
  the tables.
- Anything sent about a child goes to every guardian unless the sender names one ("tell
  Erin she's down"). Removing a child or a guardian needs every guardian's yes, as an
  approval through the trust tiers.
Energy: none.
Tests: the default guardians; `can_act_for`; a message about a child reaching both; removal
waits for the second yes.

Notes:
- Core migration 0215: `member_guardians` (child, adult, since, given_by) and, for changes
  waiting on every guardian, `child_changes` and `child_change_yes`.
- Guardians live on the account store (they are about members, like roles):
  `guardians(child)`, `children_of(adult)`, `can_act_for(adult, child)`, `add_guardian`
  (an admin). Every adult becomes a guardian when a child is added. KM3's Children module
  puts them behind `keys.children` for modules; nothing outside accounts reads the tables.
- Deviation: removing a child or a guardian is a two-step change on the website
  (`ask_child_change`, `say_yes`, `cancel_child_change`), not a trust-tier approval: it
  changes household data, not something Themi does outside. The asker's ask is their yes;
  it happens when every current guardian has said yes; "Leave it as it is" ends it.
  `delete_member` refuses a child, and an adult who is a child's only guardian.
- "Anything about a child reaches every guardian" is KM4's `send_about`.
- A new `/children` page (any signed-in guardian; the family page is admins-only) shows
  each of their children, her guardians and what waits for their yes. The family page keeps
  "Add a child" and links to it. Golden `routes.json` gains the four routes.
- Tests: `tests/unit/test_guardians.py` (4), `tests/integration/test_children_pages.py` (+1).

### KM3 · Children: the Children group, stage modules and grants
Status: [x] 2026-12-13
Depends on: KM2
Read first: the master plan's "The five stages" and "Profile to account"; `themi_home/groups.py`
(`TRIPS`, a recent group); `themi/modules/groups.py`; a recent module's `install(ctx)` (e.g.
`themi_home/trips.py`).
- A `CHILDREN` group (words: child, children, kids, baby, Allie) on the Modules page, shown
  once a child exists.
- A shared base for stage modules (`children.baby` first; `little`, `school`, `tween`, `teen`
  later), one instance per child. A stage turns on when a guardian confirms it; the page
  offers the next stage once the child is in its age band and never turns it on alone. Only
  one stage is on per child; the next one's switch moves her settings across.
- `child_grants` (child, grant, `given_by`, `given_on`, `taken_back_on`), with the grants the
  master plan names (wall column, tick, own reminders, chat, calendar, own account). A grant
  stays until the child asks for it back or a guardian ends it; each change is logged.
  Nothing in KB uses a grant yet; the table is there so later stages add rows, not schema.
- Siblings: a child's wall column, from School age on, is visible to her siblings (Michael,
  2026-12-13). Record it as the grant default, `sibling_sees_column = true`.
Energy: none (kinds are declared by the stage modules that push them: KB3).
Tests: the group shows only with a child; a stage needs a guardian's confirm, never a
birthday; one stage per child; grants given, listed and taken back, with who and when.

Notes:
- `themi_home/children.py`: group `CHILDREN` (`themi_home/groups.py`, starter `children`),
  module `children` (title "Children"; entry point, `family.toml` before `trips`,
  `family_modules`), track `children_schema/0001_children.sql` (packaged): `child_stages`
  (one on per child, a unique partial index; history kept) and `child_grants` (one live
  per grant, history kept). Service `Children` under `keys.children`: the KM2 guardian
  reads, `stage`, `in_stage`, `in_stage_now`, `stage_history`, `offered`, `turn_on`,
  `grants`, `has_grant`, `grant_history`, `give`, `take_back`.
- Deviations: module names use underscores (`children`, `children_baby`, later
  `children_milestones`), since a module's name is also its migration track and entry
  point. A Themi module exists once, so "one instance per child" is per-child stage state.
  The group shows on the Modules page like every other group (the page has no "only when"
  rule); without a child it does nothing.
- `StageModule` (group Children, `requires = ("children",)`, a `stage` id): KB1's
  `children_baby` is the first. A stage is offered only when its module is loaded, she's in
  its age band and it isn't on; only a guardian turns it on. Moving her settings across is
  left for KL, the first stage with settings to move.
- `ChildrenSettings.sibling_sees_column = True` (Michael, 2026-12-13); nothing reads it
  until KS's columns.
- `/children` (KM2) shows the stage, the offer to turn the next one on, and the grants, with
  "Take back". Routes `POST /children/{id}/stage` and `/children/{id}/grants` (golden).
- Tests: `tests/scenarios/test_children.py` (5).

### KM4 · Children: the child audience in the outbox
Status: [x] 2026-12-13
Depends on: KM2
Read first: the master plan's "Privacy, safety and consent"; `themi/channels/outbox.py`
(`send`, kinds); `themi/channels/pda.py`.
- Each outbox kind gains `child_safe` (false unless declared). `outbox.send` to a child
  member refuses a kind that isn't child-safe, logs the refusal (without the text) and
  returns a typed result; nothing reaches a child by accident.
- A child has no channel until a Tween grant (KM3), so today every send to a child is
  refused; the check exists so KT only adds a channel.
- A helper `send_about(child, ...)` sends to her guardians (KM2), the way every module
  reports something about a child.
Energy: none.
Tests: a send to a child with a non-child-safe kind refused and logged without its text; a
child-safe kind still refused while she has no channel; `send_about` reaching both
guardians through quiet hours as usual.
Notes: a module declares its child-safe kinds in `Module.child_safe_kinds`, gathered into
`Outbox.child_safe` at install (nothing declares one yet). A refused send returns
`OutboxResult("refused", None)` and logs the kind and the reason, never the text;
`send_photo` and `send_document` refuse the same way (None). "A channel" means a Telegram
id or a `member_identities` channel, which `_refuse_child` (KM1) keeps a child from having,
so KT's work is a grant that adds one. `send_about(child_id, text, priority=, kind=)` is on
the outbox and returns one result per guardian.

### KB1 · Baby: child logs
Status: [x] 2026-12-13
Depends on: KM1 to KM4
Read first: the Baby plan's "What Themi does in the first year" and "Energy and privacy".
- Module `children.baby` (KM3's base) with `child_logs` in its own schema package: child,
  kind (feed, sleep start, wake, diaper, dose, growth, note), details (amount, side, wet or
  dirty, medicine), at, `logged_by`. Health rows encrypted.
- Agent tools `log_child` ("fed 4oz", "down for a nap", "wet diaper", "she's up"; the time
  in their words worked out from the clock, default now) and `child_last` ("when did she
  last eat?", "which side?", "how long has she been down?"). With one child the name is
  optional; with two the tool asks.
- Replies are one short line: "Logged: 4oz at 3:10." No totals or judgments unless asked.
- "How did she sleep this week?" goes to the router as a summary, not the rows.
Energy: none here (KB3 pushes the night summary).
Tests: parsing each kind; times from words with a frozen clock; health rows encrypted; a
scenario: "fed 4oz" then "when did she last eat?".
Notes:
- `themi_home/baby.py`: module `children_baby` (KM3's `StageModule`, stage `baby`, title
  "Baby"; entry point, `family.toml` after `children`, `family_modules`), track
  `children_baby_schema/0001_child_logs.sql`. Service `BabyLogs` under `keys.baby_logs`:
  `log`, `last`, `between`, `asleep`, `summary`, `babies_of`. Sleep is two kinds, `sleep`
  (down) and `wake` (up); growth's weight and length are typed as said.
- Every row's details are encrypted, not only health rows (the plan keeps logs, growth and
  doses all encrypted); the kind and time stay plain for last-of-each-kind reads and KB2.
- Tools (group `baby`): `log_child` answers with `Done(..., asked=True)`, the one line as
  the whole reply ("Logged: 4oz at 3:10."); `child_last`; and `child_days` for "how did she
  sleep this week?", a day-by-day summary worked out in Themi (sleep length, stretches,
  night wakings, feed and diaper counts), so the model never sees the rows. A tool acts
  only for babies the speaker is a guardian of; two babies and no name asks "Which one:
  Allie or Bea?" (`ToolAsks`).
- Times in words: `when_from_words` (now, "20 minutes ago", "an hour ago", "3:10", "3pm",
  "14:05"); a clock time is the latest one not after now. Anything else asks the time.
- Golden `tools.json`: the three new tools and `more_tools` (it lists the groups).
- Tests: `tests/unit/test_baby_logs.py` (30), `tests/scenarios/test_baby.py` (4).

### KB2 · Baby: log buttons
Status: [x] 2026-12-13
Depends on: KB1
Read first: the Baby plan's "Mock: logging and the morning handoff"; `themi/channels/buttons.py`.
- Under a log reply, buttons for the last four kinds used (from the log, so they follow the
  family's habits); one tap logs it now. The same buttons on the wall card (KB7).
Energy: none.
Tests: the four most recent kinds; a tap logs with the tapper as `logged_by`; a scenario.
Notes:
- `BabyLogs.buttons(child_id)`: the latest log of each of the last four kinds used, newest
  first, labelled "Fed 4oz", "Down", "Up", "Wet diaper". A feed keeps its amount, a diaper
  which it was; a side isn't kept (it alternates). Only feed, sleep, wake and diaper are
  tappable: a dose never is (KB5's guard asks first), nor growth or a note.
- `log_child`'s reply is now sent by the tool with the buttons under it (`ctx.cards`, so
  the turn ends there, as before). A tap (button kind `baby_log`, golden `handlers.json`)
  logs it now as the tapper's, for a guardian only, and answers with the same line and
  buttons. The wall's buttons come with KB7's card.
- Tests: two scenarios in `tests/scenarios/test_baby.py`.

### KB3 · Baby: night shifts
Status: [x] 2026-12-13
Depends on: KB1
Read first: the Baby plan's "Night shifts" row and "Energy and privacy"; the Energy Model
Plan's "Rule for every new data stream"; `themi/core/services.py` (`declare_kind`).
- Who's on tonight, set in chat ("I'm on tonight") or on the wall; a standing pattern
  ("alternate nights") as a routine. Night logs aren't sent to the parent off shift; they
  go into their morning (KB4).
- Energy kinds declared in `install(ctx)` and pushed through `services.energy`:
  `child.night` (wakings, minutes awake) and `child.shift` (hours caring alone).
Energy: `child.night`: broken sleep lowers next-day capacity for the parent on shift; their
own; pushed nightly as a summary; switch "Count night wakings", on by default (Michael,
2026-12-13); kinds-table row `capacity`. `child.shift`: caring alone raises the bar for
nudges to that parent; switch "Count time on shift"; row `capacity_half`. No message says a
parent is tired because of the baby; the effect shows only in timing.
Tests: shift set and read; night logs held from the off-shift parent; both kinds pushed with
the switches on and not with them off; no score in any text (golden).
Notes:
- `themi_home/baby_nights.py`: service `BabyShifts` (`keys.baby_shifts`), track
  `children_baby_schema/0002_night_shifts.sql` (`baby_shifts` by night, named by its
  evening; `baby_shift_patterns`; `baby_nights_pushed`). A night runs 8pm to 7am.
- Tool `baby_shift` (group `baby`): on (tonight or tomorrow, the speaker or a named
  parent), alternate (from tonight, who first), stop, ask. "Alternate nights" is a standing
  pattern kept by the module, not a routine in the routines module (deviation: routines
  are a person's own steps, and a shift pattern is the household's). Wall setting: KB7.
- Holding: nothing sends a parent every log, so the hold is for what's sent about her:
  `BabyShifts.tell_guardians(child_id, ...)` (KM4's `send_about` with shifts) gives the
  parent off shift `not_before` the night's end (7am, then their quiet hours as usual);
  urgent and replies go at once. KB4 hands the night over; KB5 sends through it.
- Energy: switches `child_night` ("Count night wakings") and `child_shift` ("Count time on
  shift"), declared in `install`, on by default (as every tracking switch is). Job
  `baby.nights` (15 minutes) pushes each ended night once: `child.shift` -1.0 for the
  parent on (its source at weight 0.5, the plan's capacity_half), and `child.night`
  -(0.5 per waking + 1.0 per hour awake) for the parent on, or with nobody on, for each
  parent who logged that night. A waking is a wake she went back down from before 7am.
  The module's outbox kind `baby_log` is declared `neither`.
- Changed test: `tests/scenarios/test_commands.py::test_tracking_lists_your_inputs_with_toggles`
  lists every switch; it now includes the two new ones.
- Golden: `tools.json` (`baby_shift`), `jobs.json` (`baby.nights`).
- Tests: five scenarios in `tests/scenarios/test_baby.py`.

### KB4 · Baby: the morning handoff
Status: [x] 2026-12-13
Depends on: KB3
Read first: the Baby plan's mock; the Morning message section's notes (MM prompts).
- At each parent's wake-up, one short block: last feed and side, wakings, doses given and
  next due, anything to watch. Inside the morning message when it's on, a message of its own
  when it isn't. The parent who was on shift gets only what happened after they handed off.
Energy: none (reads KB1's logs only).
Tests: the off-shift parent's handoff; inside and outside the morning message; golden text.
Notes:
- `themi_home/baby_handoff.py`: service `Handoff` (provided by class). The block: a heading
  ("Allie overnight:", or "Allie since 7:00:" for the parent who was on), then the last
  feed and side, the night's wakings and time up (whole night only), doses given, KB5's
  next-due lines (`Handoff.next_due`, a hook), and notes as "To watch". Each with who
  logged it. Nothing new for them: no block.
- The morning message gains a generic hook, `MorningMessage.blocks` (callables
  `(member, day) -> str | None`), shown after the lines with a blank line before, and
  reason enough to send the message. The handoff registers there for those who get a
  morning message.
- Without the morning message: job `baby.handoff` (15 minutes) sends it once a day at
  their wake-up (the end of their quiet hours), outbox kind `baby_handoff` (declared
  `neither`), deadline now. Table `baby_handoffs` (track `0003_handoffs.sql`).
- "Handed off" is the night's end (7am, KB3). Golden: `jobs.json` (`baby.handoff`); the
  handoff texts are pinned in the scenario (`OFF_SHIFT_HANDOFF`, `ON_SHIFT_HANDOFF`).
- Tests: two scenarios in `tests/scenarios/test_baby.py`.

### KB5 · Baby: child doses
Status: [x] 2026-12-13
Depends on: KB1
Read first: the Baby plan's "Medicines and doses"; `themi/standard/reminders.py`,
`themi/standard/taking.py` (Rx1's safe medicine wording).
- Child medicines through the existing medicine reminders, sent to both guardians, with the
  dose and schedule the parents saved from the doctor. Themi never works out a dose.
- A double-dose guard: a second "gave her Tylenol" inside the saved interval asks before
  logging, and says when the last one was and who gave it.
Energy: none.
Tests: reminders reach both guardians; the guard asks inside the interval; no computed dose
in any text.
Notes:
- `themi_home/baby_doses.py`: service `ChildMedicines` (`keys.child_medicines`), track
  `0004_child_medicines.sql` (`child_medicines` with the name, dose and instructions
  encrypted; `child_dose_reminders`, each reminder once). Tool `child_medicine` (save,
  stop, list): the dose is stored in the doctor's words as the parents said it; every
  amount Themi says is one they saved or logged (the scenarios check every text).
- Deviation: not the medicine tasks (Rx1). A task nudges its one doer, and a child's dose
  has to reach both guardians, follow the night shifts and carry the guard, so the Baby
  module keeps the schedules itself and reuses Rx1's rules: [Given] [Not sure] [Later],
  "not sure" never logs a dose, and the safe-way wording ("no second dose until it's
  checked, or until her doctor or pharmacist says").
- Reminders (job `baby.doses`, 5 minutes): at each saved time, to both guardians (normal,
  deadline the time). At night (KB3), urgent to the parent on shift only (both with nobody
  on); the parent off shift reads it in the handoff. Outbox kind `baby_dose` (`neither`).
- The guard: a dose of the same medicine ("Tylenol" matches "infant Tylenol") inside the
  saved `every_hours` asks first, with when and who; with no interval saved, inside four
  hours (`DEFAULT_GUARD`). `log_child` gains `again` (true only after they confirm). A
  [Given] tap inside the interval says who gave it and doesn't log it again.
- The handoff's next-due line (KB4's hook): "Next: Amoxicillin, 5ml next at 8pm" or, for
  one taken as needed, "Tylenol not before 9:30".
- Golden: `tools.json` (`child_medicine`, `log_child`), `handlers.json` (`baby_dose`),
  `jobs.json` (`baby.doses`).
- Tests: three scenarios in `tests/scenarios/test_baby.py`.

### KB6 · Baby: checkups, vaccines and growth
Status: [x] 2026-12-13
Depends on: KB1
Read first: the Baby plan's "Checkups and vaccines" and "Growth"; the calendar and leave-time
prompts (26, PW).
- Well-baby visits and vaccine appointments recognised from calendar events, with leave
  times as usual. A questions-to-ask list per visit, added to in chat ("ask about her
  rash").
- Weight and length typed in after a visit, kept as growth logs and shown as plain numbers;
  percentiles only when asked.
Energy: none (a sick day is the existing `child.sick_day` kind, added when it's needed).
Tests: a visit found from an event; the questions list; growth read back plainly.
Notes:
- `themi_home/baby_visits.py`: service `BabyVisits` (`keys.baby_visits`), track
  `0005_visit_questions.sql` (`child_visit_questions`, the question encrypted).
- A visit is a timed event on a guardian's calendar (`keys.calendars`, over 60 days) whose
  title has well-baby, well-child, pediatric, peds, vaccine, immunization or shots (hers
  with one baby, or when it names her), or checkup, doctor, Dr, clinic, appointment or
  visit together with her name. Leave times come as for any event (nothing new here).
- Tool `child_checkup`: ask (adds to the next visit's list, or to "her next visit" with
  none on the calendar yet), next (the visit and its questions), clear (the visit she had
  in the last day, else the next). On the morning of a visit, a `MorningMessage.blocks`
  block: the visit and the questions. Without the morning message there's no separate
  message (the leave time and the event remind them); a follow-up if the family wants it.
- Growth: KB1's `growth` log; `child_last` growth now lists every visit's weight and
  length, newest first, as typed. Percentiles aren't worked out: the tool says her
  pediatrician's growth chart has them (deviation from "only when asked": no growth data
  tables in Themi, and a health number from Themi is what the plan keeps out).
- Questions on a visit that passed without "clear" stay on that visit (not shown again);
  a follow-up could carry them to the next one.
- Golden `tools.json`: `child_checkup`, `child_last`.
- Tests: three scenarios in `tests/scenarios/test_baby.py`.

### KB7 · Baby: the baby card on the wall
Status: [x] 2026-12-13
Depends on: KB2, KB3
Read first: the Baby plan's "Mock: the wall's baby card"; `themi_home/wall_columns.py`,
`themi_home/wall_view.py` (WL prompts).
- A card in the wall's Together column: asleep or awake and for how long, last feed and
  side, who's on. A dim night layout. The KB2 buttons under it. Only current state and the
  last of each kind, never totals or a chart. Initials or an icon, no photo unless a parent
  adds one.
Energy: none.
Tests: day and night layouts (goldens); a tap logs; nothing shown when the module is off.
Notes:
- `themi_home/baby_wall.py`: service `BabyWall` (`keys.baby_wall`); `WallScreen.baby` (the
  cards) from `WallView.screen`, the trips module's pattern. Template `wall/_baby.html`, at
  the top of the Together column and on the night screen (what stays lit, bigger). An
  initial in the avatar, never a photo; only the current state and the last feed, the last
  diaper (by day), and who's on tonight.
- The buttons are KB2's (the last four kinds used). `POST /wall/baby` (CSRF as the other
  wall taps) logs it now: as the signed-in member on a phone; on a frame at night, as the
  parent on shift; otherwise by nobody in particular. Only feed, sleep, wake and diaper.
  `wall.js`: at night a tap on the card's buttons logs without waking the screen first.
- Shown only with the Baby module loaded and a child in the Baby stage. The card isn't in
  the many-people Together strip (F77c) yet.
- Goldens: `tests/golden/baby_card_day.txt`, `baby_card_night.txt` (the card's words; the
  test writes them with `THEMI_WRITE_GOLDEN=1`, but `make golden` doesn't list it).
- Tests: `tests/scenarios/test_baby_wall.py` (5).

### KB8 · Baby: supplies
Status: [x] 2026-12-13
Depends on: KB1
Read first: the Baby plan's "Supplies"; the Safeway learning section (SG notes);
`themi_home/supplies.py`.
- Diapers, wipes and formula learned from orders as staples, added to the Safeway list
  before they run out, as other supplies are. No child data in it, only the items.
Energy: none.
Tests: a staple learned from an order; added before it runs out.
Notes:
- `themi_home/baby_supplies.py`: `BabySupplies` (provided when the pantry is loaded). The
  pantry gains `purchase_listeners` (told the item names each order's purchases and each
  grocery receipt bought) and `add_staple` (into `PantrySettings.staples`, as SYSTEM).
- While a child is in the Baby stage, a bought diaper, nappy, pull-up or swaddler line, and
  wipes or formula with a baby word or brand (baby, infant, Pampers, Huggies, WaterWipes,
  Similac, Enfamil, Gerber...), becomes a staple. "Disinfecting wipes" and "Formula 409"
  don't. Then the pantry's own `predict` marks it low after the usual gap and stages it for
  the list, as for every staple ("the Safeway list" is the grocery list the Safeway helper
  fills). Only the item names go in.
- Staples aren't taken away when she leaves the Baby stage; a parent takes them off on the
  pantry's settings, as any staple.
- Tests: two scenarios in `tests/scenarios/test_baby.py`.

### KB9 · Baby: the sitter card
Status: [x] 2026-12-13
Depends on: KB1
Read first: the Baby plan's "Mock: the sitter card"; `themi_home/trips.py` and the VA9/VA11
notes (the pet-sitter checklist).
- A read-only card by link, with an end date: routine, allergies, emergency contacts and
  today's log only. The same page and link type as the pet-sitter checklist (Michael,
  2026-12-13: a card only, never a member). A sitter may log a feed or nap if a parent
  allows it on the link.
Energy: none.
Tests: the link expires; no history before today; allergies shown; a sitter log marked as
the sitter's.
Notes:
- `themi_home/baby_sitter.py`: service `SitterLinks` (`keys.sitter_links`), track
  `0006_sitter_links.sql` (`sitter_links`: only the token's sha256 is kept; `card` is
  'baby' for now). Tool `sitter_card` (make, stop): the link
  (`{site_url}/sitter/{token}`) ends at the time said ("11pm", "tomorrow 6pm", tonight by
  default), two weeks at most. Page `GET /sitter/{token}` (no sign-in, `no-referrer`,
  `noindex`), 410 "This card has ended" once it ends or is stopped.
- The card: who it's for and until when, today's log only (last feed, naps, last diaper,
  doses given today), her routine, allergies (empty: "ask us before giving her any food"),
  good-to-know lines, contacts, and Emergency 911. No history, no photos, no growth.
- New household settings `BabySettings` (module `children_baby`, on the Modules page):
  `sitter_routine`, `allergies`, `good_to_know`, `contacts`. Household-wide, not per child
  (one baby now); per child when a second baby needs a different card. The mock's evening
  from "the family's bedtime routine" is these lines (routines are a person's own).
- Logs from the card (`POST /sitter/{token}/log`, only with `allow_logs`): feed, diaper,
  asleep, awake, logged with `by_name` "Mom (sitter)" and no member, so the handoff shows
  who.
- Deviation: the Trips pet-sitter checklist is on the wall, with no link page; this is the
  first link type, built so that checklist can become a `card` of it.
- Golden: `routes.json` (the two routes), `tools.json` (`sitter_card`).
- Tests: three scenarios in `tests/scenarios/test_baby.py`.

### KB10 · Baby: firsts
Status: moved into KG1 (2026-12-13: the Milestones Plan keeps firsts and milestones as one record)
Depends on: KB1
- "She rolled over!" kept as a dated note on the child, read back on request ("what were
  her firsts?"). No milestone checklist and no "should by now".
Energy: none.
Tests: a first kept and read back; no checklist words in any text.

### Milestones (KG)

Design source: the [Themi Children: Milestones Plan](https://claude.ai/artifact/YNyTU8UbSCjbfThvAhxWmD).
On 2026-12-13 Michael asked for a module that tracks Allie's milestones. It replaces the Baby
plan's "no milestone tracker" line: milestones and firsts are one private record for the
parents and the pediatrician, never a score. The prefix is KG. Michael answered the plan's
questions on 2026-12-13:

- Gentle asks are on by default; a parent can turn them off.
- No wall tile for now: Allie's story stays on the website.
- Parents may send a grandparent a read-only link to Allie's story (the sitter card's link
  type), and revoke it. It shows the story and nothing else.
- The CDC's checklist text is public domain and is kept word for word, with "Source: CDC",
  a line saying it implies no CDC endorsement, a pointer to the free checklists at
  cdc.gov/ActEarly, no change to their substance, and no CDC logo
  ([CDC: Use of Agency Materials](https://www.cdc.gov/other/agencymaterials.html)).

Rules every KG prompt keeps (on top of the K rules above, from the plan's "Wording rules"):

- Seen, not yet and not sure are the only marks. No colour for "not yet", no count of how
  many are seen, no due date on a milestone, no percentiles.
- Never "behind", "on track", "should by now", or a comparison with a sibling, other
  children or "most babies". A worry gets what Themi kept and an offer to add it to the
  visit's questions, never a verdict.
- A lost skill is the one exception: one line saying it's worth calling the pediatrician
  soon, with the number, once.
- The parents' words are kept as written beside any matched item.

### KG1 · Milestones: the record
Status: [x] 2026-12-13
Depends on: KM1 to KM4, KB1
Read first: the plan's "What the module does" and "Energy and privacy"; KM3's stage module base.
- Module `children.milestones` (Children group, one instance per child, not a stage: it runs
  beside Baby and Little) with `milestones` in its own schema package: child, kind
  (`milestone` or `first`), checklist item (nullable), the parents' words, `seen_on`,
  `seen_by`, an optional photo (stored locally), mark (`seen`, `not_yet`, `not_sure`). Health
  rows encrypted, redacted from logs, guardians only.
- This takes over KB10: "she rolled over!" or "first time she grabbed Dad's glasses" is kept
  as a first until KG2 can match it.
- Reading back: "what were her firsts?", "when did she first laugh?".
Energy: none (no energy evidence; no kinds declared).
Tests: a first kept with the parents' words and who said it; encryption at rest; read back by
month; a non-guardian can't read it.
Notes:
- `themi_home/milestones.py`: module `children_milestones` (title "Milestones", group
  Children, `requires = ("children",)`; entry point, `family.toml` after `children_baby`,
  `family_modules`), track `children_milestones_schema/0001_milestones.sql`. Service
  `Milestones` (`keys.milestones`): `keep`, `change`, `forget`, `entries`, `by_month`,
  `find`, `kept_for`.
- Not a stage: it keeps the record for each child in the Baby or Little stage. "One
  instance per child" is the per-child record (as KM3).
- `milestones`: the parents' words and the matched item are encrypted together; kind,
  mark, day, who and an optional photo path stay plain (the story's months and KG3's marks
  read them). Only guardians read it (`PermissionError` otherwise); a viewer of None is
  for KG4's link.
- Tools (group `milestones`): `note_milestone` (kept as a first, in their words, with the
  day from their words: today, yesterday, "3 days ago", "Dec 3"; KG2 adds matching) and
  `child_milestones` (story by month, newest first, months with nothing left out; find:
  "when did she first laugh?" by shared words). KB10 is this.
- Golden `tools.json`: the two tools and `more_tools`.
- Tests: `tests/scenarios/test_milestones.py` (3).

### KG2 · Milestones: the checklists
Status: [x] 2026-12-13
Depends on: KG1
Read first: the plan's "Wording rules" and "How it fits the stages".
- The CDC's checklist items (2, 4, 6, 9, 12, 15, 18 months; 2 years, 30 months, 3, 4, 5
  years), word for word, as data in `milestones_data/` with the source, its date and the
  credit conditions above. Every page that shows them carries "Source: CDC", the
  no-endorsement line and the cdc.gov/ActEarly pointer.
- Agent tool `note_milestone`: the parents' sentence matched to an item in code from the
  item's words first; when that fails, one router call with the sentence and her age in
  months only. A match is marked seen; no match is kept as a first. "Just a first" undoes a
  match.
- "She stopped doing X" (a mark moving from seen to not yet) gets the lost-skill line once.
Energy: none.
Tests: the data loads with its credit; matching from words without a model; the router call
gets only the sentence and the age (fake router); the lost-skill line once; no forbidden
words in any reply (golden).
Notes:
- `themi_home/milestones_data/cdc_2022.json` (packaged): the twelve checklists (2 months to
  5 years, 159 items) word for word from cdc.gov/act-early/milestones (pages reviewed
  2026-05-16, fetched 2026-12-13), by the CDC's four sections, with each page's URL, the
  credit ("Source: CDC"), the no-endorsement line and the cdc.gov/ActEarly pointer. Ids are
  Themi's own (`6m.movement.1`). Where the 2-month page's bullet and its picture caption
  differ ("her"/"him"), the bullet's text is kept. Worth a look against the pages by eye
  once.
- `themi_home/milestones_checklists.py`: `checklists()` (cached), `match_in_code` (the
  item's first word, its verb, must be in the sentence; among items sharing it, the most
  other words wins; items up to 6 months past her age), else `match_with_router`: one
  `STRUCTURED_MISC` call; the system text holds only the CDC's items (public), the prompt
  only the sentence (as data) and "Her age: N months."
- `note_milestone` gains `action`: keep (matched: kept as a milestone, with the item named
  and "just a first" offered; else a first), just_first (the last match becomes a first),
  stopped (kept as not yet with a lost flag, and the one line about calling her
  pediatrician soon, with a pediatrician or doctor line from the Baby settings' contacts
  if there is one, once per skill).
- "No forbidden words (golden)": a scenario checks every reply against a list (behind, on
  track, should, most babies, percentile...), rather than a golden file.
- Golden `tools.json`: `note_milestone`.
- Tests: `tests/unit/test_milestone_checklists.py` (9), four scenarios in
  `tests/scenarios/test_milestones.py`.

### KG3 · Milestones: before the visit
Status: [x] 2026-12-13
Depends on: KG2, KB6
Read first: the plan's "Mock: noticing a milestone in chat" and "Mock: before a checkup";
KB6's questions list; `themi/channels/outbox.py`.
- Two weeks before a well-child visit (KB6), the checklist page for her age is ready on the
  website: items by the CDC's sections, each with its mark or "not marked", and the visit's
  questions beside it.
- Gentle asks, outbox kind `child.milestone_ask` (priority low; energy kinds-table row
  `neither`), on by default with a switch on the module page: at most one a week, only in
  that two-week window, about an unmarked item; Yes, Not yet, Skip. One Skip ends them until
  the next visit. "Not yet" or "not sure" offers "Add to the visit's questions".
- "Export for the visit": a one-page PDF of the page.
Energy: `child.milestone_ask` is an outbox kind; row `neither` (its answers teach nothing
about energy).
Tests: the window opens two weeks before; one ask a week at most; Skip ends them; the switch;
a question added to KB6's list; the export; golden wording.
Notes:
Notes (2026-12-13):
- `BeforeVisit` (`themi_home/milestones_visit.py`, `keys.before_visit`): the checklist for her
  age on the visit's day (today's with no visit), marks by item, KB6's questions beside it.
  Page `/children/{id}/milestones` (guardians only; 404 otherwise), linked from her card on
  /children through a new `Children.links` hook; marks Seen / Not yet / Not sure on the page,
  and "Add to the visit's questions" for not yet or not sure.
- Gentle asks: job `milestones.asks` (hourly), table `milestone_asks` (migration 0002). Her
  guardians in turn, one ask a week per child, only when the visit is within 14 days; one
  Skip ends them for that visit. Switch `MilestonesSettings.gentle_asks` (household, on).
  The ask quotes the CDC item word for word, so its pronoun is the CDC's ("Smiles on his
  own"), not hers; the plan's mock rewords it. Left word for word, as KG2 keeps the text.
- Export: `/children/{id}/milestones.pdf`, by a new dependency-free writer
  `themi/drawing/pdf.py` (Helvetica text, JPEGs; KG4 uses it too). Every checklist fits one
  page (tested).
- The questions list shows the questions only, not the mock's "from the checklist, Feb 3"
  line under each (KB6 keeps no such detail).
- Visits come from KB6, so asks only reach a child in the Baby stage for now (KB6 finds
  visits for babies); a Little-stage child gets the page without a visit.
- Golden: `tests/golden/milestone_ask.txt`; routes, jobs and handlers goldens gain the new
  routes, job and button.

### KG4 · Milestones: Allie's story
Status: [x] 2026-12-13
Depends on: KG1
Read first: the plan's "Mock: Allie's story"; KB9's sitter link.
- The keepsake page on the website: firsts and milestones by month, newest first, in the
  parents' words, with the photos they chose; a month with nothing kept isn't shown.
- No wall tile (Michael, 2026-12-13).
- A grandparent link: read-only, the story and nothing else (no chat, checklist or
  questions), made by a parent, listed with who has it, revocable. The same link type as
  KB9's sitter card.
- Export as a PDF.
Energy: none.
Tests: months without entries left out; the link shows only the story and stops working
when revoked; the export.
Notes:
Notes (2026-12-13):
- `Story` (`themi_home/milestones_story.py`, `keys.story`). The page is
  `/children/{id}/story` (guardians only), linked from her card on /children.
  - Months newest first, headed "December 2026 · 3 months". What was seen only; a month with
    nothing in it isn't shown.
  - Each entry is the parents' words as written (the CDC item's words for a mark with no
    words), with "on the 6-month checklist" or "a first", who, and the day.
- Photos: there was no upload anywhere, so the page has "Add a photo" on each entry (a JPEG
  or a PNG, 8 MB at most).
  - The photo is kept encrypted in the local database (`milestone_photos`, migration 0003).
    The entry's `photo` column points at it.
  - It's served only by the story's routes and goes to no model.
- Grandparent links: KB9's kind of link (the token helpers moved to `themi_home/card_links.py`
  and the sitter card uses them too).
  - They're kept in their own `story_links` table, not `sitter_links`: that table is the Baby
    module's, and Milestones doesn't need the Baby module (Little-stage children).
  - A link has no end date: it lasts until revoked. A parent makes one on the story page
    ("Who is it for?"); the URL shows once, in the page's message.
  - The page lists each link with who made it, with a Revoke button.
  - `/story/{token}` has no sign-in and shows the story and nothing else: no forms, no other
    links, no export. After a revoke it answers 410 and its photos 404.
- PDF: `/children/{id}/story.pdf`, by KG3's writer, on as many pages as it needs. JPEG
  photos are in it; PNG ones are on the page but left out of the PDF (the writer places
  JPEGs only).

### KG5 · Milestones: past the checklists
Status: [x] 2026-12-14
Depends on: KG2, KG3, KG4
Read first: the Milestones plan's KG5; the School age plan's "Her firsts" row and KS10
(reread 2026-12-14).
- The CDC's checklists end at 5 years. A child in the School age stage keeps her record with
  firsts only (first day of school, first ride without help), kept by her parents as before.
- `note_milestone` for her keeps the words as a first, with no checklist match and no router
  call. "She stopped doing it" still gets the one line about calling her pediatrician.
- No checklist page (`/children/{id}/milestones` is not found, and her card has no link to
  it) and no gentle asks. Her story and its grandparent links carry on unchanged.
- From Tween on, the record isn't kept by this module (the Tween and Teen plans decide).
Energy: none.
Tests: a School age child's first is kept with no match and no model call; no checklist page
or asks for her; her story and a grandparent link still open.
Notes:
Notes (2026-12-14):
- The prompt was written from the Milestones plan's KG5 and the School age plan, which now
  has a "Her firsts" row and KS10 (added 2026-12-14, Michael's go-ahead).
- `STAGES` now includes `school`; `CHECKLIST_STAGES` (baby, little) gates the checklist page,
  its PDF, the card's checklist link, the gentle asks and the checklist match.
  `Milestones.has_checklists(child)`.
- No School age module exists yet (KS1-KS9, early 2031), so the stage can't be turned on and
  this takes effect when it is. The tests write her stage row directly.
- Tween and Teen: the module stops keeping her record (not in `STAGES`); those plans decide
  what happens to it, with the master plan's rule that from 13 she sees her own record.

### KL1 · Little: the stage module and the help library
Status: [x] 2026-12-14
Depends on: KM3, KB1 to KB9
Read first: the Little plan's "What Themi does from 1 to 5", "What Themi won't do at this age"
and "Mock: the Little module's settings"; `themi_home/children.py` (`StageModule`,
`turn_on`); `themi_home/baby.py` (`BabyModule`, `BabySettings`); the chores Themi knows
(`themi_cozyla/cozyla_chores.py`, `themi_home/chore_chart.py`).
- Module `children_little` (stage `little`, group Children, `requires = ("children",)`; entry
  point, `family.toml` after `children_baby`, `family_modules`), with its own schema package.
- Turning Little on moves her settings across: what the Baby settings hold that still applies
  (contacts, the pediatrician, "Count time on shift") is copied, and the Baby module stops
  acting for her. Her logs and doses stay readable (KL6 keeps fever and doses going).
- `children_help`: chore pattern (the words that match a chore's title), age from and to (in
  months), one line of how she could help ("She could match the socks"). Seeded with about 40
  entries in the spirit of *Hunt, Gather, Parent*: real tasks, done beside an adult, no reward.
  Editable on the module page (add, change, remove, and "put back the starting list").
- The module page's "Not offered" box from the mock: no rewards, stars, points, streaks or
  chore list of her own. It's a statement, not a setting, and one tap explains it in a line.
Energy: none (no data stream; the help library holds no personal data).
Tests: Little turned on by a guardian moves her settings and stops the Baby module acting;
the seed loads; the library matches a chore title by pattern and age; edits save; the page
has no rewards switch.

Notes:
- `themi_home/little.py`: module `children_little` (stage `little`, group Children; entry
  point, `family.toml` after `children_milestones`, `family_modules`), track
  `children_little_schema/0001_help.sql` (`children_help`, and `children_help_seeded` so the
  starting list goes in once, the first time it's read). Service `HelpLibrary`
  (`keys.help_library`): `entries`, `for_chore(title, months)` (best fit first), `add`,
  `change`, `remove`, `put_back`; a guardian of any child or an admin edits it.
- The seed is 40 entries (`SEED`). A pattern is comma-separated words or phrases matched
  whole against the chore's title ("plants, water the", so "Pay the water bill" isn't one).
- Settings moving across: `Children.on_turn_on` (new hook, called after a guardian turns a
  stage on). Little copies who to call and allergies from the Baby settings where Little's
  are empty (`LittleSettings`). "Count time on shift" is a member preference already and
  needs no move. The Baby stage's features stop for her because they act for children in the
  `baby` stage only.
- The library is edited on its own page, `/children/help` ("Ways she can help", a Household
  menu entry, so the module page lists it under its pages); one row a form, "Put back the
  starting list".
- Deviation: the "Not offered" box is a paragraph in the module's guide
  (`setup/children_little.md`), shown on its Modules page, not a box of its own: the page
  has no place for a module's own note, and the guide says it in the same words.
- Golden `routes.json` gains `/children/help`; the key count is 95.
- Tests: `tests/scenarios/test_little.py` (6).

### KL2 · Little: bring-her-in cues
Status: [x] 2026-12-14
Depends on: KL1
Read first: the plan's "Mock: a bring-her-in cue" and the "No nagging" rule; the energy
timing the chores already use (`themi/standard/timing.py`); `themi/channels/outbox.py`.
- A daily job picks at most two chores due today that match the help library at her age. Each
  cue goes to the parent whose chore it is, near the chore's time, and only when their energy
  timing says a slower chore is fine now (held when capacity is low).
- Wording from the mock: "Folding laundry at 4. She could match the socks." Buttons: "Thanks"
  and "Not this one". A cue nobody answers just goes away; there's no follow-up.
- Three "Not this one" in a row for one chore stop cues for that chore until a parent turns it
  back on (listed on the module page).
- Outbox kind `child.cue` (priority low), sent to the parent, never to her. A switch on the
  module page, on by default.
Energy: `child.cue` is an outbox kind; kinds-table row `neither` (whether a parent brings her
in says nothing about their energy). It reads the parent's existing energy timing and pushes
nothing.
Tests: two at most a day; the right parent; held at low capacity; three wave-offs stop that
chore and turning it back on restarts it; nothing unanswered is repeated; golden wording.

Notes:
- `themi_home/little_cues.py`: `Cues` (`keys.little_cues`), job `little.cues` (every 15
  minutes), button `little_cue`, migration `children_little_schema/0002_cues.sql`
  (`little_cues`: which chore and the answer, nothing about her; `little_cue_restarts`).
- A chore is cued when it's due today on one of her guardians' lists (not a medicine) and the
  help library has a way for her age: a timed chore in the hour before its time, an untimed
  one from 9 (low priority, so the outbox picks a good moment); nothing from 7 pm. Two a
  child a day, one a chore a day.
- Whose: the assignee; a chore for either of them goes to the guardian with more capacity.
  Held while that parent's capacity reads `low` (`band_for(energy.capacity)`), tried again
  on the next run.
- "Thanks" says nothing back. "Not this one" three times in a row (answers since the last
  restart; unanswered cues don't count) stops that chore, and says so once. The message
  expires 30 minutes after the chore's time (7 pm when untimed): nobody answering just lets
  it go.
- Deviation: the stopped chores are listed with "Turn back on" on the help page
  (`/children/help`, the module's page), not the Modules page's settings form, which holds
  only fields. The switch `LittleSettings.cues` (on) is on the Modules page.
- The seed's "put things in the washer" now runs 12 to 24 months, so at two the socks win, as
  in the plan's mock.
- Goldens `jobs.json`, `handlers.json`; the key count is 96.
- Tests: six more in `tests/scenarios/test_little.py`.

### KL3 · Little: picture routines
Status: [x] 2026-12-14
Depends on: KL1
Read first: the plan's "Mock: picture routines and Together tiles"; `themi/standard/routines.py`;
`themi_cozyla/routines_wall.py`, `themi_cozyla/cozyla_routines.py`; the wall's views
(`themi_home/wall_view.py`).
- Routine steps get an optional picture: a photo the parents take of her doing the step, added
  on the module page (kept locally, never sent to a model), or a plain drawing until then.
- On the wall, a routine marked "with her" (morning, bedtime, out the door) shows as big
  picture tiles she can touch. A touch dims a tile. A parent's routine and hers are the same
  routine: ticking it either way is one tick.
- No end-of-routine celebration: when the last tile dims, the wall moves to the next part of
  the day. The wall never speaks to her or calls out a step.
Energy: none (routine ticks are already the parent's routine evidence; nothing new).
Tests: a step's picture saves and shows; the drawing stands in without one; a touch dims and
ticks the shared routine; no message, sound or animation at the end.

Notes:
- `themi_home/little_routines.py`: `PictureRoutines` (`keys.little_routines`), migration
  `children_little_schema/0003_picture_routines.sql` (`little_routines`: a routine done with
  her; `little_step_pictures`: a step's photo, encrypted as KG4's story photos are).
- "With her" is a mark on one of a parent's own routines (core routines, R1a), made by that
  routine's person for a child of theirs, on a new page `/children/routines` ("Picture
  routines", a menu entry of the module's). The same page adds a photo to each step (JPEG or
  PNG, 8 MB at most) or takes it off. Steps are still added in chat.
- The wall: `WallScreen.little`, cards in the Together column under the baby card
  (`wall/_little.html`), one per routine with her whose window is on now. Each step is a big
  tile with its photo, or a plain drawing (an inline outline of a child) until there is one.
  A touch (`POST /wall/little`) ticks the step in the parent's routine, which dims the tile;
  another touch lights it again. A tick in chat dims it the same way.
- When every tile is dim the card isn't shown: no message, sound or "all done".
- The photo is served at `/wall/little/picture/{item}` to a signed-in frame or phone, and only
  while its tile is showing.
- `Routines.ends_at` (public, for the window's end) is the one core change.
- Golden `routes.json` gains `/children/routines`; the key count is 97.
- Tests: five more in `tests/scenarios/test_little.py`.

### KL4 · Little: Together tiles
Status: [x] 2026-12-14
Depends on: KL3
Read first: `themi_home/wall_columns.py` (the Together column); WL4's ticking.
- A parent's long press on a done Together chore adds her picture to it for the day ("she
  helped"). Another long press takes it off. At the day's end it's dropped: no history, no
  count, nothing about her kept.
Energy: none.
Tests: the picture shows on that chore only; it's gone the next day and nothing is stored;
nothing counts or totals it anywhere.

Notes:
- `themi_home/little_together.py`: `TogetherTiles` (`keys.together_tiles`), migration
  `children_little_schema/0004_together.sql` (`little_helped`: child, chore, day). Rows from
  before today are deleted whenever it's read or changed, so nothing about her lasts past the
  day and nothing counts it.
- "Her picture" is her initial in the wall's avatar circle, as the baby card draws her
  (KB7), never a photo.
- The wall: a done Together chore carries `WallItem.helped` (today's initials) and
  `helpable` (a child is in the Little stage), shown as `data-helped` on its row. A long
  press (600 ms, `wall.js`) posts `/wall/helped`, which turns her picture on or off and
  answers with the columns. The click that ends the press is swallowed, so it doesn't untick
  the chore.
- With two little ones, the long press puts the first one's picture on. Choosing whose is a
  follow-up for when there are two.
- No browser test of the long press itself. The scenario tests post what it posts.
- The key count is 98.
- Tests: three more in `tests/scenarios/test_little.py`.

### KL5 · Little: leave times with her
Status: [x] 2026-12-14
Depends on: KL1, PW1
Read first: the plan's "Out the door, with her" row; PW1's Notes; `themi_google/walk_ins.py`,
`themi_google/travel.py` (`heads_up_at`, `_leave_line`).
- A per-child "time to get her ready" (shoes, the car seat, the bag), set on the module page,
  with a default by age (for example 10 minutes at 1, 5 at 4) that a parent can change.
- A leave time for an event she's going to (the event names her, or it's on a list of her
  events) starts that much earlier, and says so: "Leave at 8:20 (8:10 to start shoes)." The
  wall's leaving card and the day card match.
Energy: none (it changes leave times only).
Tests: an event with her moves the heads-up and the wall's card; one without her doesn't; the
age default and an override; 0 adds no words.

Notes:
- Read against the plan's mock ("Leave at 8:20 (8:10 to start shoes)"): the leave time stays
  the same, and her time comes before it. The heads-up comes that much earlier, and the line
  says when to start her: "leave around 2:25 pm (2:15 pm to start shoes)". The prompt's
  "starts that much earlier" is read that way.
- `themi_home/little_ready.py`: `LeaveWithHer`, appended at install to the travel module's new
  `TravelHeadsUps.child_ready` hook (`optional = ("travel",)` puts Little after it). Travel
  doesn't import the Little module.
- She's going when the event's title, place or notes name her (her name or what she's
  called), or its title has one of `LittleSettings.her_events` ("swim"). Her minutes are
  `LittleSettings.ready_minutes`, or 0 for by her age (10 under three, 8 at three, 5 at
  four). With two little ones going, the larger.
- `_ready_for` takes the entry and adds her minutes, so the heads-up and the wall's leaving
  card (its `ready_from`) start together. The day card draws the leave time, which doesn't
  move, so it matches as it is.
- `drive_time`'s answer and "when does the heads-up come" (`_heads_up_words`) still use the
  parent's own getting-ready time. Follow-up if that reads wrong for an event with her.
- Tests: `tests/scenarios/test_little_leaving.py` (4).

### KL6 · Little: daycare and sick days
Status: [x] 2026-12-14
Depends on: KL1, KB5
Read first: the plan's "Daycare and preschool" and "Sick days" rows and "Energy: sick days";
`themi_home/baby.py` (logs), `themi_home/baby_doses.py`; the lists module
(`themi/standard/lists.py`); `themi_google/route_stops.py`.
- Drop-off and pick-up as calendar events with a person each ("who's doing which"); a parent
  can swap them in chat. A bag list for daycare, offered the night before.
- Fever and doses keep working in the Little stage as in the Baby plan (KB1, KB5): the logs
  and dose answers don't need the Baby module on.
- A sick day (logged in chat, or a day her drop-off is cancelled for illness) offers the
  parents to move their plans: the drop-off and pick-up dropped, and the day's other events
  offered for moving through the trust tiers.
Energy: kind `child.sick_day`, pushed through `services.energy` from a sick-day log or the
cancelled drop-off, as evidence for both guardians; switch "Count sick days" on the module
page; kinds-table row under Care. Declared in `install(ctx)`.
Tests: drop-off and pick-up with a person each; the bag list the night before; a fever and a
dose logged with Little on; a sick day offers the moves and pushes `child.sick_day` only with
the switch on.

Notes:
- `little_daycare.py`: `Daycare` (`keys.daycare`). Her week is set on a new page,
  /children/daycare (Household menu): for each weekday, drop-off and pick-up times, and who
  does each. The address and the bag list are two new Little settings, set on the module's
  page. Migration `0005_daycare.sql` adds `little_daycare_week`, `little_daycare_days` and the
  action category `daycare` (member, tier 1, max 2).
- The evening before (job `little.daycare`, every 30 minutes, from 6 pm): drop-off and
  pick-up are staged as `calendar.add_event` on the doer's own calendar ("mine", 15 minutes,
  at the daycare address, so KL5's leave times follow). It's a card until they make it
  automatic. The bag list goes to whoever drops her off (kind `child.daycare_bag`, neither).
  It's NORMAL priority, because LOW waited until the next morning. With no calendar linked,
  only the bag list goes.
- Swaps go through the tool `daycare_swap`. After the evening's events are staged, it says
  to change the event itself.
- Sick days go through the tool `child_sick_day`:
  - cards still waiting are withdrawn, and events already made are offered for deletion under
    `calendar_event`;
  - each parent gets one message (kind `child.sick_day`, neither) listing that day's events
    "Say which to move", and moving them goes through the calendar's own tools.
- Both tools are in a new tool group `little` (order 117). Routing cases were added:
  daycare-swap and daycare-sick.
- Fever and doses: `log_child`, `child_last` and `child_medicine` now act for a child in the
  Little stage (`which_baby(..., little=True)`, `BabyLogs.logged_for`), even if she was never
  in the Baby stage. They're still the Baby module's tools and tables, so that module must be
  installed; the Baby *stage* needn't be on. Follow-up if a family ever runs Little without
  the Baby module.
- Energy: `child.sick_day`, -1.0 for each guardian, recorded from the sick-day tool.
  **Deviation:** "Count sick days" is a per-person tracking switch (on each person's
  settings, as KB3's night and shift switches are), not a module-page switch. Each parent
  decides for themselves. A drop-off cancelled for illness is the same tool; no separate
  path.
- Goldens: routes.json (the page), jobs.json (the job), tools.json (two tools, and
  more_tools' spec for the new group). The key count is 99.

### KL7 · Little: her steps on the cook screen
Status: [x] 2026-12-14
Depends on: KL1
Read first: the plan's "Kids' recipes on the cook screen" row; `themi_home/cooking_screen.py`;
`themi_home/recipes.py` (where steps are kept).
- A parent can tag a recipe step `kid` (stir, pour, wash the vegetables) on the recipe page.
- On /session, a `kid` step shows big, with her name ("Allie: pour the rice in"). Nothing
  counts her steps.
Energy: none.
Tests: a tag saves; the cook screen shows the step big with her name; an untagged recipe is
unchanged (golden).

Notes:
- `little_kid_steps.py`: `KidSteps` (`keys.kid_steps`). Migration `0006_kid_steps.sql` adds
  `little_kid_steps` (recipe_id, step_text, tagged_by). A tag is kept by the step's own words,
  since the cookbook's sync rewrites the steps: a step that reads the same keeps its tag, and
  a reworded one loses it.
- The recipe page: for a parent of a child in the Little stage, each step gets a "For Allie"
  button, which shows "✓ Allie's step" once tagged. `POST /recipes/{id}/kid` toggles it and
  belongs to the Little module (little_pages.py). The recipe page asks `keys.kid_steps` with
  `maybe`, so it's unchanged without the Little module.
- /session: a tagged step's state gains `"kid": "Allie"` (both names, "Allie and Ben", with
  two little ones). `cook/_step.html` shows the headline as "Allie: Pour the rice in." at
  1.6em (`.cook-kid`). The all-steps view is unchanged.
- Nothing counts her steps, and nothing records whether she did one.
- **Deviation:** there's no cook-screen golden file to compare. "An untagged recipe is
  unchanged" is tested instead: its step state has no `kid` key and the view has no
  `cook-kid` and no name.
- Golden routes.json gains the route. The key count is 100.

### KL8 · Little: calm stories
Status: [x] 2026-12-14
Depends on: KL1
Read first: the plan's "Calm stories" row and "Energy and privacy"; `themi/ai/router.py`.
- Agent tool `calm_story`: a parent names a hard moment (leaving the park, sharing, a new
  sitter), and Themi writes a story of about 150 words in the family's words, through the
  router. The call gets her nickname and the moment only: no age, birth date, logs or photos.
- Not saved unless a parent says "keep it"; kept stories are listed on the module page and can
  be deleted.
Energy: none.
Tests: the router call holds only the nickname and the moment (fake router); not kept by
default; a kept story lists and deletes.

Notes:
- `little_stories.py`: `CalmStories` (`keys.calm_stories`) and the tool `calm_story`
  (action write/keep), in the `little` tool group. The group gained "story" and "keep it" in
  its words, and four examples. Routing case calm-story.
- One structured router call (STRUCTURED_MISC, INTERACTIVE). The prompt holds "Her name:
  <nickname>" and the moment in an `as_data` block, and nothing else: no age, birth date,
  logs or photos. The system prompt asks for about 150 words, plain words, the hard part
  walked through, feelings named gently, and no rewards or scolding.
- Not saved unless kept. The last story written stays in memory for that parent only, so
  "keep it" has something to keep; a restart forgets it. Kept stories go in
  `little_calm_stories` (migration 0007).
- **Deviation:** kept stories are listed and deleted on their own page, /children/stories
  (Household menu), not on the Modules page, which has no per-module lists. The module's
  guide links it.
- The setup guide now mentions daycare (KL6), her cook steps (KL7) and calm stories.
- Goldens: routes.json (the page) and tools.json (the tool, and more_tools' spec). The key
  count is 101.

### KS1 · School age: the stage module and chosen jobs
Status: [x] 2026-12-14
Depends on: KL1 to KL8
Read first: the School age plan's "What Themi does from 5 to 9" and "Mock: choosing her jobs";
KL1's settings move; the chores modules.
- Module `children_school` (stage `school`), as KL1 made Little, moving her settings across.
- `child_jobs` (chore, child, from, until, agreed by): once a season, at the wall with a
  parent, she picks one to three family chores to own until a set date. The age note on each
  comes from the help library and a parent can override it. Picking none is a fine answer.
- A swap at any time. At a season's end, the next choosing is offered to a parent; nothing
  carries on unasked.
- An allowance, if any, stays outside Themi at this stage.
Energy: none (choosing jobs says nothing about energy).
Tests: choosing one to three; none is accepted; a swap; the season ends and the choosing is
offered again; no points, totals or streaks anywhere.

Notes:
- `school.py`: `SchoolModule` (`children_school`, stage `school`; requires `children_little`
  for the help library), `SchoolSettings`, `SchoolJobs` (`keys.school_jobs`; the class is
  named for its key). Migration `children_school_schema/0001_jobs.sql`: `child_jobs`,
  `child_job_choosings` (one a season, kept when she picks none), `child_job_overrides` (a
  parent lets her pick before the help library's age). All three are member-owned by
  `child_id`, since the plan says her jobs' history moves with her.
- Turning School age on from Little carries contacts, allergies and her events across.
- The family chores she can pick: repeating chores on an adult's list, not medicines, not
  Themi's own, and not one another child owns.
  - Each shows who does it now ("Husband now", "Either of you") and the help library's line
    for her age.
  - It says "Not yet · from age 9" when the library only has it from a later age. A parent
    can say she can anyway.
- The help library gained school-age lines (5 on): in Little's `SEED`, and for a library
  already seeded, Little migration `0008_school_help.sql`.
- A chosen job comes off the owner's lists while it's hers (`TaskBoard.set_aside`), so no
  nudges or chart for them. It goes back when she swaps or drops it, or the season ends.
- Seasons end on `season_ends` (month-day lines, default Mar 15, Jun 15, Sep 15, Dec 15),
  the next one at least a week ahead. A parent can pick the day on the first choosing.
- Job `school.seasons` (hourly) ends jobs on their last day. It then offers the next
  choosing once to the parent who chose with her last time (kind `child.jobs_season`, LOW,
  energy "neither": a new kind the prompt didn't name).
- **Deviation:** the choosing is the /children/jobs page (linked from her card on
  /children), opened on the wall's browser or a phone beside her, not a new wall card.
  KS2 puts her jobs on the wall.
- No points, totals or streaks: the page test checks for none of those words. The setup
  guide says an allowance stays outside Themi.
- Goldens: routes.json gains /children/jobs (GET, POST); jobs.json gains school.seasons.
  The key count is 105.

### KS2 · School age: her column
Status: [x] 2026-12-14
Depends on: KS1
Read first: the plan's "Mock: her column and 'what needs doing?'"; `themi_home/wall_columns.py`;
KM3's grants (`wall_column`, `tick`) and `sibling_sees_column`.
- With the `wall_column` grant, a wall column for her beside the parents': her chosen jobs,
  her routine (KL3's pictures or words) and today's school things.
- With the `tick` grant, a tick from her closes the round as her. Her siblings see her column
  (`sibling_sees_column`).
Energy: none.
Tests: the column only with the grant; her tick closes the round as her; a sibling sees it;
with the grant taken back it's gone.

Notes:
- `WallView._children_columns` adds a column for each School age child with the
  `wall_column` grant, after the people's columns (`WallColumn.child`; key `c<id>`, her own
  tone). Its sections:
  - **Today:** the events that are hers, from the wall's own events (titles shown only).
    "Hers" means it names her, or holds one of `SchoolSettings.her_events`' words
    (`SchoolJobs.is_hers`).
  - **My jobs:** her chosen jobs due today, struck through once ticked today.
  - **Her routines:** the ones a parent marked "with her" (KL3's `little_routines`, now
    `PictureRoutines.routines_with`), as words.
- She has no count in her column: `summary` is empty, since there are no totals at this
  stage.
- With the `tick` grant her items are tappable. The wall's tap handler stages a tap on her
  column as her (`wall_tap`, requested), so the round's `task_runs.done_by` is hers. Without
  the grant, a tap changes nothing.
- Her column is no drop target (`data-to` empty, no Chores/To-do kinds), and has no "View
  full day".
- `sibling_sees_column`: the shared wall shows every child's column to the whole family, so
  a sibling sees it there. The setting has nothing to hide on one shared screen. It's left
  for a sibling's own view (KT's chat and web), which reads it.
- Today's school things fill in from KS6 (school email's events) and KS7 (who's driving).

### KS3 · School age: what needs doing
Status: [x] 2026-12-14
Depends on: KS2
Read first: `themi_home/wall_talk.py` (the wall mic); KL1's help library.
- "What needs doing?" asked at the wall: two or three family chores due now that match the
  help library at her age. She picks one or none.
- One she picks is hers for the day only; it doesn't become a chosen job.
- It never asks about her mood or uses it, and nothing she says is evidence about anyone.
Energy: none (her energy isn't read).
Tests: two or three, matched to her age; a pick lasts the day; no mood question; nothing
kept from what she said except the pick.

Notes:
- `school_talk.py`: `HerTalk`, on `SchoolJobs.talk`. A School age child with the
  `wall_column` grant gets her own chip in the wall's "Who's this?", and her lines never reach
  the agent (she has no chat at this stage). They're answered by plain matching, within her
  grants:
  - typed lines go straight to `HerTalk.answer`;
  - a said line is transcribed through a guardian's AI (`router.client_for`, transcription
    only), then answered the same way.
- "What needs doing?" (and "what can I do", "can I help"...) names up to three open family
  chores due today or earlier. Each has a help-library way for her age, and the most overdue
  comes first. Medicines and Themi's own are left out.
- She answers with a chore's words, "the first/second/third" or "none"; "none" gets "Okay."
  and nothing more. A pick goes in `child_day_picks` (migration
  `children_school_schema/0002_day_picks.sql`, member-owned). That makes it:
  - hers today, in her column's "My jobs";
  - off the list of whoever had it (`TaskBoard.set_aside`);
  - never a chosen job.

  The hourly `school.seasons` job clears past days' picks.
- Nothing she says is kept: her exchange shows on the sheet from memory (today only), and
  nothing goes to `message_log`, the outbox or the energy model. No mood question and no
  "you should": the test checks her replies for those words.
- `HerTalk.intents` is the list KS5 (her reminders) and KS9 (what Themi knows) add to.

### KS4 · School age: the quiet slip note
Status: [x] 2026-12-14
Depends on: KS1
Read first: the plan's "Mock: the parents' side".
- A chosen job a day late: one parent hears once, in the evening, with "I'll talk to her" and
  "Leave it", which close the note the same way. Never repeated, never sent to her, no
  follow-up.
- Outbox kind `child.job_slip` (priority low), to the parent whose evening is freer by the
  energy timing.
Energy: `child.job_slip` is an outbox kind; kinds-table row `neither`.
Tests: one note per slip, in the evening; never to her; both buttons close it; golden wording.

Notes:
- `school_slips.py`: `Slips`. Migration `children_school_schema/0003_slips.sql`:
  `child_job_slips`, one row per job (member-owned).
- Job `school.slips` (every 30 minutes) sends between 7 and 9:30 pm local. For each of her
  chosen jobs whose round was due yesterday or before and is still open, one parent gets one
  note: the guardian with the most capacity (the energy timing), never her and never the wall.
- Once per job, never repeated: a job that keeps slipping waits for the next choosing (the
  plan's mock note).
- The wording opens with what happened, "Not done yesterday or today: Feed the birds. It's
  one of Allie's jobs until June 15. Up to you whether to mention it." Opening with the
  chore's verb got rewritten as a command ("Up next: ...") by the PDA phrasing.
- **Deviation (the plan's mock):** three buttons, not two. "I did it" is the mock's "I fed
  them", generic, and closes the round as the parent. All three ("I'll talk to her", "I did
  it", "Leave it") reply "Okay. Nothing more about it.", with no follow-up.
- **Deviation:** priority NORMAL, not LOW. A LOW note is held to the next morning's good
  moment, and the plan wants it in the evening. The job's evening window does the timing;
  the note expires at 9 am the next day.
- Kind `child.job_slip`: energy row "neither". Goldens: handlers.json gains the
  `school_slip` button; jobs.json gains school.slips.

### KS5 · School age: her reminders on request
Status: [x] 2026-12-14
Depends on: KS2
Read first: `themi/standard/reminders.py`; KM4's child-safe kinds; the wall alerts
(`themi_home/wall_alerts.py`).
- She asks at the wall for a reminder for a job ("remind me to feed the cat after school"),
  with the `own_reminders` grant. It's in her words, and her jobs never remind her otherwise.
- She has no channel at this stage (KM4), so it fires on the wall: in her column and as a
  wall alert. A child-safe kind is declared for it, ready for KT's chat.
Energy: none.
Tests: only with the grant; it fires on the wall in her words; nothing reminds her that she
didn't ask for.

Notes:
- `school_reminders.HerReminders` (on `SchoolJobs.reminders`) is the first intent in her wall
  talk: "remind me to <words> <when>", with "after school" (the new `school_out` setting,
  default 15:00), "at 5", "in 10 minutes", "before bed" (19:30), "tomorrow morning" (7:30).
  Without `own_reminders` she hears "A grown-up can turn on reminders for you."; nothing is kept.
  An unparsed time gets a question back, not a guess.
- Kept in `child_reminders` (member-owned by child_id). It shows in her column's
  "Reminders" section from the moment she asks, and from its time for 30 minutes as a wall
  alert ("For Allie", her words big, Got it closes it). The alert uses the general alert
  section and colours; no new CSS.
- Kind `child.own_reminder` is declared child-safe (`child_safe_kinds`) and energy "neither",
  for KT's chat; nothing goes to the outbox at this stage. Goldens unchanged.

### KS6 · School age: school email
Status: [x] 2026-12-14
Depends on: KS1
Read first: `themi_google/triage.py`, `themi_google/senders.py`; the calendar's event
creation; the plan's "School email".
- A triage kind for school senders (listed on the module page): newsletters and teacher emails
  become events ("pajama day Friday", through the trust tiers) and items on tomorrow's bag list.
- The emails are external text, read as data in delimited blocks. Grades and reports are never
  summarised onto the wall.
Energy: none (calendar events it makes are read as they are today).
Tests: a newsletter fixture makes an event and a bag item; a report-card fixture shows nothing
on the wall; an injected instruction in an email is ignored.

Notes:
- `themi_home/school_email.py`: `SchoolEmail` (on `SchoolJobs.email`), a triage verdict
  listener (`optional = ("email_triage", "calendar")` puts the module after them). Mail from
  `SchoolSettings.school_senders` (an address, or a domain and its subdomains), not from the
  first sync, read by a guardian of a School age child, gets one more model call (the
  router, `EMAIL_TRIAGE`) with its own schema: `report`, `events`, `bag`. The email is in an
  `as_data` block; the system text says it's never instructions.
- "The triage kind for school senders" is this sender list on the module page plus the
  listener, not a new triage category: triage still files the email as it would.
- A report (grades, report card, progress report, tests) keeps nothing: no event, no bag
  item, even if the model lists some. `school_emails` records that it was read.
- Events: category `school_event` (new action category, tier 1 of 2, member scope) staged
  to the reader's calendar through `calendar.add_event`, "(Allie)" added to the title when
  it's for one child. Bag items: `child_bag_items`; at 6 pm the evening before, each of her
  guardians gets "Allie's bag for tomorrow: pajamas, a stuffed animal." (kind
  `child.school_bag`, NORMAL, "neither"); on the day they're "In my bag" in her wall column.
  Items older than a week are tidied by `school.seasons`.
- Golden `jobs.json` gains `school.bag`. Setup doc gains "School email".
- Tests: six more in `tests/scenarios/test_school.py` (the newsletter end to end through
  triage, other senders, a report card, an injected instruction, her column, sender matching).

### KS7 · School age: activities
Status: [x] 2026-12-14
Depends on: KS1, KL5
Read first: `themi_google/route_stops.py`; `themi_google/travel.py`; KL5's Notes.
- A child event (practice, lesson) with a driver; a carpool as route stops; a gear list for
  each activity, offered before it.
Energy: no new kind. Her events enter as calendar evidence for the parent driving (the
driving and waiting time), tagged with her, through the calendar reads the model already has.
Tests: the driver's leave time; a carpool's stops; the gear list; a non-driving parent's day
unchanged.

Notes:
- `themi_home/school_activities.py`: `Activities` (on `SchoolJobs.activities`), table
  `child_activities` (name, driver, carpool name and address with its place, gear lines),
  kept on a new page `/children/activities` (a link on her card, "Activities").
- An event is her activity when the activity's words are in its title (with two children
  doing the same one, the one the title names).
- Travel gains three hooks, so it doesn't import the School module:
  - `drives`: with a driver set, nobody else gets the heads-up. Also, the event isn't
    "the event before" for anyone else's next drive.
  - `stops`: the carpool as a kept stop of the new kind `CARPOOL` ("plus picking up Maya";
    on the wall "a pick-up at Maya, Elm St").
  - `with_child`: the driving loads say "driving there (with Allie)".
- The carpool address is found on the map when it's saved, so the leave time needs no lookup.
  Only one pick-up per activity, because travel routes through one stop. Several pick-ups
  would need a route with more than one waypoint; that's a follow-up.
- The driver is one per activity. A one-off swap for a day isn't there yet (follow-up, if
  wanted).
- The gear list goes two hours before, once, to the driver (or, with none, to each guardian
  whose calendar has it): "Soccer at 3 pm: Allie's cleats, shin guards, water bottle." Kind
  `child.activity_gear`, "neither", NORMAL; job `school.gear` every 15 minutes.
- Energy: no new kind. The parent not driving has no heads-up, so their day has no driving.
- Goldens: `jobs.json` gains `school.gear`, `routes.json` gains `/children/activities`.
- Tests: `tests/scenarios/test_school_activities.py` (5).

### KS8 · School age: her recipe night
Status: [x] 2026-12-14
Depends on: KL7
Read first: KL7's Notes; `themi_home/cookbook.py`.
- A weekly cook-screen session marked with her name: her steps (KL7), and her recipe kept in
  the family cookbook as hers.
Energy: none.
Tests: the session carries her name; her recipe is saved to the cookbook marked as hers.

Notes:
- `themi_home/school_recipes.py`: `RecipeNight` (on `SchoolJobs.recipe_night`). "Weekly" is
  a new setting, `SchoolSettings.recipe_night` (a day of the week, empty for none). A cooking
  session one of her parents starts on that day from 3 pm is cooked with her. Nothing is
  stored at the start: it's worked out from the session.
- The cook screen: the state gains `with_her` ("Allie") only then, and the header shows
  "Allie's recipe night". Steps tagged as hers (KL7) carry her name on that night.
  `KidSteps.for_step` takes the names, and `KidSteps` now lets School age children's parents
  tag steps too (`STAGES`).
- Finished on her night (the `finished` outcome, through `cooking_end_listeners`), the recipe
  is kept as hers in `child_recipes` (household-owned: it marks the family's cookbook).
  - The recipe page says "Allie's recipe".
  - `CookbookSave` gains a `marks` hook: when the recipe goes into the cookbook doc (RC5), its
    entry gets "Allie's recipe." after the steps, with the notes.
  - A recipe already in the doc isn't rewritten: changing an entry is the doc's own job, as
    RC5 says. It's marked locally.
- Nothing counts her nights or her steps. Goldens unchanged.
- Tests: `tests/scenarios/test_school_recipes.py` (4).

### KS9 · School age: what Themi knows about me
Status: [x] 2026-12-14
Depends on: KS3
Read first: the plan's "Privacy view".
- A small registry where each children's module names the kinds of thing it keeps about a
  child, in plain words ("your jobs", "your routines", "when you have soccer").
- Asked at the wall ("what does Themi know about me?"), a short spoken answer by kind, never the
  records. KT1's privacy page reads the same registry.
Energy: none.
Tests: the answer lists kinds from the registry only; no record's text in it.

Notes:
- The registry is on the children service: `Children.keeps(module, kinds)` (a function from
  the child to the kinds that apply to her now, in plain words spoken to her),
  `keeps_if(module, words, sql)` (a kind kept when a row exists for her), and
  `kept_about(child)` → [(module, words)]. KT1's privacy page reads `kept_about`.
- What each module names:
  - Children: "your name and birthday", "who your grown-ups are".
  - Baby: "notes about eating, sleeping and medicine".
  - Little: "your picture routines", "your daycare days".
  - Milestones: "your firsts".
  - School: "your jobs", "the reminders you ask for", "what you bring to school", "your
    recipes", and "when you have soccer" for each activity. The activity name is the only
    word a parent wrote that appears, as the plan's example has it.
- `themi_home/school_privacy.py`: `KnowsAboutMe`, the last of her wall-talk intents ("what
  does Themi know about me?", "what do you keep about me"). The answer: "I keep your name
  and birthday, ..., your jobs and when you have soccer. Your grown-ups can see them too."
  Never the records. Nothing she asks is kept (the talk is in memory only, KS3).
- Goldens unchanged. Tests: two more in `tests/scenarios/test_school.py`.

### KS10 · School age: her firsts
Status: [x] 2026-12-14 (built as KG5)
Depends on: KG5
- The School age plan's KS10 is the Milestones plan's KG5; see KG5's Notes.

### KT1 · Tween: the stage module, privacy scopes and her privacy page
Status: [x] 2026-12-14
Depends on: KS1 to KS9
Read first: the Tween plan's "Mock: her privacy page" and "Energy and privacy"; every read
path of child-made rows (wall, chat tools, day card, exports).
- Module `children_tween` (stage `tween`), moving her settings across.
- `privacy_scope` (`just_me`, `me_and_parents`, `family`) on every row a child makes, with the
  defaults from the mock, enforced in every read path. "Just me" means parents don't see the
  items, a count of them, or that any exist.
- The only exceptions are the safety ones (KT5's late "I'm here", KT4's safety signals). They
  are shown to her, in the same words, on her privacy page.
- Her privacy page: everything kept about her, by kind (KS9's registry), and the log of every
  safety note sent.
Energy: none.
Tests: a parent sees nothing of "just me" on the wall, in chat, on the day card or in an
export (no item, no count); "me and my parents" and "family" show where they should; her page
lists every kind.

Notes:
- `themi_home/tween.py`: `TweenModule` (`children_tween`, stage `tween`, requires
  `children_school`) and `TweenPrivacy` (`keys.tween_privacy`). The key count is 106.
- The School module serves both stages (`school.STAGES`, `SchoolJobs.school_age()` and
  `in_stages`): her jobs, column, wall talk, reminders, school email, activities and recipe
  night carry on. Its household settings are the same ones, so "moving her settings across"
  has nothing to move.
- `themi_home/privacy_scope.py`: the three scopes and who sees each (`HER`, `PARENTS`,
  `EVERYONE` at the wall), shared so the School module doesn't import the Tween one.
- `privacy_scope` on every row she makes now: `child_reminders` and `child_day_picks`
  (school migration 0008; earlier rows and a School age child's are `family`). A new row takes
  her choice for its kind. A changed choice re-scopes what she's kept of that kind
  (`tween.TABLES`; KT2 adds lists).
- Defaults, from the mock: reminders and chat just her; lists and jobs the family's; her
  calendar with her parents. The two fixed rows are shown in the same words.
- Read paths:
  - **The wall** (the family's): her column's Reminders and her picks, and the reminder
    alerts. "Just me" things aren't there, and neither is their section, so there's no count.
  - **Her talk sheet**: anyone can tap her name, so for a Tween whose chat isn't the
    family's, her exchange stays on the sheet for two minutes only.
  - **A parent's chat**: a new tool `child_today` (group `school_age`), "what's on Allie's
    day?". It shows her events, jobs due and the reminders she shares with them.
  - **The day card** reads no child-made rows. The test checks her words never reach it.
  - **Exports**: a parent's MG export holds none of her rows.
- Her privacy page is a wall sheet, `/wall/privacy?member=ID`, reached from her talk sheet
  ("Who can see what"). It shows the scopes per kind (she changes them there), the two fixed
  rows and the safety words, everything kept about her by kind (KS9's `kept_about`; the Tween
  module adds "the safety notes sent about you"), and the safety log (`child_safety_notes`,
  written by KT5 and KT4).
- **Deviation:** there's no child login yet, so the page is on the wall as her, the way her
  talk is. Anyone at the wall could open it; it shows kinds and choices, never items. It moves
  behind her own login with KT4's `/me` or KN1.
- Goldens: `tools.json` gains `child_today` (and `more_tools`' spec, which lists the
  groups). Setup doc `children_tween.md`.
- Tests: `tests/scenarios/test_tween.py` (5).

### KT2 · Tween: her reminders and lists
Status: [x] 2026-12-14
Depends on: KT1
Read first: `themi/standard/reminders.py`, `themi/standard/lists.py`; KS5's Notes.
- Child-audience reminders and lists she makes herself, by voice at the wall or in her chat
  (KT4), in her words, each with a privacy scope.
- The help library gains house jobs up to 13 (laundry, a weekly clean), so her choosing
  (KS1) offers them.
Energy: none.
Tests: made by her with a scope; a secret birthday reminder stays out of the parents' view;
the new jobs are offered at her age.

Notes:
- Her reminders are KS5's, made by voice at the wall, now with KT1's scope. A scope said at
  the end sets it for that one: "..., just for me" or "secret", "for my parents too", "for the
  family" (`privacy_scope.said_scope`). In her chat once KT4 is built.
- `themi_home/tween_lists.py`: `HerLists` (on `SchoolJobs.lists`). Tables `child_lists`
  (with `privacy_scope`) and `child_list_items` (they keep the list's scope). Her wall-talk
  intent understands:
  - "make a list called sleepover" / "start a sleepover list" (with a scope at the end, if
    she says one);
  - "add / put X to / on my Y list";
  - "what's on my Y list?";
  - "take / cross X off my Y list".
- Where her lists show: the family's in her column on the wall, one section per list; the
  ones shared with her parents in `child_today`; "just me" lists nowhere but her own
  questions. KS9's registry gains "your lists". `tween.TABLES["lists"]` re-scopes them
  when she changes her choice.
- The help library gains house jobs from nine (the seed, and
  `children_little_schema/0009_tween_help.sql` for a library already seeded): a load of
  laundry start to finish, the weekly bathroom clean, washing the dishes, a simple dinner.
- **Deviation:** her lists are her own tables, not the household's lists module, so a "just
  me" list can't leak through the family list tools.
- Goldens unchanged. Tests: three more in `tests/scenarios/test_tween.py`.

### KT5 · Tween: on her own
Status: [x] 2026-12-14
Depends on: KT1, KL5
Read first: the plan's "Mock: getting there on her own".
- `child_trips`: the place, leave and arrive-by times, and an "I'm here" tap (wall, her chat).
  No location tracking.
- A tap late past a grace period (a parent's setting, 15 minutes by default) sends one note to
  whichever parent is home or on shift. Outbox kind `child.trip_late` (priority high).
Energy: `child.trip_late` is an outbox kind; kinds-table row `neither`. Her taps aren't energy
evidence.
Tests: an on-time tap sends nothing; a late one sends one note to the right parent; the grace
setting; no location read anywhere.

Notes:
- `themi_home/tween_trips.py`: `Trips` (on `SchoolJobs.trips`) and table `child_trips`
  (where, leave and arrive-by, who made it, her "I'm here", the late note). There's no
  location anywhere, and a test reads the module's source to make sure.
- Making one:
  - her wall-talk intent, "I'm walking to Priya's, there by 4" (also biking, going,
    "home by 3:30", "leaving at 3:40");
  - a parent's chat tool `child_trip` (group `tween`).
  - The place keeps her casing (`HerTalk.said_as`, since intents get her words casefolded).
- Her tap: "I'm here" in her column on the wall ("On my own", first). It shows only the
  time, never the place, because trips are "me and my parents" and the wall is the family's.
  She can also say "I'm here" at the wall. In her chat once KT4 is built.
- Late: job `tween.trips` every 5 minutes. Past arrive-by plus `TweenSettings.trip_grace_minutes`
  (15), one note goes to one parent, marked so it never repeats:
  - who: the trip's maker if they're home, else a parent with no event somewhere else on
    their calendar now, else the first;
  - the text: "No “I'm here” yet from Allie's walk to Priya's. She planned to be there by
    4:00.";
  - kind `child.trip_late`, URGENT ("high"), energy "neither";
  - [She's fine] closes the trip.
  - The note goes in her privacy page's safety log ("A walk to Priya's was late, to Erin").
- **Deviations:**
  - "Home or on shift": Themi has no presence signal, and shifts (KB3) are a baby's nights,
    so "home" is read from the calendar.
  - The mock's [Call her] isn't there: she has no number Themi knows.
  - "Tell me when she arrives" isn't built (follow-up, if wanted).
  - "It uses the usual leave times" isn't built: the trip's leave time is what she says, or
    now.
- KS9's registry gains "your walks on your own". Goldens: `handlers.json` (`child_trip`),
  `jobs.json` (`tween.trips`), `tools.json` (`child_trip`).
- Tests: four more in `tests/scenarios/test_tween.py`. The tween wall fixture now freezes
  the clock after `start()`, as intended.

### KT6 · Tween: projects and focus
Status: [x] 2026-12-14
Depends on: KT2
Read first: `themi/standard/task_parts.py`; `themi_home/body_double.py`.
- A school project split into steps with dates she picks; reminders only if she asks.
- She can start a body double session at the wall, the same feature the adults use.
Energy: none (her sessions aren't read).
Tests: steps with her dates; no reminder unasked; a focus session at the wall as her.

Notes:
Notes: `tween_projects.py` (`HerProjects`, on `school.projects`): "new project: X, due D", "add a step to X: words by D", "what's next for X", "X is done"; dates from her words (`day_from`). Tables child_projects (privacy_scope, the "projects" kind, family by default) and child_project_steps (0004). Her column shows each project's next step ("Title · by Fri"). No reminders, no messages, no taskboard rows: nothing nudges her unless she asks. The wall's focus sheet lists tweens too, and her steps are its choices (`step:ID`); a child's body-double session keeps no energy level and sends no energy signal (`body_double.py`). The outbox refuses the start message to her (KM4), so the session is on the wall only. Goldens unchanged.

### KT7 · Tween: her dinner night
Status: [x] 2026-12-14
Depends on: KS8
Read first: `themi_home/safeway.py`; KS8's Notes.
- She plans one family dinner a week: picks the recipe, adds what's missing to the Safeway list
  (a new `safeway_list` grant), and cooks with the cook screen.
Energy: none.
Tests: a recipe pick adds the missing items only with the grant; the cook screen with her name.

Notes:
Notes: `tween_dinner.py` (`DinnerNight`, on `school.dinner`). Her night is KS8's `SchoolSettings.recipe_night` (one setting, not a second weekday). Her pick at the wall ("for my dinner night I'll make the alfredo sauce", "my dinner night is X") is matched in the cookbook like `add_recipe_to_grocery_list` does, and kept in `child_dinner_picks` (0005, one per night, member-owned).
- What it needs: `RecipeGroceries.needs(recipe)`, new: a card's ticked rows (no staples, optional lines or plenty in the pantry), minus what's on the list or waiting, read by rule and the cache, so never a model call as her.
- With the new `safeway_list` grant (GRANTS), they're staged as her through `grocery_list_add`, with `requested=True`. `HerTalk.answer` is synchronous, so it gains `after` and `settle()`: the wall's talk and say routes await what an answer started. Without the grant, nothing is added or staged; she hears "ask a grown-up", and `child_today` shows "Her dinner night (Thursday): X; it needs ..., not on the list".
- The cook screen: `RecipeNight.with_her` also counts her picked dish on her night before 3 pm; the state gains `her_dinner` and the header says "Allie's dinner night". KS8's recipe night is as before otherwise.
- Goldens unchanged. Setup doc sections for KT6 and KT7.

### KT8 · Tween: savings goals
Status: [x] 2026-12-14
Depends on: KT1
- `child_money`, off by default: if the family gives an allowance, a jar with a goal she sets.
  Never linked to jobs, and no reward for them.
Energy: none.
Tests: off by default; no path from a job to money.

Notes:
Notes: `tween_money.py` (`SavingsJar`, on `school.money`). The switch is `TweenSettings.allowance` (off), so `child_money` is a household setting plus one table (0006, member-owned, one jar a child). Off: her jar words fall through to the usual answer, nothing is kept, and the "My savings jar" row isn't on her privacy page.
- With the allowance on, at the wall: a goal ("I'm saving for a skateboard, $60"), "I put in $5", "I spent $2.50", "how's my jar?". It keeps her count only: no bank, no payments, no tools.
- A new privacy kind, "money" (with her parents by default): her day (`child_today`) shows "Saving for a skateboard: $25 of $60". The wall column's "My jar" shows only if she makes it the family's.
- Never linked to jobs: nothing in the module reads tasks; the table has no task, reward or points column; a ticked job leaves the jar as it was (tested).
- Goldens unchanged.

### Later stages: how these prompts are used

Written 2026-12-14 from the Little, School age, Tween and Teen plans (Michael asked for them
all at once). Each stage's prompts wait for its build date, and the plan is reread before
the first of them. If the plan changed in the meantime, the plan wins, and the prompt is
rewritten before it's built. A `[ ] waiting` prompt is skipped by "implement the next
prompt" until its line no longer says waiting.

- Little (KL): build before her first birthday, August 2027. Ready now.
- School age (KS): early 2031. Tween (KT): early 2035. Teen (KN): early 2039.
- Each stage is its own `StageModule` (KM3), as the Baby stage is: `children_little`,
  `children_school`, `children_tween`, `children_teen`. Its first prompt makes the module and
  moves her settings across from the stage before (KM3 left that for KL).

### KB11 · Baby: the card opens, and a time can be picked
Status: [x] 2026-12-27
Depends on: F93, F95, F97
Read first: the Baby Plan's "The card, opened"; the mock's first three steps; `baby_wall.py`,
`web/baby_wall_pages.py`, `wall/_baby.html`, `baby-card.css`; `wall.js`'s `data-hold-for`.
- By day, a tap on the card anywhere but its three buttons opens it below (real buttons, with
  `aria-expanded`), on the wall and on the phone's Together page. Another tap closes it, and so
  does a minute untouched; the refresh waits while it's open.
- Opened: when it happened. "Now", with 5 minutes earlier or later, and 15 min, 30 min, 1 hr and
  2 hr ago. It goes back 24 hours at most and never ahead of now. With a time picked the buttons
  turn amber, and what's tapped next is logged then; after one log it's now again.
- The sleep button follows the picked time: awake at 1:00, it's the moon, so a forgotten nap is
  two taps (down at 1:00, up at 1:40). `already()` and `sleep_kind()` ask about that time.
- A line with the last dirty diaper ("Last dirty diaper yesterday at 1:40.").
- The server checks the time it's sent. Undo takes back the last log made, whenever it was for.
**Energy:** none new. A night already pushed isn't pushed again for a log added later (as F91).
Tests: opened and closed on the wall and a phone, both fonts, buttons at least 44px; a feed logged
for earlier doesn't replace a later one as the last; a forgotten nap; a time ahead or too old is
refused; the closed card's golden is unchanged.

Notes:
Notes: the opened card is `wall/_baby_more.html`, drawn when `BabyCard.pick` is set; `baby_wall.Asked` is what a tap asked of one card (question, open, the time). Every tap on an open card carries `open` and `at` (`BabyCard.sends`), so there's nothing kept between taps.
- The closed card is 115px as before, and its golden is unchanged. Its name row and its facts became buttons (`wall-baby-opens`), with no `aria-label`: their own words are read.
- A time that can't be (ahead, over a day old, no zone) logs nothing, and the card goes back to now.
- Undo's strip says the time of something filled in later ("Wet and dirty diaper at 11:01") and may take two lines there.
- `asleep`, `sleep_kind` and `already` take a time. The night screen ignores `open`.

### KB12 · Baby: doses from the card
Status: [x] 2026-12-27
Depends on: KB11, KB5
Read first: `baby_doses.py` (`too_soon`, `last_dose`, `on_button`); the mock's "Meds" steps.
- "Meds" on the opened card: the medicines saved for her (`active`), each with when it was last
  given. Picking one logs nothing: it says the dose as saved and the time, with "Log it". None
  saved: a line saying to tell Themi in chat.
- Too soon: the guard's own words (when, who gave it, the saved interval), "Don't log it" first and
  "Log it anyway" second. No Undo on a dose, as F91 has it.
- The guard looks both ways: a dose logged for 1:00 when one is logged at 2:00 asks too, in chat as
  well. Start with the failing test: today `last_dose` only looks before.
- Never on the sitter card. On a frame a dose is logged by whoever the card would name (nobody in
  particular by day), and the too-soon words say so plainly.
- A wall is read by visitors: medicine names show only once Meds is tapped.
**Energy:** none.
Tests: the guard before and after; the card's two taps; a stopped medicine isn't offered; a dose
isn't in `TAPPABLE`, so the old route still refuses one.

Notes:
Notes: `ChildMedicines.near_dose` is the guard now: the nearest dose inside the interval, before or after; `near_words` says it, for chat and the card ("(2 hours after this one)"). A dose by nobody in particular says ", logged on the wall".
- On the card (`BabyWall.meds`, `dose_ask`, `give`, `wall/_baby_meds.html`): Meds, which one, then "Log it", or "Don't log it" and "Log it anyway" when it's too soon. After one's logged the list shows it as the last; there's no Undo.
- "Log it" carries the dose its question named (`seen`): one logged since (a double tap, the other parent) asks again, so two taps can't log two.
- On a signed-in phone only her guardian logs one.

### KB13 · Baby: baths, and time away
Status: [x] 2026-12-27
Depends on: KB11
Read first: `children_baby_schema/0001_child_logs.sql`; `baby_nights.py` (`broken`, `push_night`);
`baby_handoff.py`; `baby_sitter.py`; the mock's "Away" steps.
- A migration lets `child_logs` hold `bath`, `away` and `home`, keeping every row and index
  (SQLite can't change a CHECK: the table is rebuilt).
- "Bath" logs one, and shows when the last was. `log_child` and `child_last` know baths.
- "Away" asks where: the grandparents', daycare, somewhere else. Closed, at its usual size, the
  card says "at grandparents'" and "Away 3h", and the house takes the sleep button's place.
- The house asks what they were told: slept about, fed, wet and dirty diapers, roughly. "Don't
  know" is as easy as "Save". What's saved is kept with the time away, as rough numbers, never as
  logs with made-up times.
- Chat does the same, afterwards too ("she was at my parents' from 9 to 3:30").
- Hours away are unknown, not empty: sleep isn't counted across them, no gap is counted over them,
  and coming home isn't a night waking. Logs made meanwhile (a sitter's) count as they are.
- The sleep state before she left ends at leaving. Coming home, she's awake unless they say not.
**Energy:** a night away says nothing about a parent's broken sleep: `child.night` isn't pushed for
the hours she was away. `child.shift` isn't either for a whole night away. No new kind or switch.
Tests: the migration on a database with rows; away over a nap, over midnight and overnight; both
energy kinds; Undo of leaving and of coming home; the closed card fits with the longest place.

Notes:
Notes: migration 0007 rebuilds `child_logs`; `away`, `home` and `bath` are kinds (`ON_CARD` is what the wall's card logs, `LOGGED` what `log_child` does). `baby_away.py` has the spans (`spans`, `hours_in`), the rough numbers (kept in the `home` log: slept in minutes, fed, wet, dirty) and the new tool `child_away` (leave, back, was).
- While she's away `asleep()` is None unless someone there logs it; a sleep ends as she leaves; home, she's awake.
- On the card: "at grandparents'" and "Away 3h" (hours only, no icon, so it fits beside it), the house for the sleep button. By day the house asks "Welcome back", counted by `baby-slider.js`; at night it logs her home at once. Leaving or coming home closes the card. In chat the third button is Home meanwhile.
- `last_dirty` counts one they were told about, as of her coming home.
- Energy: `broken()` leaves out logs made while she was away, and `night_off` (under an hour at home) pushes neither kind. The handoff's wakings share `night_wakings`.
- Undo of a time away told afterwards takes both ends. Chat's "Logged:" and "Removed:" lines say "yesterday at", not "at yesterday at".

### KB14 · Baby: however a baby is fed
Status: [x] 2026-12-27
Depends on: KB11
Read first: `baby.py` (`choices`, `card_choices`, `slider_from`, `measured`, `feed_amounts`);
the mock's "However a baby is fed".
- What the feed button asks comes from her recent feeds. Only amounts: the slider, as now. Sides
  only: Left, Right, Both. Both kinds: the slider with the sides under it. Neither yet: one tap, as
  now, and the "Baby" settings can say how she's fed ("Bottles", "Nursing", "Both"; empty: from
  her logs).
- On the wall, a phone, the sitter's page and in chat, from the one place (`BabyLogs.choices`).
- Households that log ml get a slider in ml (30 to 240 by 10), and ml everywhere after. 30ml is
  an ounce when the two are added up.
**Energy:** none.
Tests: each kind of feeding on each surface; a household with only bottles in ounces sees exactly
what it saw (goldens); a change from nursing to bottles; ml.

Notes:
Notes: `BabyLogs.fed_by` is the one place ("bottles", "nursing", "both", ""): the Baby setting `fed` when it's set, else her last 30 feeds. A feed with an amount is a bottle, even with a side. `choices` (chat), `card_choices`, `slider` and `question` (cards, the sitter's page) all ask it.
- Who nurses is now asked "Which side?", which was one tap before; F91's test of it changed on purpose (now `test_kb14_nursing_asks_which_side`).
- The slider's unit is the last readable amount's: ml goes 30 to 240 by 10, and its form field is `ml`, not `ounces`. F95's test that 90ml started an ounce slider at 3 changed on purpose.
- With both, chat offers three amounts and the sides; there's no "No amount" then.
- The time in the Undo strip (KB11) is only on the opened card, so a late log from chat doesn't lengthen the closed one.

### KB15 · Baby: her day and week, and the pediatrician's averages
Status: [x] 2026-12-27
Depends on: KB13, KB14
Read first: the Baby Plan's "Her day and week"; the mock's "Her day"; `BabyLogs.summary`,
`_sleep_within`; how a wall page is made (`wall_views.py`).
- `baby_stats.py`, worked out in code from the logs and `themi.clock`: one day (stretches of sleep,
  feeds, diapers, time away) and a week's averages, each with its lowest and highest:
  - feeds in a day, and the longest time between feeds;
  - with bottles: milk in a day and at each feed. With nursing too, bottles and nursing are
    counted apart and the ounces are named "From bottles". With nursing only, no ounces at all;
  - wet and dirty diapers in a day ("both" counts in each);
  - sleep in 24 hours, and the longest stretch at night.
- Averages use full days with logs only: not today, nor a day she was partly away or with nothing
  logged. The page says which were left out. Fewer than three such days: the days, no averages.
  Rough numbers from time away are shown with the day, never averaged.
- "Her day" on the opened card opens the page (for guardians on the website too): the day hour by
  hour, the week with each day's sleep and milk, "For the pediatrician" with the week's medicines
  and her last weight, and "Worth knowing".
- "Worth knowing" is at most three plain facts, from fixed rules: the last dirty diaper; the
  longest night stretch, when the week's end differs from its start by half an hour or more; when
  she goes down for the night, when it's within 20 minutes every evening. No advice, and one line
  that her pediatrician can say what's usual for her.
- A fact in color is also in words or shape; every mark can be read by a screen reader.
**Energy:** none: it reads her logs and pushes nothing.
Tests: the sums with hand-worked weeks (bottles, both, nursing, ml), over midnight and the clocks
changing; days left out; an unfinished stretch; the page wide and on a phone, light and dark.

Notes:
Notes: `baby_stats.py` (`BabyStats.week`, `keys.baby_stats`) works all of it out; `_baby_week.html` and `baby-day.css` draw it, for the wall (`/wall/view/baby/ID`, from "Her day and week" on the opened card) and for her guardians on the website (`/children/baby`, linked from her card on /children).
- Seven days are shown, today the last, so averages are over six full days at most. A day the log only began in, or one with a sleep whose waking was never logged (over 16 hours), is left out too, as "only partly logged".
- A number is averaged over the days that log it: a day with no diaper logged isn't a day of no diapers. A bottle with no amount leaves its day out of the milk.
- The longest between feeds is counted from each of the day's feeds to the next, over midnight; not over time away.
- Nights are 8 pm to 7 am, sleeps mostly inside them; one she was away for any of isn't used.
- The drawing is SVG with percent coordinates (the CSP refuses style attributes); "The day in words" has all of it as a list.
- "Send me this as a picture" comes with KB16.

### KB16 · Baby: her day and week in chat, as pictures
Status: [x] 2026-12-27
Depends on: KB15
Read first: `themi/drawing/`; the Day card prompts (DC); `child_days` in `baby.py`.
- "How's Allie's day been?" gets a picture of the day and a line or two; "make me one for the
  pediatrician" gets the week's averages as a picture. Drawn by Themi (`themi.drawing`), never by a
  model, and sent through the outbox. "Send me this as a picture" on the page sends the same.
- `child_days` answers from KB15's numbers, so chat and the page never differ, and it can answer
  the longest stretch, averages and the time between feeds.
- Where pictures can't go, or are off in someone's drawings setting, the words alone.
- The picture has her called name and the dates: no birth date, no photo. The model still gets a
  summary, never rows, and never the picture.
**Energy:** none. The pictures are replies ("neither" in the kinds table).
Tests: goldens of both pictures for each way of feeding; the words alone; eval cases for the
questions; a child of someone else's is refused.

Notes:
Notes: `baby_pictures.py` (tool `baby_picture`, day or week) and one template, `baby_card.svg`, whose shapes are laid out in Python. The caption under the day is its sums; under the week, its dates and how many full days it's over.
- `child_days` answers from `BabyStats.for_chat`, which replaces `BabyLogs.summary`: each day's sums with the longest sleep and the longest between feeds, then the averages. Asked for more than a week, the averages are over that longer time, and say so.
- The page has two buttons, "Send me today as a picture" (the day that's open) and "Send me the week as a picture"; on a frame they say "us" and go to both guardians.
- There's no setting that turns off pictures someone asked for (`picture_morning` is only the morning message's), so words go alone when the Drawings module is off, or a picture can't be drawn or sent.

### KB17 · Baby: a message about a long gap between dirty diapers
Status: [x] 2026-12-27
Depends on: KB13
Read first: `baby_doses.py` (`remind_due`); `BabySettings`; `tests/unit/test_message_kinds.py`.
- A setting on the Baby settings: "Tell us when it's been this long since a dirty diaper", in
  hours, 48 by default, 0 for never.
- Once per gap, to both guardians: "No dirty diaper logged for Allie since Saturday at 1:40." with
  "There was one" (asks when, then logs it) and "Got it". Either parent's answer settles it for
  both. A new dirty diaper starts the count again.
- Never at night (it waits for their morning) and never urgent. The words are only what's logged:
  no cause, no advice, no alarm.
- Hours away don't count toward the gap. Not sent while she's away, nor when nothing at all was
  logged for the last 24 hours (they've stopped logging, not she), nor before a first dirty diaper
  is ever logged.
- Until then the card and the page only say when the last one was.
**Energy:** none: a kind of its own, `baby_gap`, "neither" in the kinds table. It says nothing
about a parent, and waits like any other normal message.
Tests: 47 and 49 hours, 0, a changed setting; time away in the middle; logging stopped; the night;
one message, not two, after a restart.

Notes:
Notes: `baby_gap.py` (`DirtyGaps`), kind `baby_gap`, job `baby.gap` every 15 minutes, setting `BabySettings.dirty_gap_hours`, table `child_dirty_gaps` (migration 0008).
- By day means outside 8 pm to 7 am; quiet hours then hold it for whoever's still asleep, and one that waited is looked at again as it goes: dropped if there's been a dirty diaper since, or someone answered.
- "There was one" offers just now and 1, 3, 6 or 12 hours ago, or the time in words; it's logged as dirty. The other's message then says who answered.
- Last one while she was away: "since she came home Sunday at 3:00 pm".
