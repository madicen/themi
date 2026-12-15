"""KB4: the morning handoff. At each parent's wake-up, one short block about the night: the
last feed and side, the wakings, doses given, anything to watch. Inside the morning message
when it's on; a message of its own when it isn't. The parent who was on shift gets only
what happened after they handed off (the night's end), since they were there for the rest.

Plain facts from the log, no totals beyond the night's wakings, and no judgment."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta

from themi import clock
from themi.accounts import Child, Member
from themi.channels.outbox import Priority
from themi.localtime import next_waking_start, to_utc_iso
from themi.standard.morning import MorningMessage
from themi_home.baby import BabyLogs, ChildLog, clock_words, length_words, what_words
from themi_home.baby_nights import BabyShifts

KIND = "baby_handoff"


class Handoff:
    def __init__(self, logs: BabyLogs, shifts: BabyShifts, morning: MorningMessage | None) -> None:
        self.logs = logs
        self.shifts = shifts
        self.morning = morning
        self.services = logs.services
        self.db = logs.db
        # KB5: a line about doses still to come (the next due), per child; None: nothing.
        self.next_due: list[Callable[[Child, datetime], str | None]] = []

    def since(self, member: Member, night: date) -> datetime:
        """From the night's start, or for the parent who was on, from its end."""
        start, end = self.shifts.window(night)
        on = self.shifts.on_shift(night)
        return end if on is not None and on.id == member.id else start

    def block(self, member: Member, day: date) -> str | None:
        """Their handoff on the morning of `day` (after the night before), or None when
        nothing happened they don't know about."""
        night = day - timedelta(days=1)
        now = clock.now()
        start = self.since(member, night)
        parts = []
        for baby in self.logs.babies_of(member):
            part = self._baby_block(baby, member, night, start, now)
            if part:
                parts.append(part)
        return "\n\n".join(parts) or None

    def _baby_block(
        self, baby: Child, member: Member, night: date, start: datetime, now: datetime
    ) -> str | None:
        logs = self.logs.between(baby.id, start, now)
        if not logs:
            return None
        zone = self.logs.tz()
        night_start, _ = self.shifts.window(night)
        heading = (
            f"{baby.called} overnight:"
            if start == night_start
            else f"{baby.called} since {clock_words(start, now, zone)}:"
        )
        lines = []
        feeds = [log for log in logs if log.kind == "feed"]
        if feeds:
            last = feeds[-1]
            lines.append(f"Last feed: {what_words('feed', last.details)} at {self._at(last)}.")
        if start == night_start:
            wakings, awake = _wakings(logs)
            if wakings:
                times = "1 waking" if wakings == 1 else f"{wakings} wakings"
                lines.append(f"{times}, up {length_words(awake)} in all.")
        doses = [log for log in logs if log.kind == "dose"]
        if doses:
            given = "; ".join(f"{what_words('dose', d.details)} at {self._at(d)}" for d in doses)
            lines.append(f"Given: {given}.")
        for source in self.next_due:
            if line := source(baby, now):
                lines.append(line)
        notes = [log for log in logs if log.kind == "note"]
        lines.extend(
            f"To watch: {what_words('note', n.details)} ({self._at(n, ', ')})." for n in notes
        )
        if not lines:
            return None
        return "\n".join([heading, *(f"- {line}" for line in lines)])

    def _at(self, log: ChildLog, join: str = " (") -> str:
        """'5:45 (Erin)', or with join ', ': '5:45, Erin' (inside brackets already)."""
        words = clock_words(log.at, clock.now(), self.logs.tz())
        if not log.by_name:
            return words
        return f"{words}{join}{log.by_name}{')' if join == ' (' else ''}"

    # ----- as a message of its own ----------------------------------------------------

    def in_morning_message(self, member: Member) -> bool:
        return self.morning is not None and self.morning.morning_on(member)

    def for_morning(self, member: Member, day: date) -> str | None:
        """The block inside the morning message, for those who get one."""
        return self.block(member, day) if self.in_morning_message(member) else None

    async def send_due(self) -> None:
        """The periodic job: at a parent's wake-up, the handoff as its own message when they
        don't get the morning message. Once a day."""
        now = clock.now()
        zone = self.logs.tz()
        today = now.astimezone(zone).date()
        for parent in self.shifts.parents():
            if self.in_morning_message(parent) or not parent.reachable:
                continue
            woke = next_waking_start(parent, now - timedelta(days=1), str(zone))
            if woke.astimezone(zone).date() != today or now < woke:
                continue
            if self.db.one(
                "SELECT 1 FROM baby_handoffs WHERE member_id = ? AND day = ?",
                (parent.id, today.isoformat()),
            ):
                continue
            self.db.execute(
                "INSERT INTO baby_handoffs (member_id, day, sent_at) VALUES (?, ?, ?)",
                (parent.id, today.isoformat(), to_utc_iso(now)),
            )
            text = self.block(parent, today)
            if text:
                await self.services.outbox.send(
                    parent, text, priority=Priority.NORMAL, kind=KIND, deadline=now
                )


def _wakings(logs: list[ChildLog]) -> tuple[int, timedelta]:
    wakings, awake, up = 0, timedelta(), None
    for log in logs:
        if log.kind == "wake":
            up = log.at
        elif log.kind == "sleep" and up is not None:
            wakings, awake, up = wakings + 1, awake + (log.at - up), None
    return wakings, awake
