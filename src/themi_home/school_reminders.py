"""KS5 (School Age Plan, "No reminders to her"): her reminders on request.

Her jobs never remind her. With the `own_reminders` grant she can ask at the wall for one
("remind me to feed the cat after school"), and then she gets it, in her words. She has no
channel at this stage (KM4), so it fires on the wall: in her column, and as a wall alert with
"Got it", for half an hour. `child.own_reminder` is declared child-safe for when she has a
chat (KT).

Her words are kept as she said them, and only for the reminder.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from themi import clock
from themi.accounts import Child
from themi_home.privacy_scope import EVERYONE, said_scope, scope_sql
from themi_home.school import SchoolJobs, SchoolSettings

KIND = "child.own_reminder"  # child-safe: for her own chat, from KT
SHOWN_FOR = timedelta(minutes=30)
ASK = re.compile(r"^(?:themi,? )?(?:please )?remind me (?:to )?(.+)$")
WHEN = re.compile(
    r"\s+(after school|tonight|this evening|before dinner|after dinner|before bed|"
    r"tomorrow(?: morning| after school)?|at \d{1,2}(?::\d{2})?\s*(?:am|pm)?|"
    r"in \d+\s*(?:minutes?|mins?|hours?))$"
)
FIXED = {
    "tonight": time(19),
    "this evening": time(19),
    "before dinner": time(17, 30),
    "after dinner": time(18, 45),
    "before bed": time(19, 30),
    "tomorrow morning": time(7, 30),
}


@dataclass(frozen=True)
class HerReminder:
    id: int
    child_id: int
    words: str
    due_at: datetime
    done: bool


def when_from(said: str, now: datetime, school_out: time) -> datetime | None:
    """When a child's words mean, from `now` (local), or None when it isn't one of these."""
    said = said.strip().casefold()
    today = now.date()

    def at(day: date, hour: time) -> datetime:
        return datetime.combine(day, hour, now.tzinfo)

    if said == "after school":
        due = at(today, school_out)
        return due if due > now else at(today + timedelta(days=1), school_out)
    if said == "tomorrow after school":
        return at(today + timedelta(days=1), school_out)
    if said == "tomorrow":
        return at(today + timedelta(days=1), time(7, 30))
    if said in FIXED:
        day = today + timedelta(days=1) if said.startswith("tomorrow") else today
        due = at(day, FIXED[said])
        return due if due > now else None
    if m := re.fullmatch(r"in (\d+)\s*(minutes?|mins?|hours?)", said):
        amount = int(m.group(1))
        return now + (timedelta(hours=amount) if m.group(2).startswith("h") else
                      timedelta(minutes=amount))  # fmt: skip
    if m := re.fullmatch(r"at (\d{1,2})(?::(\d{2}))?\s*(am|pm)?", said):
        hour, minute, half = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if hour > 23 or minute > 59:
            return None
        if (half == "pm" and hour < 12) or (half is None and 1 <= hour <= 7):
            hour += 12
        due = at(today, time(hour, minute))
        return due if due > now else at(today + timedelta(days=1), time(hour, minute))
    return None


def _clock(at: datetime) -> str:
    hour = at.hour % 12 or 12
    return f"{hour}:{at.minute:02d}" if at.minute else f"{hour}"


class HerReminders:
    """KS5: on `SchoolJobs.reminders`; asked through `HerTalk` (an intent)."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.db = jobs.db

    def intent(self, child: Child, plain: str) -> str | None:
        found = ASK.match(plain)
        if found is None:
            return None
        if not self.jobs.children.has_grant(child.id, "own_reminders"):
            return "A grown-up can turn on reminders for you."
        rest, scope = said_scope(found.group(1).strip())  # KT2: ", just for me"
        when = WHEN.search(rest)
        if when is None:
            return "When? Say it with a time, like 'after school' or 'at 5'."
        words = rest[: when.start()].strip()
        settings = self.jobs.store.household(SchoolSettings)
        now = clock.now().astimezone(self.jobs.zone())
        due = when_from(when.group(1), now, settings.school_out_time)
        if not words or due is None:
            return "When? Say it with a time, like 'after school' or 'at 5'."
        self.db.execute(
            "INSERT INTO child_reminders (child_id, words, due_at, made_at, privacy_scope) "
            "VALUES (?, ?, ?, ?, ?)",
            (child.id, words, due.isoformat(), clock.now().isoformat(),
             scope or self.jobs.scope_for(child.id, "reminders")),
        )  # fmt: skip
        day = "" if due.date() == now.date() else " tomorrow"
        return f'Okay. I\'ll show you "{words}" on the wall{day} at {_clock(due)}.'

    def _of(self, row: dict) -> HerReminder:  # type: ignore[type-arg]
        return HerReminder(
            row["id"], row["child_id"], row["words"], datetime.fromisoformat(row["due_at"]),
            row["done_at"] is not None,
        )  # fmt: skip

    def today(self, child_id: int, audience: str = EVERYONE) -> list[HerReminder]:
        """Hers today, for her column: the ones still to come and the ones showing, that
        `audience` may see (KT1: the wall is the family's)."""
        now = clock.now().astimezone(self.jobs.zone())
        start = datetime.combine(now.date(), time(0), now.tzinfo)
        end = start + timedelta(days=1)
        rows = self.db.query(
            "SELECT * FROM child_reminders WHERE child_id = ? AND done_at IS NULL AND "
            f"{scope_sql(audience)} ORDER BY due_at, id",
            (child_id,),
        )
        found = [self._of(r) for r in rows]
        return [r for r in found if start <= r.due_at < end and r.due_at + SHOWN_FOR > now]

    def showing(self) -> list[HerReminder]:
        """The ones due now, for the wall's alerts: from their time for half an hour."""
        now = clock.now()
        rows = self.db.query(  # KT1: on the wall, only the family's
            f"SELECT * FROM child_reminders WHERE done_at IS NULL AND {scope_sql(EVERYONE)}"
        )
        found = [self._of(r) for r in rows]
        kids = {c.id for c in self.jobs.wall_children()}
        return sorted(
            (r for r in found if r.child_id in kids and r.due_at <= now < r.due_at + SHOWN_FOR),
            key=lambda r: r.due_at,
        )

    def got_it(self, reminder_id: int) -> None:
        self.db.execute(
            "UPDATE child_reminders SET done_at = ? WHERE id = ? AND done_at IS NULL",
            (clock.now().isoformat(), reminder_id),
        )
