"""A repeating event whole, in Themi's own shape (IN9d): its rule, the dates skipped or added, and
the ones changed. It's what a series is carried in from one calendar service to another.

What can't be carried as it is makes a `CalendarError`, so a series is moved right or not at all:
two rules at once, a time zone nobody else would know, one change meant for every later date.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import icalendar

from themi.calendars.event import Draft, When, occurrence
from themi.calendars.service import CalendarError, EventNotFound


@dataclass(frozen=True)
class ChangedDate:
    occurs: When  # when it was first meant to start
    event: Draft


@dataclass(frozen=True)
class Series:
    id: str  # of all of it, at its service
    first: Draft  # its first date; a time is in the zone the series keeps
    rule: str = ""  # "FREQ=WEEKLY;BYDAY=TU"; empty when it's only a list of dates
    extra: tuple[When, ...] = ()
    skipped: tuple[When, ...] = ()
    changed: tuple[ChangedDate, ...] = ()
    guests: int = 0  # on any date of it
    organizes: bool = True

    @property
    def zone(self) -> ZoneInfo | None:
        """The time zone it repeats in; None when it's all day."""
        starts = self.first.starts
        return known_zone(starts) if isinstance(starts, datetime) else None


def known_zone(when: datetime) -> ZoneInfo:
    if when.tzinfo is UTC:
        return ZoneInfo("UTC")
    if isinstance(when.tzinfo, ZoneInfo) and when.tzinfo.key:
        return when.tzinfo
    raise CalendarError("its time zone isn't one another calendar would know")


def zoned(when: When, tz: ZoneInfo) -> When:
    """A time without a zone is the household's."""
    if not isinstance(when, datetime):
        return when
    if when.tzinfo is None:
        return when.replace(tzinfo=tz)
    return when.replace(tzinfo=known_zone(when))


def repeating(
    event: Any, first: When, tz: ZoneInfo
) -> tuple[str, tuple[When, ...], tuple[When, ...]]:
    """The rule of a calendar file's event, the dates added to it and the ones skipped."""
    rules = _all(event, "RRULE")
    if len(rules) > 1 or "EXRULE" in event:
        raise CalendarError("it repeats by more than one rule")
    rule = _rule(rules[0], first, tz) if rules else ""
    extra, skipped = (
        tuple(_like(x.dt, first, tz) for each in _all(event, name) for x in each.dts)
        for name in ("RDATE", "EXDATE")
    )
    if not rule and not extra:
        raise CalendarError("it doesn't repeat")
    return rule, extra, skipped


def from_lines(
    lines: Iterable[str], first: When, tz: ZoneInfo
) -> tuple[str, tuple[When, ...], tuple[When, ...]]:
    """`repeating`, for a service that writes them as a calendar file's lines."""
    text = "\r\n".join(("BEGIN:VEVENT", *lines, "END:VEVENT", ""))
    try:
        event = icalendar.Event.from_ical(text)
    except Exception as exc:  # the library raises many kinds
        raise CalendarError(f"its rule can't be read ({type(exc).__name__})") from None
    return repeating(event, first, tz)


def as_lines(series: Series) -> list[str]:
    lines = [f"RRULE:{series.rule}"] if series.rule else []
    for name, dates in (("RDATE", series.extra), ("EXDATE", series.skipped)):
        for when in dates:
            if isinstance(when, datetime):
                lines.append(f"{name}:{stamp(when)}")
            else:
                lines.append(f"{name};VALUE=DATE:{stamp(when)}")
    return lines


def stamp(when: When) -> str:
    if isinstance(when, datetime):
        return when.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return when.strftime("%Y%m%d")


def same(one: Series, other: Series) -> bool:
    """Whether a copy came out as the series is."""
    return _said(one) == _said(other)


