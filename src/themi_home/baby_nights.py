"""KB3: night shifts with the baby. Who's on tonight, set in chat ("I'm on tonight") or as a
standing pattern ("alternate nights"). What's about her at night waits for the parent off
shift until their morning (KB4 hands it over).

Energy (the Energy Model Plan's rule for every new data stream): two inputs, pushed through
`services.energy` once a night has ended, for the parent who was on:
- `child.night`: wakings and minutes awake. Broken sleep lowers their next day's capacity.
  Switch "Count night wakings" (on by default). Kinds-table row: capacity.
- `child.shift`: a night caring alone. It raises the bar for nudges to them. Switch "Count
  time on shift". Kinds-table row: capacity_half (the source counts at half weight).
No message says a parent is tired because of the baby, and none shows a number; the effect
shows only in timing."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from themi import clock
from themi.accounts import Member
from themi.channels.outbox import IMMEDIATE, OutboxResult, Priority
from themi.core.partner import NotOne, who_is
from themi.core.services import Services
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.baby import NIGHT_ENDS, NIGHT_STARTS, BabyLogs, ChildLog
from themi_home.baby_away import hours_in, spans

NIGHT_INPUT = (
    "child_night",
    "Count night wakings: a broken night with the baby makes the next day lighter",
    "night wakings",
    ("child.night",),
)
SHIFT_INPUT = (
    "child_shift",
    "Count time on shift: a night caring for the baby alone holds off nudges",
    "time on shift",
    ("child.shift",),
    0.5,  # capacity_half: it counts at half the step
)
NIGHT_AWAKE_PER_HOUR = 1.0  # child.night: this much lower per hour she kept them up...
NIGHT_PER_WAKING = 0.5  # ...and this per waking
SHIFT_SIGNAL = -1.0  # child.shift: a night on
NAMES_APART = re.compile(r"\s*(?:,|&|\band\b|\bthen\b)\s*", re.IGNORECASE)
AT_HOME = timedelta(hours=1)  # KB13: home for less of a night than this, and it was a night off


def night_wakings(logs: list[ChildLog]) -> tuple[int, timedelta]:
    """The wakings she went back down from, and how long she was up for them. KB13: leaving
    and coming home aren't one, nor is what's between them."""
    wakings, awake, up = 0, timedelta(), None
    for log in logs:
        if log.kind == "wake":
            up = log.at
        elif log.kind in ("away", "home"):
            up = None
        elif log.kind == "sleep" and up is not None:
            wakings, awake, up = wakings + 1, awake + (log.at - up), None
    return wakings, awake


class BabyShifts:
    """KB3: who's on at night, and holding what's about her from the parent who isn't."""

    def __init__(self, services: Services, logs: BabyLogs) -> None:
        self.services = services
        self.logs = logs
        self.db = services.store.db

    # ----- nights -------------------------------------------------------------------

    def night_of(self, moment: datetime) -> date | None:
        """The night a moment is in (named by its evening), or None in the daytime."""
        local = moment.astimezone(self.logs.tz())
        if local.time() >= NIGHT_STARTS:
            return local.date()
        if local.time() < NIGHT_ENDS:
            return local.date() - timedelta(days=1)
        return None

    def tonight(self, now: datetime | None = None) -> date:
        """The night coming (or going on): before 7am it's last evening's."""
        local = (now or clock.now()).astimezone(self.logs.tz())
        return local.date() - timedelta(days=1) if local.time() < NIGHT_ENDS else local.date()

    def window(self, night: date) -> tuple[datetime, datetime]:
        zone = self.logs.tz()
        start = datetime.combine(night, NIGHT_STARTS, zone)
        return start, datetime.combine(night + timedelta(days=1), NIGHT_ENDS, zone)

    # ----- who's on -----------------------------------------------------------------

    def parents(self) -> list[Member]:
        """The guardians of the babies, who take the shifts."""
        found: dict[int, Member] = {}
        for baby in self.logs.babies():
            for adult in self.logs.children.guardians(baby.id):
                found.setdefault(adult.id, adult)
        return list(found.values())

    def _require(self, actor: Member, *members: Member) -> None:
        ids = {m.id for m in self.parents()}
        if actor.id not in ids:
            raise PermissionError("only a baby's guardian sets the night shifts")
        for member in members:
            if member.id not in ids:
                raise ValueError(f"{member.called} isn't one of the baby's guardians")

    def set(self, actor: Member, who: Member, night: date) -> None:
        self._require(actor, who)
        self.db.execute(
            "INSERT INTO baby_shifts (night, member_id, set_by, set_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (night) DO UPDATE SET member_id = excluded.member_id, "
            "set_by = excluded.set_by, set_at = excluded.set_at",
            (night.isoformat(), who.id, actor.id, to_utc_iso(clock.now())),
        )

    def alternate(self, actor: Member, *turns: Member, starts: date) -> None:
        """'Alternate nights', from `starts`, in the order given (HH8: any number of them)."""
        self._require(actor, *turns)
        if len({t.id for t in turns}) != len(turns) or len(turns) < 2:
            raise ValueError("taking turns needs two or more guardians, each once")
        self.stop_pattern()
        self.db.execute(
            "DELETE FROM baby_shifts WHERE night >= ?", (starts.isoformat(),)
        )  # the pattern decides from here
        pattern = self.db.execute(
            "INSERT INTO baby_shift_patterns (pattern, starts, first_id, second_id, set_by, "
            "set_at) VALUES ('alternate', ?, ?, ?, ?, ?)",
            (starts.isoformat(), turns[0].id, turns[1].id, actor.id, to_utc_iso(clock.now())),
        )
        for turn, member in enumerate(turns):
            self.db.execute(
                "INSERT INTO baby_shift_turns (pattern_id, turn, member_id) VALUES (?, ?, ?)",
                (pattern, turn, member.id),
            )

    def stop_pattern(self) -> None:
        self.db.execute(
            "UPDATE baby_shift_patterns SET ended_at = ? WHERE ended_at IS NULL",
            (to_utc_iso(clock.now()),),
        )

    def pattern(self) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM baby_shift_patterns WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1"
        )

    def on_shift(self, night: date) -> Member | None:
        """Who's on that night: said for it, else the standing pattern's turn."""
        store = self.services.store
        row = self.db.one("SELECT member_id FROM baby_shifts WHERE night = ?", (night.isoformat(),))
        if row:
            return store.get_member(row["member_id"])
        pattern = self.pattern()
        if pattern is None or night < date.fromisoformat(pattern["starts"]):
            return None
        rows = self.db.query(
            "SELECT member_id FROM baby_shift_turns WHERE pattern_id = ? ORDER BY turn",
            (pattern["id"],),
        )
        turns = [r["member_id"] for r in rows] or [pattern["first_id"], pattern["second_id"]]
        return store.get_member(
            turns[(night - date.fromisoformat(pattern["starts"])).days % len(turns)]
        )

    def off_shift(self, member: Member, now: datetime | None = None) -> bool:
        """It's night, someone is on, and it isn't them."""
        night = self.night_of(now or clock.now())
        if night is None:
            return False
        on = self.on_shift(night)
        return on is not None and on.id != member.id

    def held_until(self, member: Member, now: datetime | None = None) -> datetime | None:
        """The morning, when it's night and they're off shift; None otherwise."""
        now = now or clock.now()
        night = self.night_of(now)
        if night is None or not self.off_shift(member, now):
            return None
        return self.window(night)[1]

    async def tell_guardians(
        self, child_id: int, text: str, *, priority: Priority, kind: str, **options: Any
    ) -> list[OutboxResult]:
        """KM4's `send_about` for the Baby stage: at night, the parent off shift gets it in
        the morning (an urgent message still goes at once)."""
        results = []
        for adult in self.logs.children.guardians(child_id):
            held = None if Priority(priority) in IMMEDIATE else self.held_until(adult)
            mine = {**options, "not_before": held} if held is not None else options
            results.append(
                await self.services.outbox.send(adult, text, priority=priority, kind=kind, **mine)
            )
        return results

    # ----- the night's energy (child.night, child.shift) ----------------------------

    def night_logs(self, night: date) -> list[ChildLog]:
        start, end = self.window(night)
        return [log for b in self.logs.babies() for log in self.logs.between(b.id, start, end)]

    def broken(self, night: date) -> tuple[int, int]:
        """(wakings, minutes awake) that night, over all the babies: a waking is a wake she
        went back down from before the morning."""
        wakings, awake = 0, timedelta()
        for baby in self.logs.babies():
            start, end = self.window(night)
            away = spans(self.logs, baby.id, start, end)
            home = [  # KB13: someone else was up with her meanwhile
                log
                for log in self.logs.between(baby.id, start, end)
                if not any(a.left < log.at < a.until(end) for a in away)
            ]
            times, up = night_wakings(home)
            wakings, awake = wakings + times, awake + up
        return wakings, round(awake.total_seconds() / 60)

    def night_off(self, night: date) -> bool:
        """KB13: all the babies were away for (nearly) all of it: no night on, for anyone."""
        start, end = self.window(night)
        babies = self.logs.babies()
        return bool(babies) and all(
            hours_in(spans(self.logs, b.id, start, end), start, end) > end - start - AT_HOME
            for b in babies
        )

    def push_night(self, night: date) -> bool:
        """Once a night has ended: what it says about the energy of the parent who was on
        (or, with nobody on, of each parent who logged in it). False when already pushed."""
        if self.db.one("SELECT 1 FROM baby_nights_pushed WHERE night = ?", (night.isoformat(),)):
            return False
        self.db.execute(
            "INSERT INTO baby_nights_pushed (night, pushed_at) VALUES (?, ?)",
            (night.isoformat(), to_utc_iso(clock.now())),
        )
        if not self.logs.babies() or self.night_off(night):
            return True
        energy, store = self.services.energy, self.services.store
        on = self.on_shift(night)
        wakings, awake = self.broken(night)
        if on is not None:
            energy.record(on, "child.shift", SHIFT_SIGNAL, f"on shift {night}")
            up_with = [on]
        else:
            ids = {log.logged_by for log in self.night_logs(night) if log.logged_by}
            up_with = [store.get_member(i) for i in sorted(ids)]
        if wakings:
            value = -(NIGHT_PER_WAKING * wakings + NIGHT_AWAKE_PER_HOUR * awake / 60)
            for parent in up_with:
                energy.record(parent, "child.night", value, f"night {night}")
        return True

    async def push_ended_night(self) -> None:
        """The periodic job: last night, once it's over."""
        now = clock.now()
        if self.night_of(now) is None:  # daytime: last night has ended
            local = now.astimezone(self.logs.tz())
            self.push_night(local.date() - timedelta(days=1))


