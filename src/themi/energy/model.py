"""The Shadow Calendar's capacity model: how much someone likely has in the tank.

    capacity (0-100) = baseline for this hour of the week
                     + recent signals, each fading with the person's recovery speed

- The baseline is learned per member and hour of the week (prompt 19). Until a
  cell has data, a gentle prior day-curve stands in: low overnight, rising
  through the morning, a dip mid-afternoon and a wind-down in the evening.
  Learned cells blend with the prior, so a few outcomes don't swing it.
- A signal is worth `SIGNAL_POINTS` per unit (-3 very draining ... +3 very
  restoring), halving every `recovery_hours` (each member's own setting).
- Signals from an input the person has switched off are ignored, including
  ones recorded before they switched it off.
- States (EM2a): burnout caps capacity low, sick a little less low, a break holds it where
  it was when the break began, and away changes nothing here (it only stops learning). They
  apply while the person's "energy notes" switch is on; modules set them with `state()`.

The number never leaves this module except as words ("seems like a low
stretch"); nobody is ever shown a score.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from themi import clock
from themi.accounts import AccountStore, Member, TrackingInput
from themi.channels.messages import Messages
from themi.energy.kinds import KindTable
from themi.energy.modifiers import Condition, Modifiers
from themi.localtime import to_local, to_utc_iso

log = logging.getLogger(__name__)

SIGNAL_POINTS = 8.0
SIGNAL_WINDOW = timedelta(hours=72)  # older signals have faded to nothing that matters
PRIOR_WEIGHT = 3  # a learned cell needs a few outcomes before it outweighs the prior

# Local hour -> prior capacity, before anything is learned.
PRIOR_CURVE = (
    20,
    20,
    20,
    20,
    20,
    22,  # 00-05
    30,
    40,
    50,
    55,
    62,
    65,  # 06-11
    62,
    58,
    55,
    57,
    60,
    58,  # 12-17
    55,
    52,
    48,
    40,
    32,
    25,  # 18-23
)

# (upper bound, words). Words only: these reach prompts and messages.
LABELS = (
    (25.0, "running low today, it seems"),
    (45.0, "seems like a low stretch"),
    (65.0, "steady"),
    (80.0, "seems to have some energy"),
    (math.inf, "seems to be in a good stretch"),
)
NOT_TRACKED = "no read (they've turned energy tracking off)"
BANDS = ("low", "low", "steady", "some", "good")  # by LABELS, for calibration (internal)


def band_for(capacity: float) -> str:
    return next(BANDS[i] for i, (bound, _) in enumerate(LABELS) if capacity < bound)


SOURCE_INPUT = {  # signal source -> the tracking toggle that governs it (core's)
    "text_note": "text_notes",
    "day_level": "text_notes",  # "it's a medium energy day": -1 low, 0 medium, 1 high
    "day_hint": "text_notes",  # EM4: "Too much today", focus_now, two sessions stopped
    "message_timing": "message_timing",
    "device_activity": "device_activity",
}
# EM3: the "things done" switch, declared by each module that records `done` or `session`
# (tasks, routines, the body double, cooking, takeout): `services.energy.declare_input(*it)`.
THINGS_DONE = (
    "things_done",
    "Things you get done: tasks, routines, work sessions and cooking, finished or not",
    "things done",
    ("done", "session"),
)
DONE_PER_EFFORT = 0.25  # a task done: this per point of effort
DONE_OVERDUE = 0.25  # and this more when it was overdue

# EM3: each source's multiplier, one place to tune them (calibration, EM7). A source a
# module declares starts at 1.
SOURCE_WEIGHTS: dict[str, float] = {
    "text_note": 1.0,
    "message_timing": 1.0,
    "device_activity": 1.0,
    "done": 1.0,
    "session": 1.0,
    "day_read": 1.0,  # EM6: the journal's word for the day
}


STATE_KINDS = ("burnout", "break", "sick", "away")
STATE_CAPS = {"burnout": 30.0, "sick": 40.0}
SICK_FOR = timedelta(days=3)
STATE_WORDS = {  # the line in prompts names the state instead of a band (EM2a)
    "burnout": "resting (burnout mode; never bring it up unless they do)",
    "sick": "under the weather (never bring it up unless they do)",
    "break": "on a break",
}
STATE_ORDER = ("burnout", "sick", "break")  # the one named when several are on


@dataclass(frozen=True)
class State:
    kind: str
    start: datetime
    end: datetime | None  # None: no end yet

    def covers(self, moment: datetime) -> bool:
        return self.start <= moment and (self.end is None or moment < self.end)


def apply_states(
    value: float, states: Iterable[State], moment: datetime, held: float | None
) -> float:
    """`value` as the states on at `moment` leave it. `held`: the read when a break began."""
    on = [s for s in states if s.covers(moment)]
    for state in on:
        if state.kind == "break" and held is not None:
            value = held
    for state in on:
        if state.kind in STATE_CAPS:
            value = min(value, STATE_CAPS[state.kind])
    return value


def _shown(source: str, value: float, note: str) -> str | None:
    """EM7: what a signal shows, when it's a calibration moment."""
    if source == "day_level":
        return {-1: "low", 0: "medium", 1: "high"}[round(max(-1.0, min(1.0, value)))]
    if source == "day_hint":
        return "overwhelmed"
    if source == "session" and note.startswith("body double "):
        return note.removeprefix("body double ")
    return None


