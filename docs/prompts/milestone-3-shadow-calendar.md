# Milestone 3: Shadow Calendar: finished prompts

The track's open prompts are in [BUILD_PROMPTS.md](../BUILD_PROMPTS.md).

| # | Prompt | Milestone | Status |
| --- | --- | --- | --- |
| 18 | Energy signals and capacity model | 3 Shadow Calendar | [x] |
| 19 | Good windows and outcome learning | 3 Shadow Calendar | [x] |
| 20 | Tasks, matching, habit reserve | 3 Shadow Calendar | [x] |

### 18 · Energy signals and capacity model
Status: [x] (2026-10-24)
Depends on: 09, 17
Read first: "Module behaviour" → B; "Testing" → Energy engine row.

Build:
- Migration for `energy_signals` and `energy_baseline` (member, hour of week, mean, n).
- Inputs, each honouring the member's tracking toggles:
    - explicit notes via `log_energy_note` (the AI extracts a drain/boost value from −3 to +3)
    - message timing and reply latency (passive)
    - a device-activity hook for Phase 2
- `themi.energy.model`:
    - capacity from 0 to 100 = hour-of-week baseline (with a sensible prior curve until there's
      data) + recent signals decaying with the member's recovery speed (half-life in hours)
    - a qualitative label for user-facing text ("seems like a low day", "steady", "good stretch")
- A lint test that fails if any user-facing template or prompt section contains a numeric score.
- The prompt builder now passes the real qualitative label.

Tests:
- Decay math against the recovery speed.
- Hypothesis: capacity always stays within 0–100 for arbitrary signal sequences.
- Toggles disable inputs.
- Labels map from ranges.
- No scores in output.

Done when: capacity is computed for both members and is visible only as words. Commit.

Notes:
- `themi.energy.model.EnergyModel(store)` is `services.energy` in `build_app`.
    - `capacity(member, at=)` is the number, for `themi.energy` only.
    - `label(member)` gives the words.
    - `baseline(member, at=)` and `signals(member, at=)`.
    - `record(member, source, value, note)` returns False if the input is switched off.
    - `observe_inbound(member)` and `observe_device_activity(member, value, note)`.
- Maths:
    - capacity = clamp(baseline + Σ value × 8 × 0.5^(age h / recovery_hours)).
    - Signals older than 72 h are ignored.
    - Baseline = n/(n+3) × learned mean + 3/(n+3) × prior, where the prior is `PRIOR_CURVE` by
      local hour.
    - Hour of week runs 0–167 from Monday 00:00 local.