# ----- the tool -----------------------------------------------------------------------


def _shifts(ctx: ToolContext) -> BabyShifts:
    found = ctx.services.maybe(keys.baby_shifts)
    if found is None:
        raise ToolFailed("The Baby module isn't on.")
    return found


def _you(ctx: ToolContext, member: Member) -> str:
    return "you" if member.id == ctx.member.id else member.called


@tool(
    "baby_shift",
    "Night shifts with the baby. action on: who is on a night ('I'm on tonight', 'he's on "
    "tomorrow'; who: '' for the speaker, or the parent's name; night: tonight or "
    "tomorrow). action alternate: 'alternate nights', 'take turns' from tonight; who: who "
    "is first ('' for the speaker), or all of them in order ('Ada, Bea, Cal'). action stop: "
    "stop alternating. action ask: 'who's on tonight?'. Never say "
    "anything about how tired anyone is.",
    {
        "action": {"type": "string", "enum": ["on", "alternate", "stop", "ask"]},
        "who": {"type": "string"},
        "night": {"type": "string", "enum": ["tonight", "tomorrow"]},
    },
)
async def baby_shift(ctx: ToolContext, args: dict[str, Any]) -> str:
    shifts = _shifts(ctx)
    parents = shifts.parents()
    if not parents:
        raise ToolFailed("No child is in the Baby stage.")
    night = shifts.tonight() + timedelta(days=1 if args.get("night") == "tomorrow" else 0)
    word = "tomorrow night" if args.get("night") == "tomorrow" else "tonight"
    names = [n for n in NAMES_APART.split(str(args.get("who") or "")) if n.strip()] or [""]
    order = [_parent(ctx, parents, name) for name in names]
    who = order[0]
    try:
        if args["action"] == "ask":
            on = shifts.on_shift(night)
            if on is None:
                return f"Nobody is set to be on {word}."
            return _is_on(ctx, on, word)
        if args["action"] == "stop":
            shifts.stop_pattern()
            return "Stopped alternating nights. Say who's on each night."
        if args["action"] == "alternate":
            if len(order) == 1:  # who's first: then the rest of them
                order += [p for p in parents if p.id != who.id]
            if len(order) < 2:
                raise ToolFailed("Taking turns needs two guardians; say who's on each night.")
            shifts.alternate(ctx.member, *order, starts=shifts.tonight())
            first, second, *rest = (_you(ctx, p) for p in order)
            then = "".join(f", then {name}" for name in rest)
            return f"Alternating nights: {first} tonight, {second} tomorrow{then}, and so on."
        if len(order) > 1:
            raise ToolFailed("One person is on a night; for taking turns it's action alternate.")
        shifts.set(ctx.member, who, night)
    except (PermissionError, ValueError) as exc:
        raise ToolFailed(str(exc)) from exc
    return _is_on(ctx, who, word)


def _is_on(ctx: ToolContext, member: Member, word: str) -> str:
    """'You're on tonight.', 'Erin is on tomorrow night.'"""
    if member.id == ctx.member.id:
        return f"You're on {word}."
    return f"{member.called} is on {word}."


def _parent(ctx: ToolContext, parents: list[Member], name: str) -> Member:
    name = " ".join(name.split()).casefold()
    if name in ("", "me", "i", "myself"):
        return ctx.member
    for parent in parents:
        if name in (parent.name.casefold(), parent.called.casefold()):
            return parent
    try:
        meant = who_is(name, ctx.member, ctx.services.store)
    except NotOne as exc:
        others = [p for p in parents if p.id != ctx.member.id]
        if "could be" in str(exc) and len(others) == 1:
            return others[0]
        raise ToolFailed(f"{exc}.") from exc
    if any(p.id == meant.id for p in parents):
        return meant
    raise ToolFailed(f"{meant.name} isn't one of the baby's guardians.")