def in_state(db: Any, member_id: int, at: datetime) -> bool:
    """Any state at `at`, switch or not: those hours don't teach the baseline (EM2a)."""
    return bool(
        db.scalar(
            "SELECT COUNT(*) FROM energy_states WHERE member_id = ? AND started_at <= ? "
            "AND (COALESCE(ended_at, until) IS NULL OR COALESCE(ended_at, until) > ?)",
            (member_id, to_utc_iso(at), to_utc_iso(at)),
        )
    )


@dataclass(frozen=True)
class Signal:
    source: str
    value: float
    at: datetime


def hour_of_week(moment: datetime, timezone: str) -> int:
    local = to_local(moment, timezone)
    return local.weekday() * 24 + local.hour


def prior(hour: int) -> float:
    return float(PRIOR_CURVE[hour % 24])


def signal_effect(
    value: float, age: timedelta, recovery_hours: float, source: str | None = None
) -> float:
    """Capacity points a signal still contributes after `age` (times its source's weight)."""
    if age < timedelta(0):
        return 0.0
    half_lives = age.total_seconds() / 3600 / max(recovery_hours, 0.1)
    weight = SOURCE_WEIGHTS.get(source, 1.0) if source is not None else 1.0
    return value * SIGNAL_POINTS * weight * 0.5**half_lives


# Load (S2): inside a busy calendar event, and the hour after a long busy stretch (a long
# event, or a busy time of 4 hours or more, like a workday), capacity sits a little lower.
BUSY_EVENT_POINTS = 8.0
WIND_DOWN_POINTS = 8.0
WIND_DOWN = timedelta(hours=1)
LONG_EVENT = timedelta(hours=2)
LONG_BUSY_TIME = timedelta(hours=4)

# EM5: load from what modules register (a drive, a meeting-heavy day, a reply backlog), on
# top of the busy-event penalty, capped together.
LOAD_SOURCES_CAP = 20.0


@dataclass(frozen=True)
class Load:
    """Points off capacity from `start` to `end` (EM5)."""

    start: datetime
    end: datetime
    points: float
    why: str = ""

    def covers(self, moment: datetime) -> bool:
        return self.start <= moment < self.end


LoadSource = Callable[[Member, datetime, datetime], list[Load]]


# A stated day level pulls that local day towards these, instead of adding points.
DAY_LEVEL_TARGETS = {-1: 35.0, 0: 55.0, 1: 75.0}
DAY_LEVEL_WEIGHT = 0.75
# EM4: a sign of overwhelm that day ("too much today", focus_now, Just one thing, two
# sessions stopped) pulls it towards low, more gently. A stated level the same day wins.
DAY_HINT_TARGET = 35.0
DAY_HINT_WEIGHT = 0.4
DAY_PULLS = ("day_level", "day_hint")  # pulls, not added points