- Reply latency is measured against the latest sent normal or low outbox message:
    - within 10 min: +0.5
    - within 2 h: 0 (recorded, so it isn't counted twice)
    - within 12 h: -0.5
    - later: nothing

  Notes look like `outbox:<id>`, one per message.
- Labels:

  | Capacity | Label |
  | --- | --- |
  | under 25 | "running low today, it seems" |
  | 25 to 45 | "seems like a low stretch" |
  | 45 to 65 | "steady" |
  | 65 to 80 | "seems to have some energy" |
  | 80 and up | "seems to be in a good stretch" |
  | every input off | "no read (they've turned energy tracking off)" |
- Structural guards in `test_architecture.py`:
    - No `.capacity(`, `.combine(` or `.baseline(` calls outside `themi/energy`. Prompts 19 and
      20 (windows, matching) should live in `themi/energy` too.
    - Templates never contain "capacity" or "score".
- `energy_baseline` exists, but nothing writes to it yet; prompt 19's outcome learning fills it.

### 19 · Good windows and outcome learning
Status: [x] (2026-10-24)
Depends on: 18
Read first: "Module behaviour" → B (learning); "How the family uses Themi" (quiet by default).

Build:
- `themi.energy.windows`: predict good windows for the next 24 hours per member (projected
  capacity at or above the receptive threshold, outside quiet hours), plus `next_window(member)`.
- Outcome tracking: every proactive prompt records acted, snoozed or ignored. Ignored means no
  response within a timeout that depends on the prompt kind. The outcome updates the baseline
  for the hour of week it was sent (EMA with a decreasing learning rate and a floor).
- Replace the outbox's stub `ReceptivityProvider`: `normal` waits for a window, `low` waits for
  a strong window, and anything past its deadline sends at the next allowed time.

Tests:
- Window prediction on synthetic baselines.
- Learning moves the baseline toward the outcomes.
- Deferral to windows with the frozen clock.
- Deadlines honoured.

Done when: proactive messages are timed by the model. Commit.

Notes:
- `themi.energy.windows`:
    - `windows(model, member, start, threshold=, horizon=)` and
      `next_window(model, member, start, threshold=)`, using 15-minute steps over 24 h.
    - Thresholds: `RECEPTIVE = 45` (steady) and `STRONG = 60`.
    - If nothing clears the bar, `next_window` returns the best non-quiet moment in the
      horizon, so nothing waits longer than a day.
    - `EnergyReceptivity(model)` is the outbox's receptivity in `build_app`. Normal messages
      use RECEPTIVE and low ones STRONG. A member with every input off is never held back.
- `themi.energy.outcomes.OutcomeTracker`:
    - Recording: `on_sent(row, message_id)` is an outbox `sent_listeners` hook for normal and
      low messages.
    - Resolving: `observe(member, event)` is called by the agent for every inbound event. A
      button or reaction resolves its own message, anything else the latest open one. "not
      now", 💤 and snooze buttons count as snoozed.
    - Expiry: `expire()` is the periodic task `energy.expire_outcomes`, every 15 min.
    - Learning: `learn(member_id, hour, outcome)` moves the baseline toward acted 75, snoozed
      45, ignored 25, with step max(0.1, 1/(n+1)).
    - `recent_rate(member_id, days=14)` returns the share acted on. Prompt 20's habit reserve
      should use it.
- Respond-by timeouts per kind:

  | Kind | Respond by |
  | --- | --- |
  | approval | 6 h |
  | rule | 12 h |
  | meal | 2 h |
  | laundry | 3 h |
  | task | 8 h |
  | maintenance | 24 h |
  | habit | 12 h |
  | relay | 8 h |
  | anything else | 3 h |
- Interaction with the prior: the first outcome sets that hour's learned mean to the target
  outright (step 1), but `EnergyModel.baseline` still blends n/(n+3) with the prior. So one
  outcome moves the effective baseline about a quarter of the way.
- `app.py` has a small `_async()` wrapper for synchronous periodic jobs.

### 20 · Tasks, matching, habit reserve
Status: [x] (2026-10-24)
Depends on: 19
Read first: "Module behaviour" → B (task matching, reserve habits); "Testing" → scenario 1.

Build:
- Migration for `tasks` and `habits`.
- Tools: `create_task` (title, kind: text | call | physical | errand, effort 1–5, optional due
  date), `complete_task` and `snooze_task`.
- `themi.energy.matching`:
    - The default owner comes from kind (text tasks to Erin, calls to her husband), configurable
      in family settings.
    - Swap to the partner when the partner's spare capacity minus the hand-over cost exceeds
      the default owner's spare capacity. Per-member kind cost multipliers and recovery speed
      both count.
    - Record the reason for each assignment.
- Task prompts are two-option button messages via the outbox at the assignee's window.
- Habit reserve: offer at most one habit every 14 days, only when recent prompts are mostly
  acted on, staged through the `habit_trial` category. Habits that keep being ignored are
  retired quietly.

Tests:
- Matching table tests (no swap, swap, swap blocked by the hand-over cost).
- Plan scenario 1 (Erin's draining note routes the next task to her husband and her reply has
  no score).
- Habit offering conditions and retirement.

Done when: the scenarios pass. This is the milestone 3 gate. Commit.

Notes (2026-10-24):
- Migration `0016_tasks_habits.sql`:
    - Adds `family.task_owners` (kind → member id; the seed has text → Erin, call →
      husband) and `family.handover_cost` (default 10, 0–50).
    - Adds `members.kind_costs` (kind → multiplier, 0.25–4).
    - Adds the `tasks` and `habits` tables.
    - `update_family` and `update_settings` validate the new fields.
- `themi.energy.matching`:
    - Cost = effort × 8 × kind multiplier × recovery factor.
    - Recovery factor = 1 + (half-life − 6 h)/24, clamped to 0.75–1.5.
    - Spare = capacity − cost.
    - A swap needs spare(partner) − handover > spare(default).
    - Kinds with no owner go to the requester.
    - If the default owner has every energy input off, the task never swaps (the reason says
      so). Untracked partners are never swapped to.
    - Reasons are words only, e.g. "Usually Erin's (texting), but Husband seems to have more
      room right now."
- `themi.core.tasks.TaskBoard`:
    - The tools tell the model who got the task and why.
    - Nudges are NORMAL `kind="task"` messages with Done / Later buttons. The deadline is
      09:00 local on the due date.
    - Later snoozes for 4 h; the periodic job `tasks.resurface` (15 min) brings it back.
    - Completing or snoozing withdraws a nudge that hasn't gone out yet.
    - Open tasks are listed among the person's open items.
    - Prompt texts never open a sentence with the title, because titles are usually commands.
- `themi.core.habits.HabitReserve`:
    - Four seed ideas per member.
    - `habits.offer` (6 h) offers only when all of these hold:
        - no offer is open
        - nothing was offered in the last 14 days
        - there are at least 5 resolved outcomes in the last 14 days, and at least 70% were acted on
    - Offers are staged through `habit_trial` with the executor `habits.activate`.
      Declined or lapsed offers are settled as declined and never made again.
    - `habits.send` (1 h) sends one LOW `kind="habit"` message a day. It waits until the
      previous message is resolved, and retires the habit silently after 3 ignored in a row.
- `OutcomeTracker` gains `recent()` and `outcome_of(outbox_id)`.
- The architecture guard flags any `.combine(` call outside `themi.energy`, so
  `datetime.combine` is avoided elsewhere.
- Follow-up: task owners, hand-over cost and per-person kind costs can only be set in code or
  by the store for now. They belong on the website's family and personal settings pages.