def _said(series: Series) -> tuple[Any, ...]:
    # A service may leave out what a rule says by default, or put its parts in another order
    parts = {p for p in series.rule.upper().split(";") if p != "INTERVAL=1" and "WKST=" not in p}
    return (
        _event_said(series.first), str(series.zone), parts,
        {occurrence(w) for w in series.extra}, {occurrence(w) for w in series.skipped},
        {occurrence(c.occurs): _event_said(c.event) for c in series.changed},
    )  # fmt: skip


def _event_said(event: Draft) -> tuple[str, ...]:
    return (
        " ".join(event.title.split()), " ".join(event.place.split()),
        occurrence(event.starts), occurrence(event.ends),
    )  # fmt: skip


def _rule(rule: Any, first: When, tz: ZoneInfo) -> str:
    rule = icalendar.vRecur(rule)
    if until := rule.get("UNTIL"):
        last = until[0] if isinstance(until, list) else until
        if isinstance(first, datetime):
            if not isinstance(last, datetime):
                last = first.replace(
                    year=last.year, month=last.month, day=last.day, hour=23, minute=59, second=59
                )
            rule["UNTIL"] = [(last if last.tzinfo else last.replace(tzinfo=tz)).astimezone(UTC)]
        elif isinstance(last, datetime):
            rule["UNTIL"] = [last.date()]
    return rule.to_ical().decode()


def _like(when: Any, first: When, tz: ZoneInfo) -> When:
    """A date of the series, as its first is: a day for one that's all day, else a time."""
    if not isinstance(when, date):
        raise CalendarError("it has added dates of another length")
    if not isinstance(first, datetime):
        return when.date() if isinstance(when, datetime) else when
    if not isinstance(when, datetime):
        return first.replace(year=when.year, month=when.month, day=when.day)
    return when.replace(tzinfo=tz) if when.tzinfo is None else when


def _all(event: Any, name: str) -> list[Any]:
    found = event.get(name)
    if found is None:
        return []
    return list(found) if isinstance(found, list) else [found]


# ----- a calendar file ------------------------------------------------------------------------


def of_file(id: str, main: Any, dates: list[Any], tz: ZoneInfo, mine: Iterable[str]) -> Series:
    """A series from its file's main event and the dates of it that were changed."""
    if main is None:
        raise EventNotFound("the series isn't in its file, only dates of it")
    own = set(mine)
    first = _draft(main, tz)
    rule, extra, skipped = repeating(main, first.starts, tz)
    changed: list[ChangedDate] = []
    for each in dates:
        when = each["RECURRENCE-ID"]
        if "RANGE" in when.params:
            raise CalendarError("a change to it is meant for every later date")
        occurs = _like(when.dt, first.starts, tz)
        if str(each.get("STATUS", "")).upper() == "CANCELLED":
            skipped = (*skipped, occurs)
        else:
            changed.append(ChangedDate(occurs, _draft(each, tz)))
    every = (main, *dates)
    return Series(
        id, first, rule, extra, skipped, tuple(changed),
        max(sum(_address(a) not in own for a in _all(e, "ATTENDEE")) for e in every),
        all("ORGANIZER" not in e or _address(_all(e, "ORGANIZER")[0]) in own for e in every),
    )  # fmt: skip


def _draft(event: Any, tz: ZoneInfo) -> Draft:
    starts = event["DTSTART"].dt
    if "DTEND" in event:
        ends = event["DTEND"].dt
    elif "DURATION" in event:
        ends = starts + event["DURATION"].dt
    else:
        ends = starts if isinstance(starts, datetime) else date.fromordinal(starts.toordinal() + 1)
    return Draft(
        str(event.get("SUMMARY", "")),
        zoned(starts, tz),
        zoned(ends, tz),
        place=str(event.get("LOCATION", "")),
        notes=str(event.get("DESCRIPTION", "")),
        free=str(event.get("TRANSP", "")).upper() == "TRANSPARENT",
        private=str(event.get("CLASS", "")).upper() in ("PRIVATE", "CONFIDENTIAL"),
    )


def _address(person: Any) -> str:
    return str(person).strip().lower().removeprefix("mailto:")
