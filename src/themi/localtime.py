"""The family's local time, and each member's quiet hours and busy times within it.

Everything is stored in UTC; anything a person experiences (quiet hours,
"today", dinner time) is decided in the family's timezone.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from themi.accounts.models import Member


def to_local(moment: datetime, timezone: str) -> datetime:
    return moment.astimezone(ZoneInfo(timezone))


def to_utc_iso(moment: datetime) -> str:
    """The one way timestamps are written, so stored strings compare correctly."""
    return moment.astimezone(UTC).isoformat()


def start_of_local_day(moment: datetime, timezone: str) -> datetime:
    local = to_local(moment, timezone)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def member_day(member: object, moment: datetime, timezone: str | ZoneInfo) -> date:
    """F34j: the day it is for this person: the local date, still the day before until
    their day ends (`Member.day_ends`, an hour after midnight; 0 is midnight)."""
    zone = timezone if isinstance(timezone, ZoneInfo) else ZoneInfo(timezone)
    hours = int(getattr(member, "day_ends", 0) or 0)
    return (moment.astimezone(zone) - timedelta(hours=hours)).date()


def member_day_start(member: object, day: date, timezone: str | ZoneInfo) -> datetime:
    """When that day began for this person (midnight, or their rollover hour)."""
    zone = timezone if isinstance(timezone, ZoneInfo) else ZoneInfo(timezone)
    hours = int(getattr(member, "day_ends", 0) or 0)
    return datetime(day.year, day.month, day.day, hours, tzinfo=zone)


def household_day(members: Sequence[object], moment: datetime, timezone: str | ZoneInfo) -> date:
    """F65l: the household's day: the earliest of its members' days, so it isn't over
    until everyone's day has ended (the latest rollover). The local date with nobody."""
    zone = timezone if isinstance(timezone, ZoneInfo) else ZoneInfo(timezone)
    return min(
        (member_day(m, moment, zone) for m in members), default=moment.astimezone(zone).date()
    )


def latest_rollover(members: Sequence[object]) -> int:
    """F65l: the hour after midnight the household's day ends (the latest Day ends)."""
    return max((int(getattr(m, "day_ends", 0) or 0) for m in members), default=0)


def _at(local_day: datetime, clock_time: time) -> datetime:
    return local_day.replace(
        hour=clock_time.hour, minute=clock_time.minute, second=0, microsecond=0
    )


def in_quiet_hours(member: Member, moment: datetime, timezone: str) -> bool:
    start, end = member.quiet_start, member.quiet_end
    if start == end:
        return False  # no quiet hours
    now = to_local(moment, timezone).time()
    if start < end:  # e.g. 13:00 to 15:00
        return start <= now < end
    return now >= start or now < end  # overnight, e.g. 21:30 to 08:00


def quiet_hours_end(member: Member, moment: datetime, timezone: str) -> datetime:
    """When the current quiet stretch ends; `moment` itself if it's not quiet now."""
    if not in_quiet_hours(member, moment, timezone):
        return moment
    local = to_local(moment, timezone)
    end_today = _at(local, member.quiet_end)
    return end_today if end_today > local else end_today + timedelta(days=1)


def in_busy_time(member: Member, moment: datetime, timezone: str) -> bool:
    local = to_local(moment, timezone)
    return any(busy.covers(local) for busy in member.busy_times)


def free_from(
    member: Member,
    moment: datetime,
    timezone: str,
    blocks: Sequence[tuple[datetime, datetime]] = (),
) -> datetime:
    """The first moment at or after `moment` outside quiet hours, busy times and `blocks`
    (busy events from their calendar).

    One can run into another, so this keeps stepping to the end of whatever covers the
    moment until nothing does.
    """
    when = moment
    for _ in range(2 * (len(member.busy_times) + len(blocks)) + 2):
        after_quiet = quiet_hours_end(member, when, timezone)
        local = to_local(after_quiet, timezone)
        covering = [b for b in member.busy_times if b.covers(local)]
        step = _at(local, max(b.end for b in covering)) if covering else after_quiet
        in_event = [end for start, end in blocks if start <= step < end]
        if in_event:
            step = max(in_event)
        if step == when:
            return when
        when = step
    return when


def quiet_hours_start(member: Member, moment: datetime, timezone: str) -> datetime:
    """When the current quiet stretch began; `moment` itself if it's not quiet now."""
    if not in_quiet_hours(member, moment, timezone):
        return moment
    local = to_local(moment, timezone)
    start_today = _at(local, member.quiet_start)
    return start_today if start_today <= local else start_today - timedelta(days=1)


def free_until(
    member: Member,
    moment: datetime,
    timezone: str,
    blocks: Sequence[tuple[datetime, datetime]] = (),
) -> datetime:
    """Where the free time before `moment` ends: `moment` if it's free, else the start of
    the quiet hours, busy time or calendar block covering it, stepping back through any
    that run into each other (F20c: a deadline that falls inside one)."""
    when = moment
    for _ in range(2 * (len(member.busy_times) + len(blocks)) + 2):
        if free_from(member, when, timezone, blocks) == when:
            return when if when == moment else when + _MINUTE
        local = to_local(quiet_hours_start(member, when, timezone), timezone)
        covering = [b for b in member.busy_times if b.covers(local)]
        start = _at(local, min(b.start for b in covering)) if covering else local
        in_event = [s for s, end in blocks if s <= start < end]
        when = (min(in_event) if in_event else start) - _MINUTE
    return when


_MINUTE = timedelta(minutes=1)


def next_waking_start(member: Member, moment: datetime, timezone: str) -> datetime:
    """The end of the member's next quiet stretch: tomorrow's start of day for them."""
    local = to_local(moment, timezone)
    candidate = _at(local, member.quiet_end)
    while candidate <= local:
        candidate += timedelta(days=1)
    return candidate


def time_words(moment: time | None) -> str:
    """A time of day as people say it: "10 pm", "7:30 am" (W4's summaries)."""
    if moment is None:
        return ""
    hour = moment.hour % 12 or 12
    minutes = f":{moment.minute:02d}" if moment.minute else ""
    return f"{hour}{minutes} {'am' if moment.hour < 12 else 'pm'}"
