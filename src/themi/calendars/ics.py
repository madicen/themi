"""A calendar file (iCalendar, RFC 5545) as events, with the repeating ones worked out (IN10a).

Calendar links use it, and CalDAV (IN9a), which has a file for each event. `icalendar` reads the
file, its time zones and Windows' names for them; `recurring-ical-events` works out the dates:
skipped ones, extra ones, and one that was moved or changed. A time with no zone is the
household's.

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
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events

from themi.calendars.event import VIDEO, Event, make, occurrence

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


MARK = "X-THEMI-MARK"  # what Themi made an event for; believed only on a calendar of theirs


@dataclass(frozen=True)
class File:
    """IN9a: one event at a CalDAV server, with every date of it."""

    name: str  # its address in its calendar, which its events' ids start with
    text: str
    version: str = ""


def event_id(name: str, occurs: str) -> str:
    return f"{name}#{occurs}" if occurs else name


async def read_apart(data: bytes, since: datetime, until: datetime, tz: ZoneInfo) -> Read:
    """`read`, in its own process."""
    return await _apart(data, since, until, tz, "one")


async def read_files_apart(
    files: Sequence[File], since: datetime, until: datetime, tz: ZoneInfo, mine: Collection[str]
) -> Read:
    """`read_files`, in its own process."""
    if not files:
        return Read(())
    asked = {"files": [[f.name, f.text, f.version] for f in files], "mine": sorted(mine)}
    return await _apart(json.dumps(asked).encode(), since, until, tz, "files")


async def find_apart(file: File, occurs: str, tz: ZoneInfo, mine: Collection[str]) -> Event | None:
    """`find`, in its own process."""
    asked = {
        "files": [[file.name, file.text, file.version]], "mine": sorted(mine), "occurs": occurs,
    }  # fmt: skip
    at = _start_of(occurs, tz) if occurs else datetime(2000, 1, 1, tzinfo=UTC)  # not looked at
    found = await _apart(json.dumps(asked).encode(), at, at, tz, "find")
    return found.events[0] if found.events else None


async def _apart(data: bytes, since: datetime, until: datetime, tz: ZoneInfo, how: str) -> Read:
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-P", "-m", "themi.calendars.ics",
        since.isoformat(), until.isoformat(), str(tz), how,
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
            repeats = _repeat(series)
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


def read_files(
    files: Sequence[File], since: datetime, until: datetime, tz: ZoneInfo, mine: Collection[str]
) -> Read:
    """The events of many files between `since` and `until`. `mine`: the person's addresses, which
    tell whose event it is and whether they declined."""
    events: list[Event] = []
    cut, repeating = len(files) > MAX_EVENTS, 0
    for file in files[:MAX_EVENTS]:
        try:
            calendar, series = _series(file)
            repeats = _repeat(series)
            repeating += repeats
            if repeating > MAX_SERIES:
                cut = True
                break
            found, short = _dates(calendar, series, repeats, since, until, tz, file, mine)
        except Exception as exc:  # one written badly leaves the others
            log.info("Left out a calendar event's file (%s)", type(exc).__name__)
            continue
        events += found
        cut = cut or short
    return Read(tuple(events), cut=cut)


def find(file: File, occurs: str, tz: ZoneInfo, mine: Collection[str]) -> Event | None:
    """One event of a file: the event itself (a series as a whole), or one date of it."""
    calendar, series = _series(file)
    repeats = _repeat(series)
    if not occurs:
        main = next((e for e in series if "RECURRENCE-ID" not in e), series[0])
        return _event(main, repeats, tz, file, mine, whole=True)
    for event in series:
        if "RECURRENCE-ID" in event and occurrence(_zoned(event["RECURRENCE-ID"].dt, tz)) == occurs:
            return _event(event, repeats, tz, file, mine)
    start = _start_of(occurs, tz)
    found, _ = _dates(calendar, series, repeats, start, start + MINUTE, tz, file, mine)
    return next((e for e in found if e.occurs == occurs), None)


def _series(file: File) -> tuple[Any, list[Any]]:
    calendar = icalendar.Calendar.from_ical(file.text)
    series = list(calendar.walk("VEVENT"))
    if not series:
        raise NotACalendar("no event in it")
    return calendar, series


def _repeat(series: list[Any]) -> bool:
    return any("RRULE" in e or "RDATE" in e or "RECURRENCE-ID" in e for e in series)


def _start_of(occurs: str, tz: ZoneInfo) -> datetime:
    when = datetime.fromisoformat(occurs)
    return when if when.tzinfo is not None else when.replace(tzinfo=tz)


MINUTE = timedelta(minutes=1)


def _by_uid(events: Iterable[Any]) -> list[list[Any]]:
    """Each event with the dates of it that were changed, which have its UID."""
    found: dict[object, list[Any]] = {}
    for number, event in enumerate(events):
        found.setdefault(_text(event, "UID") or number, []).append(event)
    return list(found.values())


def _dates(
    file: Any,
    series: list[Any],
    repeats: bool,
    since: datetime,
    until: datetime,
    tz: ZoneInfo,
    known: File | None = None,
    mine: Collection[str] = (),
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
        event = _event(one, repeats, tz, known, mine)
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


def _event(
    one: Any,
    repeats: bool,
    tz: ZoneInfo,
    file: File | None = None,
    mine: Collection[str] = (),
    *,
    whole: bool = False,  # the series itself, not a date of it
) -> Event | None:
    if _text(one, "STATUS").upper() == "CANCELLED":
        return None
    starts = one["DTSTART"].dt
    ends = one["DTEND"].dt if "DTEND" in one else None
    if ends is None:
        length = one["DURATION"].dt if "DURATION" in one else None
        ends = starts + (length or (timedelta(0) if isinstance(starts, datetime) else ONE_DAY))
    uid = _text(one, "UID")
    first = one["RECURRENCE-ID"].dt if "RECURRENCE-ID" in one else starts
    # The library gives every date a RECURRENCE-ID, also of an event that doesn't repeat
    occurs = _zoned(first, tz) if repeats and not whole else None
    known = hashlib.sha256((uid or f"{_text(one, 'SUMMARY')}|{starts}").encode()).hexdigest()[:20]
    free = (
        _text(one, "TRANSP").upper() == "TRANSPARENT"
        or _text(one, "X-MICROSOFT-CDO-BUSYSTATUS").upper() == "FREE"
    )
    date_of = occurrence(occurs) if occurs is not None else ""
    guests = _all(one, "ATTENDEE")
    others = [g for g in guests if _address(g) not in mine]
    text = _text(one, "DESCRIPTION")[:MAX_WORDS]
    return make(
        event_id(file.name, date_of)
        if file is not None
        else f"{known}_{date_of}"
        if date_of
        else known,
        _text(one, "SUMMARY"),
        starts,
        ends,
        tz,
        uid=uid,
        occurs=occurs,
        place=_text(one, "LOCATION"),
        notes=text,
        call_link="CONFERENCE" in one
        or "X-GOOGLE-CONFERENCE" in one
        or bool(VIDEO.search(_text(one, "URL"))),
        free=free,
        # In a link's file it isn't known which of them is whose calendar it is
        guests=len(others) if file is not None else max(0, len(guests) - 1),
        organizes=file is None
        or "ORGANIZER" not in one
        or _address(_all(one, "ORGANIZER")[0]) in mine,
        repeats=repeats,
        mark=(_text(one, MARK) or None) if file is not None else None,
        declined=any(
            _address(g) in mine and str(g.params.get("PARTSTAT", "")).upper() == "DECLINED"
            for g in guests
        ),
        version=file.version if file is not None else "",
        description=text if file is not None else "",
        private=_text(one, "CLASS").upper() in ("PRIVATE", "CONFIDENTIAL"),
    )


def _address(person: Any) -> str:
    return str(person).strip().lower().removeprefix("mailto:")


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
    since, until = (datetime.fromisoformat(at) for at in sys.argv[1:3])
    zone, how = ZoneInfo(sys.argv[3]), sys.argv[4]
    data = sys.stdin.buffer.read()
    try:
        if how == "one":
            found = read(data, since, until, zone)
        else:
            asked = json.loads(data)
            files = [File(*f) for f in asked["files"]]
            if how == "files":
                found = read_files(files, since, until, zone, asked["mine"])
            else:
                one = find(files[0], asked["occurs"], zone, asked["mine"])
                found = Read((one,) if one is not None else ())
    except NotACalendar:
        sys.exit(2)
    json.dump(_said(found), sys.stdout)