def combine(
    baseline: float,
    signals: Iterable[Signal],
    now: datetime,
    recovery_hours: float,
    timezone: str | None = None,
) -> float:
    """Baseline plus fading signals. With `timezone`, the latest day level stated earlier
    the same local day (if any) pulls the result towards its target; without one, a sign of
    overwhelm that day pulls it gently towards low (EM4)."""
    signals = list(signals)
    total = baseline + sum(
        signal_effect(s.value, now - s.at, recovery_hours, s.source)
        for s in signals
        if s.source not in DAY_PULLS
    )
    if timezone is not None:
        today = to_local(now, timezone).date()

        def todays(source: str) -> list[Signal]:
            return [
                s
                for s in signals
                if s.source == source and s.at <= now and to_local(s.at, timezone).date() == today
            ]

        if levels := todays("day_level"):
            latest = sorted(levels, key=lambda s: s.at)[-1]  # stable: ties go to the last stored
            target = DAY_LEVEL_TARGETS[round(latest.value)]
            total = DAY_LEVEL_WEIGHT * target + (1 - DAY_LEVEL_WEIGHT) * total
        elif todays("day_hint"):
            total = DAY_HINT_WEIGHT * DAY_HINT_TARGET + (1 - DAY_HINT_WEIGHT) * total
    return max(0.0, min(100.0, total))


def label_for(capacity: float) -> str:
    for bound, words in LABELS:
        if capacity < bound:
            return words
    return LABELS[-1][1]  # pragma: no cover - the last bound is infinite


