"""A calendar file (iCalendar, RFC 5545) as events, with the repeating ones worked out (IN10a).

Calendar links use it, and CalDAV will (IN9a). `icalendar` reads the file, its time zones and
Windows' names for them; `recurring-ical-events` works out the dates: skipped ones, extra ones,
and one that was moved or changed. A time with no zone is the household's.

A file comes from outside, so it can't be allowed to keep Themi busy: there are limits on the
events in it, how often one repeats and how many dates it has. Past one, what could be read is
kept and `Read.cut` says so. A rule can still be written to take hours (one that never comes
true), so `read_apart` reads the file in a process of its own, which is stopped when it takes
too long and never holds up a chat.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sys
from collections.abc import Iterable
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events

from themi.calendars.event import Event, make, occurrence

log = logging.getLogger(__name__)

MAX_EVENTS = 5000  # in one file, each series counted once
MAX_SERIES = 500  # of them that repeat
MAX_DATES = 1000  # of one that repeats
MAX_STEPS = 20_000  # from its first date to the last asked for: about 55 years of days
MAX_WORDS = 20_000  # of a description, before it's shortened to what's kept
MAX_SECONDS = 60  # for all of it, on a small computer
MAX_MEMORY = 1024**3
STEP = {"DAILY": 1, "WEEKLY": 7, "MONTHLY": 28, "YEARLY": 365}  # days; oftener isn't an event

When = datetime | date


@dataclass(frozen=True)
class Read:
    events: tuple[Event, ...]
    name: str = ""  # what the file calls itself
    every: timedelta | None = None  # how often it says to read it again
    cut: bool = False  # there was more in it than Themi reads


class NotACalendar(ValueError):
    """The file isn't one Themi can read."""


async def read_apart(data: bytes, since: datetime, until: datetime, tz: ZoneInfo) -> Read:
    """`read`, in its own process."""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-P", "-m", "themi.calendars.ics",
        since.isoformat(), until.isoformat(), str(tz),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,  # it could quote the file
    )  # fmt: skip
    try:
        async with asyncio.timeout(MAX_SECONDS):
            said, _ = await process.communicate(data)
    except TimeoutError:
        raise NotACalendar("it took too long to read") from None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode != 0:
        raise NotACalendar("not a calendar")
    return _heard(json.loads(said))


def read(data: bytes, since: datetime, until: datetime, tz: ZoneInfo) -> Read:
    """Everything between `since` and `until`."""
    try:
        files = icalendar.Calendar.from_ical(data, multiple=True)
    except Exception as exc:  # the library raises many kinds, and quotes the file in them
        raise NotACalendar(f"not a calendar ({type(exc).__name__})") from None
    files = [f for f in files if f.name == "VCALENDAR"]
    if not files:
        raise NotACalendar("no calendar in it")
    events: list[Event] = []
    cut, count, repeating = False, 0, 0
    for file in files:
        for series in _by_uid(file.walk("VEVENT")):
            repeats = any("RRULE" in e or "RDATE" in e for e in series)
            count, repeating = count + 1, repeating + repeats
            if count > MAX_EVENTS or repeating > MAX_SERIES:
                cut = True
                break
            try:
                found, short = _dates(file, series, repeats, since, until, tz)
            except Exception as exc:  # one event written badly leaves the others
                log.info("Left out an event of a calendar file (%s)", type(exc).__name__)
                continue
            events += found
            cut = cut or short
    first = files[0]
    return Read(tuple(events), _text(first, "X-WR-CALNAME")[:100], _every(first), cut)


def _by_uid(events: Iterable[Any]) -> list[list[Any]]:
    """Each event with the dates of it that were changed, which have its UID."""
    found: dict[object, list[Any]] = {}
    for number, event in enumerate(events):
        found.setdefault(_text(event, "UID") or number, []).append(event)
    return list(found.values())


def _dates(
    file: Any, series: list[Any], repeats: bool, since: datetime, until: datetime, tz: ZoneInfo
) -> tuple[list[Event], bool]:
    cut = False
    if repeats and not all(_bearable(e, until) for e in series):
        # Only the date it starts on, without its rule
        cut = True
        for event in series:
            for line in ("RRULE", "RDATE", "EXDATE"):
                event.pop(line, None)
    alone = icalendar.Calendar()
    if "X-WR-TIMEZONE" in file:  # Google's: the zone its times in UTC are meant in
        alone.add("X-WR-TIMEZONE", file["X-WR-TIMEZONE"])
    for event in series:
        alone.add_component(event)
    out: list[Event] = []
    for one in recurring_ical_events.of(alone).between(since, until):
        event = _event(one, repeats, tz)
        if event is None:
            continue
        if len(out) >= MAX_DATES:
            return out, True
        out.append(event)
    return out, cut