class EnergyModel:
    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.db = store.db
        self.kinds = KindTable()  # EM2b: which outcomes teach which read
        self.source_input = dict(SOURCE_INPUT)  # EM3: and the sources modules declare
        # EM5: load sources modules register: (name, source, the switch that governs it)
        self.load_sources: list[tuple[str, LoadSource, str]] = []
        self.modifiers = Modifiers(self)  # EM6
        from themi.energy.calibration import Calibration  # it reads the model: no cycle

        self.calibration = Calibration(self)  # EM7
        from themi.energy.receptivity import Receptivity

        self.receptivity = Receptivity(self)  # EM8a
        # Busy calendar events (S2): (member, start, end) -> [(starts, ends)]. None without
        # Google, or before the calendar job has run.
        self.calendar_blocks: (
            Callable[[Member, datetime, datetime], list[tuple[datetime, datetime]]] | None
        ) = None

    @property
    def timezone(self) -> str:
        family = self.store.get_family()
        return family.timezone if family else "UTC"

    # ----- inputs -------------------------------------------------------------

    def record(self, member: Member, source: str, value: float, note: str = "") -> bool:
        """Store a signal if the member allows that input. Returns whether it was stored (not
        for a source nobody declared: its module isn't installed)."""
        toggle = self.source_input.get(source)
        member = self.store.get_member(member.id)  # switches may have changed since
        if toggle is None or not member.tracks(toggle):
            return False
        shown = _shown(source, value, note)
        before = self._before(member) if shown is not None else None
        bound = 1.0 if source == "day_level" else 3.0
        value = max(-bound, min(bound, value))
        self.db.execute(
            "INSERT INTO energy_signals (member_id, source, value, note, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (member.id, source, value, note[:200], to_utc_iso(clock.now())),
        )
        if shown is not None and before is not None:  # EM7: a moment of truth
            read, inputs = before
            kind = {"day_level": "stated", "day_hint": "overwhelmed"}.get(source, "session")
            self.calibration.moment(member, kind, shown, band_for(read), inputs)
            self.calibration.nudge(member, shown, read, clock.now())
        return True

    def forget(self, member: Member, source: str, note: str) -> None:
        """Drop signals the module that recorded them takes back (EM6: a journal entry's day
        read when the entry is deleted)."""
        self.db.execute(
            "DELETE FROM energy_signals WHERE member_id = ? AND source = ? AND note = ?",
            (member.id, source, note),
        )

    def forget_last(self, member: Member, source: str, note: str) -> None:
        """WS1: drop the latest such signal from the last hour: a Done taken back with Undo,
        where `forget` would take every time that chore was done."""
        since = to_utc_iso(clock.now() - timedelta(hours=1))
        self.db.execute(
            "DELETE FROM energy_signals WHERE id = (SELECT MAX(id) FROM energy_signals "
            "WHERE member_id = ? AND source = ? AND note = ? AND created_at >= ?)",
            (member.id, source, note[:200], since),
        )

    def observe_inbound(self, member: Member, at: datetime | None = None) -> None:
        """Reply latency: how soon someone answered the last thing Themi started.

        A quick reply suggests some energy; a very slow one, a little less. One signal
        per proactive message at most.
        """
        now = at or clock.now()
        row = Messages(self.db).last_started(member.id, now)
        if row is None:
            return
        note = f"outbox:{row['id']}"
        if self.db.one(
            "SELECT 1 FROM energy_signals WHERE member_id = ? AND source = 'message_timing' "
            "AND note = ?",
            (member.id, note),
        ):
            return  # already counted the reply to this message
        latency = now - datetime.fromisoformat(row["sent_at"])
        if latency > timedelta(hours=12):
            return  # too long ago to say anything
        if latency <= timedelta(minutes=10):
            value = 0.5
        elif latency <= timedelta(hours=2):
            value = 0.0  # recorded anyway, so this message isn't counted twice
        else:
            value = -0.5
        self.record(member, "message_timing", value, note)

    def observe_device_activity(self, member: Member, value: float, note: str = "") -> bool:
        """Phase 2 hook: a device suggests effort (negative) or rest (positive)."""
        return self.record(member, "device_activity", value, note)

    # ----- the model ----------------------------------------------------------

    def baseline(self, member: Member, at: datetime | None = None) -> float:
        hour = hour_of_week(at or clock.now(), self.timezone)
        row = self.db.one(
            "SELECT mean, n FROM energy_baseline WHERE member_id = ? AND hour_of_week = ?",
            (member.id, hour),
        )
        if row is None or row["n"] == 0:
            return prior(hour)
        weight = row["n"] / (row["n"] + PRIOR_WEIGHT)
        return weight * row["mean"] + (1 - weight) * prior(hour)

    def signals(self, member: Member, at: datetime | None = None) -> list[Signal]:
        now = at or clock.now()
        allowed = [s for s, toggle in self.source_input.items() if member.tracks(toggle)]
        if not allowed:
            return []
        placeholders = ", ".join("?" for _ in allowed)
        rows = self.db.query(
            f"SELECT source, value, created_at FROM energy_signals WHERE member_id = ? "
            f"AND source IN ({placeholders}) AND created_at > ? AND created_at <= ? ORDER BY id",
            (member.id, *allowed, to_utc_iso(now - SIGNAL_WINDOW), to_utc_iso(now)),
        )
        return [
            Signal(r["source"], r["value"], datetime.fromisoformat(r["created_at"])) for r in rows
        ]

    def capacity(self, member: Member, at: datetime | None = None) -> float:
        now = at or clock.now()
        member = self.store.get_member(member.id)  # recovery speed and toggles may change
        value = self.before_states(member, now)
        states = self.states_at(member, now)
        return apply_states(value, states, now, self.held(member, states))

    def before_states(self, member: Member, now: datetime) -> float:
        """Capacity before states."""
        total = combine(
            self.baseline(member, now) + self.modifiers.offset(member, now),  # EM6
            self.signals(member, now),
            now,
            member.recovery_hours,
            self.timezone,
        )
        blocks = self.blocks_around(member, now)
        loads = self.loads_between(member, now, now + timedelta(seconds=1))
        return max(0.0, total - self.load(member, now, blocks, loads))

    def declare_input(
        self,
        name: str,
        words: str,
        short: str,
        sources: tuple[str, ...] = (),
        weight: float | None = None,
    ) -> None:
        """EM3: a module's own switch, and the signal sources it governs. Declaring the same
        one again (two modules recording "done") is fine. CV7: `weight`, its sources' starting
        multiplier when it isn't 1 (a talk's signal counts less than their own words)."""
        self.store.declare_input(TrackingInput(name, words, short))
        for source in sources:
            self.source_input.setdefault(source, name)
            if weight is not None:
                SOURCE_WEIGHTS.setdefault(source, weight)

    def declare_kind(self, kind: str, row: str) -> None:
        """EM2b: a module's outbox kind and what its outcomes teach (`themi.energy.kinds`)."""
        self.kinds.declare(kind, row)

    # ----- states (EM2a) --------------------------------------------------------

    def state(
        self,
        member: Member,
        kind: str,
        on: bool,
        *,
        until: datetime | None = None,
        reason: str = "",
    ) -> None:
        """Start (`on`) or end a state. Starting one that's already on moves its end."""
        if kind not in STATE_KINDS:
            raise ValueError(f"unknown state {kind!r}")
        now = to_utc_iso(clock.now())
        open_row = self.db.one(
            "SELECT id FROM energy_states WHERE member_id = ? AND kind = ? AND ended_at IS NULL "
            "AND (until IS NULL OR until > ?) ORDER BY id DESC LIMIT 1",
            (member.id, kind, now),
        )
        if not on:
            if open_row is not None:
                self.db.execute(
                    "UPDATE energy_states SET ended_at = ? WHERE id = ?", (now, open_row["id"])
                )
            return
        ends = to_utc_iso(until) if until is not None else None
        if open_row is None and kind in ("burnout", "sick"):  # EM7: a moment of truth
            read, inputs = self._before(member)
            self.calibration.moment(member, kind, kind, band_for(read), inputs)
        if open_row is not None:
            self.db.execute(
                "UPDATE energy_states SET until = ? WHERE id = ?", (ends, open_row["id"])
            )
            return
        self.db.execute(
            "INSERT INTO energy_states (member_id, kind, started_at, until, reason) "
            "VALUES (?, ?, ?, ?, ?)",
            (member.id, kind, now, ends, reason[:200]),
        )

    def _before(self, member: Member) -> tuple[float, list[str]]:
        """EM7: the read now, and the inputs that were on and saying something."""
        now = clock.now()
        read = self.capacity(member, now)
        inputs = {self.source_input.get(s.source, s.source) for s in self.signals(member, now)}
        if self.blocks_around(member, now):
            inputs.add("calendar")
        known = set(self.store.tracking_inputs())
        for _name, source, input_name in self.load_sources:
            if input_name in inputs or input_name not in known or not member.tracks(input_name):
                continue
            try:
                if any(x.covers(now) for x in source(member, now, now + timedelta(seconds=1))):
                    inputs.add(input_name)
            except Exception:
                continue  # loads_between logs it
        day = to_local(now, self.timezone).date()
        conditions = {n: i for n, _, i in self.modifiers.conditions}
        inputs |= {conditions[c] or c for c in self.modifiers.active(member, day)}
        return read, sorted(inputs)

    def states_between(self, member: Member, start: datetime, end: datetime) -> list[State]:
        """States overlapping [start, end], whether or not the switch lets them count."""
        rows = self.db.query(
            "SELECT kind, started_at, until, ended_at FROM energy_states WHERE member_id = ? "
            "AND started_at <= ? AND (COALESCE(ended_at, until) IS NULL "
            "OR COALESCE(ended_at, until) > ?) ORDER BY id",
            (member.id, to_utc_iso(end), to_utc_iso(start)),
        )
        found = []
        for r in rows:
            ends = [datetime.fromisoformat(v) for v in (r["until"], r["ended_at"]) if v]
            found.append(
                State(r["kind"], datetime.fromisoformat(r["started_at"]), min(ends, default=None))
            )
        return found

    def states_at(self, member: Member, at: datetime | None = None) -> list[State]:
        """The states that shape capacity now: none with the energy notes switch off."""
        now = at or clock.now()
        if not member.tracks("text_notes"):
            return []
        return [s for s in self.states_between(member, now, now) if s.covers(now)]

    def held(self, member: Member, states: Iterable[State]) -> float | None:
        """The read when the latest break began, for holding it there."""
        breaks = [s for s in states if s.kind == "break"]
        if not breaks:
            return None
        return self.before_states(member, max(s.start for s in breaks))

    def in_state(self, member_id: int, at: datetime) -> bool:
        return in_state(self.db, member_id, at)

    def resting(self) -> set[int]:
        """Who's in burnout mode now (matching never picks them, F66d)."""
        now = to_utc_iso(clock.now())
        rows = self.db.query(
            "SELECT member_id FROM energy_states WHERE kind = 'burnout' AND started_at <= ? "
            "AND ended_at IS NULL AND (until IS NULL OR until > ?)",
            (now, now),
        )
        return {r["member_id"] for r in rows}

    def state_words(self, member: Member) -> str | None:
        on = {s.kind for s in self.states_at(member)}
        return next((STATE_WORDS[k] for k in STATE_ORDER if k in on), None)

    def add_condition(self, name: str, condition: Condition, input_name: str | None) -> None:
        """EM6: a condition of a person's day a module can tell (a gray stretch, a late
        night before), whose effect is learned from their own outcomes."""
        self.modifiers.add(name, condition, input_name)

    def add_load_source(self, name: str, source: LoadSource, input_name: str) -> None:
        """EM5: a module's load: `source(member, start, end)` gives the loads overlapping
        [start, end). It counts only while `input_name` (a core switch, or one a module
        declared) is on; an input nobody declared counts as off."""
        self.load_sources.append((name, source, input_name))

    def loads_between(self, member: Member, start: datetime, end: datetime) -> list[Load]:
        known = set(self.store.tracking_inputs())
        found: list[Load] = []
        for name, source, input_name in self.load_sources:
            if input_name not in known or not member.tracks(input_name):
                continue
            try:
                found += source(member, start, end)
            except Exception:
                log.warning("The %s load source failed", name, exc_info=True)
        return found

    def blocks_around(
        self, member: Member, start: datetime, end: datetime | None = None
    ) -> list[tuple[datetime, datetime]]:
        if self.calendar_blocks is None:
            return []
        return self.calendar_blocks(member, start - WIND_DOWN, (end or start) + WIND_DOWN)

    def load(
        self,
        member: Member,
        moment: datetime,
        blocks: list[tuple[datetime, datetime]],
        loads: list[Load] | None = None,
    ) -> float:
        """Points off for being in a busy event, or just out of a long busy stretch; and
        (EM5) the registered loads on at `moment`, capped together."""
        extra = min(LOAD_SOURCES_CAP, sum(x.points for x in loads or () if x.covers(moment)))
        return self._busy_load(member, moment, blocks) + extra

    def _busy_load(
        self, member: Member, moment: datetime, blocks: list[tuple[datetime, datetime]]
    ) -> float:
        penalty = 0.0
        for start, end in blocks:
            if start <= moment < end:
                penalty = max(penalty, BUSY_EVENT_POINTS)
            elif end <= moment < end + WIND_DOWN and end - start >= LONG_EVENT:
                penalty = max(penalty, WIND_DOWN_POINTS)
        local = to_local(moment, self.timezone)
        for busy in member.busy_times:
            if local.weekday() not in busy.days:
                continue
            length = timedelta(
                hours=busy.end.hour - busy.start.hour, minutes=busy.end.minute - busy.start.minute
            )
            ends = local.replace(
                hour=busy.end.hour, minute=busy.end.minute, second=0, microsecond=0
            )
            if length >= LONG_BUSY_TIME and ends <= local < ends + WIND_DOWN:
                penalty = max(penalty, WIND_DOWN_POINTS)
        return penalty

    def suggested_level(self, member: Member) -> str | None:
        """ "low", "medium" or "high" for a chore's level today: a level they stated today wins,
        else the estimate. None if they've switched every input off (no read)."""
        member = self.store.get_member(member.id)
        if not any(member.tracks(toggle) for toggle in SOURCE_INPUT.values()):
            return None
        now = clock.now()
        today = to_local(now, self.timezone).date()
        stated = [
            s
            for s in self.signals(member, now)
            if s.source == "day_level" and to_local(s.at, self.timezone).date() == today
        ]
        if stated:
            return {-1: "low", 0: "medium", 1: "high"}[round(stated[-1].value)]
        if any(  # EM4: they said it's a lot today: the light ones
            s.source == "day_hint" and to_local(s.at, self.timezone).date() == today
            for s in self.signals(member, now)
        ):
            return "low"
        capacity = self.capacity(member, now)
        return "low" if capacity < 45 else "medium" if capacity < 65 else "high"

    def read_for(self, member_id: int) -> float:
        """EM6: the read now, for the outcome tracker (inside this package only)."""
        return self.capacity(self.store.get_member(member_id))

    def what_works(self, member: Member) -> str:
        """EM8b: which kinds and shapes of message land with them, in words ("" until
        something has earned a say). Under their "reply timing" switch."""
        member = self.store.get_member(member.id)
        return self.receptivity.words(member.id) if member.tracks("message_timing") else ""

    def label(self, member: Member) -> str:
        member = self.store.get_member(member.id)
        if not any(member.tracks(toggle) for toggle in SOURCE_INPUT.values()):
            return NOT_TRACKED
        return self.state_words(member) or label_for(self.capacity(member))