def _bearable(event: Any, until: datetime) -> bool:
    """Whether its dates can be worked out in reasonable time."""
    rules, extra = _all(event, "RRULE"), _all(event, "RDATE")
    if len(rules) > 1 or sum(len(getattr(r, "dts", ())) for r in extra) > MAX_DATES:
        return False
    for rule in rules:
        step = STEP.get(str((rule.get("FREQ") or [""])[0]).upper())
        times = 1
        for part in ("BYHOUR", "BYMINUTE", "BYSECOND"):
            times *= max(1, len(rule.get(part) or []))
        if step is None or times > 1:
            return False
        starts = event["DTSTART"].dt
        days = (until.date() - _day(starts)).days
        if days // step > MAX_STEPS:
            return False
    return True


def _event(one: Any, repeats: bool, tz: ZoneInfo) -> Event | None:
    if _text(one, "STATUS").upper() == "CANCELLED":
        return None
    starts = one["DTSTART"].dt
    ends = one["DTEND"].dt if "DTEND" in one else None
    if ends is None:
        length = one["DURATION"].dt if "DURATION" in one else None
        ends = starts + (length or (timedelta(0) if isinstance(starts, datetime) else ONE_DAY))
    uid = _text(one, "UID")
    first = one["RECURRENCE-ID"].dt if "RECURRENCE-ID" in one else starts
    occurs = _zoned(first, tz) if repeats or "RECURRENCE-ID" in one else None
    known = hashlib.sha256((uid or f"{_text(one, 'SUMMARY')}|{starts}").encode()).hexdigest()[:20]
    free = (
        _text(one, "TRANSP").upper() == "TRANSPARENT"
        or _text(one, "X-MICROSOFT-CDO-BUSYSTATUS").upper() == "FREE"
    )
    return make(
        f"{known}_{occurrence(occurs)}" if occurs is not None else known,
        _text(one, "SUMMARY"),
        starts,
        ends,
        tz,
        uid=uid,
        occurs=occurs,
        place=_text(one, "LOCATION"),
        notes=_text(one, "DESCRIPTION")[:MAX_WORDS],
        free=free,
        guests=max(0, len(_all(one, "ATTENDEE")) - 1),  # one of them is whose calendar it is
        repeats=repeats,
        private=_text(one, "CLASS").upper() in ("PRIVATE", "CONFIDENTIAL"),
    )


ONE_DAY = timedelta(days=1)


def _day(when: When) -> date:
    return when.date() if isinstance(when, datetime) else when


def _zoned(when: When, tz: ZoneInfo) -> When:
    if not isinstance(when, datetime):
        return when
    return (when if when.tzinfo is not None else when.replace(tzinfo=tz)).astimezone(UTC)


def _all(event: Any, name: str) -> list[Any]:
    found = event.get(name)
    if found is None:
        return []
    return list(found) if isinstance(found, list) else [found]


def _text(event: Any, name: str) -> str:
    found = _all(event, name)
    return str(found[0]).strip() if found else ""


def _every(file: Any) -> timedelta | None:
    """REFRESH-INTERVAL (RFC 7986), or the name Outlook gave it first."""
    for name in ("REFRESH-INTERVAL", "X-PUBLISHED-TTL"):
        found = _all(file, name)
        if not found:
            continue
        length = getattr(found[0], "dt", None)
        if length is None:
            try:
                length = icalendar.vDuration.from_ical(str(found[0]))
            except ValueError:
                continue
        if isinstance(length, timedelta) and length > timedelta(0):
            return length
    return None


# ----- in its own process -------------------------------------------------------------------

KEPT = tuple(f.name for f in fields(Event) if f.name != "original")
TIMES = ("starts", "ends")


def _said(found: Read) -> dict[str, Any]:
    return {
        "events": [
            {k: getattr(e, k).isoformat() if k in TIMES else getattr(e, k) for k in KEPT}
            for e in found.events
        ],
        "name": found.name,
        "every": found.every.total_seconds() if found.every is not None else None,
        "cut": found.cut,
    }


def _heard(said: dict[str, Any]) -> Read:
    events = tuple(Event(**_with_times(e)) for e in said["events"])
    every = said["every"]
    return Read(
        events, said["name"], timedelta(seconds=every) if every is not None else None, said["cut"]
    )


def _with_times(event: dict[str, Any]) -> dict[str, Any]:
    return event | {k: datetime.fromisoformat(event[k]) for k in TIMES}


def _limit_memory() -> None:
    try:
        import resource
    except ImportError:  # Windows
        return
    resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))


if __name__ == "__main__":
    _limit_memory()
    since, until, zone = sys.argv[1:4]
    try:
        found = read(
            sys.stdin.buffer.read(),
            datetime.fromisoformat(since),
            datetime.fromisoformat(until),
            ZoneInfo(zone),
        )
    except NotACalendar:
        sys.exit(2)
    json.dump(_said(found), sys.stdout)
