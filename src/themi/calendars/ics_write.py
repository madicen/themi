"""Writing an event's file for a CalDAV server (IN9b): a new one, a change to one, one date of a
series changed or taken out.

A change keeps everything in the file that it doesn't name: guests, reminders, and whatever the
person's app puts there. Times keep the file's own way of writing them, with its time zone.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import icalendar

from themi.calendars.event import Change, Draft, When, occurrence
from themi.calendars.ics import MARK
from themi.calendars.series import Series, of_file
from themi.calendars.service import CalendarError, EventNotFound

MAKER = "-//Themi//Themi//EN"
SERIES_TIMES = "the times of a series that has had dates changed are left alone"


def new_file(uid: str, draft: Draft, now: datetime, sequence: int = 0) -> bytes:
    calendar = icalendar.Calendar()
    calendar.add("PRODID", MAKER)
    calendar.add("VERSION", "2.0")
    event = icalendar.Event()
    event.add("UID", uid)
    event.add("DTSTAMP", now.astimezone(UTC))
    event.add("SEQUENCE", sequence)
    event.add("SUMMARY", draft.title)
    event.add("DTSTART", _plain(draft.starts))
    event.add("DTEND", _plain(draft.ends))
    if draft.place:
        event.add("LOCATION", draft.place)
    if draft.notes:
        event.add("DESCRIPTION", draft.notes)
    if draft.free:
        event.add("TRANSP", "TRANSPARENT")
    if draft.private:
        event.add("CLASS", "PRIVATE")
    if draft.mark:
        event.add(MARK, draft.mark)
    calendar.add_component(event)
    return calendar.to_ical()


def new_series(uid: str, series: Series, now: datetime, sequence: int = 0) -> bytes:
    """IN9d. Its times are written in the zone it repeats in, which the file then describes, so
    it keeps its hour when the clocks change."""
    calendar = icalendar.Calendar()
    calendar.add("PRODID", MAKER)
    calendar.add("VERSION", "2.0")
    main = _whole(uid, series.first, now, sequence)
    if series.rule:
        main.add("RRULE", icalendar.vRecur.from_ical(series.rule))
    for name, dates in (("RDATE", series.extra), ("EXDATE", series.skipped)):
        for when in dates:
            main.add(name, _in_zone(when, series))
    calendar.add_component(main)
    for each in series.changed:
        event = _whole(uid, each.event, now, sequence)
        event.add("RECURRENCE-ID", _in_zone(each.occurs, series))
        calendar.add_component(event)
    calendar.add_missing_timezones()
    return calendar.to_ical()


def series_written_whole(text: str, series: Series, now: datetime) -> bytes:
    _, main, dates = _parts(text)
    there = main or dates[0]
    return new_series(str(there.get("UID", "")), series, now, int(there.get("SEQUENCE", 0)) + 1)


def series_of(name: str, text: str, tz: ZoneInfo, mine: Iterable[str]) -> Series:
    _, main, dates = _parts(text)
    return of_file(name, main, dates, tz, mine)


def _whole(uid: str, draft: Draft, now: datetime, sequence: int) -> Any:
    """One event of a series' file, its times in their own zone."""
    event: Any = icalendar.Event()
    event.add("UID", uid)
    event.add("DTSTAMP", now.astimezone(UTC))
    event.add("SEQUENCE", sequence)
    event.add("SUMMARY", draft.title)
    event.add("DTSTART", _utc_or_zone(draft.starts))
    event.add("DTEND", _utc_or_zone(draft.ends))
    for name, value in (("LOCATION", draft.place), ("DESCRIPTION", draft.notes)):
        if value:
            event.add(name, value)
    if draft.free:
        event.add("TRANSP", "TRANSPARENT")
    if draft.private:
        event.add("CLASS", "PRIVATE")
    return event


def _in_zone(when: When, series: Series) -> When:
    if isinstance(when, datetime) and series.zone is not None:
        return _utc_or_zone(when.astimezone(series.zone))
    return when


def _utc_or_zone(when: When) -> When:
    """UTC is written with a Z, never as a zone of that name."""
    if isinstance(when, datetime) and str(when.tzinfo) == "UTC":
        return when.astimezone(UTC)
    return when


def written_whole(text: str, draft: Draft, now: datetime) -> bytes:
    """A file that's there already, as `draft` says instead, still the same event."""
    _, main, _ = _parts(text)
    if main is None:
        raise CalendarError("that file is one date of someone's series")
    return new_file(str(main.get("UID", "")), draft, now, int(main.get("SEQUENCE", 0)) + 1)


def uid_of(text: str) -> str:
    _, main, dates = _parts(text)
    return str((main or dates[0]).get("UID", ""))


def changed(text: str, occurs: str, change: Change, tz: ZoneInfo, now: datetime) -> bytes:
    """`occurs`: which date of a series, or empty for the event itself or all of the series."""
    calendar, main, dates = _parts(text)
    event = main
    if occurs:
        event = next((e for e in dates if _which(e, tz) == occurs), None)
        if event is None:
            event = _one_date(main, occurs, tz)
            calendar.add_component(event)
    if event is None:
        raise EventNotFound("it isn't in its file")
    for name, value in (
        ("SUMMARY", change.title), ("LOCATION", change.place), ("DESCRIPTION", change.notes),
    ):  # fmt: skip
        if value is not None:
            event.pop(name, None)
            event.add(name, value)
    if change.times is not None:
        if event is main and any(n in event for n in ("RRULE", "RDATE")):
            _series_fits(event, dates, change.times, tz)
        like = event["DTSTART"]
        for name, when in zip(("DTSTART", "DTEND"), change.times, strict=True):
            event.pop(name, None)
            event[name] = _written(when, like, tz)
        event.pop("DURATION", None)
    _touched(event, now)
    return calendar.to_ical()


def without_date(text: str, occurs: str, tz: ZoneInfo, now: datetime) -> bytes | None:
    """The file with one date of its series taken out. None: that was all there was in it."""
    calendar, main, dates = _parts(text)
    gone = [e for e in dates if _which(e, tz) == occurs]
    calendar.subcomponents = [c for c in calendar.subcomponents if not any(c is g for g in gone)]
    if main is None:
        return calendar.to_ical() if len(dates) > len(gone) else None
    skipped = main.get("EXDATE", [])
    already = {
        _at(x.dt, tz)
        for each in (skipped if isinstance(skipped, list) else [skipped])
        for x in each.dts
    }
    if occurs not in already:
        when = icalendar.vDDDLists([_there(main, occurs, tz)])
        when.params = icalendar.Parameters(main["DTSTART"].params)
        main.add("EXDATE", when)
    _touched(main, now)
    return calendar.to_ical()


def _parts(text: str) -> tuple[Any, Any, list[Any]]:
    """The file, its main event, and the dates of it that were changed."""
    try:
        calendar: Any = icalendar.Calendar.from_ical(text)
        events = list(calendar.walk("VEVENT"))
    except Exception as exc:  # the library raises many kinds, and quotes the file in them
        raise CalendarError(f"its file can't be read ({type(exc).__name__})") from None
    main = next((e for e in events if "RECURRENCE-ID" not in e), None)
    return calendar, main, [e for e in events if e is not main]


def _one_date(main: Any, occurs: str, tz: ZoneInfo) -> Any:
    """One date of the series, to be changed apart from the rest."""
    if main is None:
        raise EventNotFound("that date isn't in its file")
    event: Any = icalendar.Event.from_ical(main.to_ical())
    for name in ("RRULE", "RDATE", "EXDATE"):
        event.pop(name, None)
    starts, there = main["DTSTART"], _there(main, occurs, tz)
    event["RECURRENCE-ID"] = _like(there, starts)
    event["DTSTART"] = _like(there, starts)
    if "DTEND" in main:
        event["DTEND"] = _like(there + (main["DTEND"].dt - starts.dt), starts)
    return event


def _there(main: Any, occurs: str, tz: ZoneInfo) -> When:
    """A date of the series, written as its first one is."""
    first = main["DTSTART"].dt
    if not isinstance(first, datetime):
        return date.fromisoformat(occurs[:10])
    when = datetime.fromisoformat(occurs)
    if first.tzinfo is None:
        return when.astimezone(tz).replace(tzinfo=None)
    return when.astimezone(first.tzinfo)


def _which(event: Any, tz: ZoneInfo) -> str:
    return _at(event["RECURRENCE-ID"].dt, tz)


def _at(when: When, tz: ZoneInfo) -> str:
    if isinstance(when, datetime) and when.tzinfo is None:
        when = when.replace(tzinfo=tz)
    return occurrence(when)


def _like(when: When, like: Any) -> Any:
    """In the form, and the time zone's name, that `like` has in the file."""
    value = icalendar.vDDDTypes(when)
    value.params = icalendar.Parameters(like.params)
    return value


def _written(when: When, like: Any, tz: ZoneInfo) -> Any:
    there = like.dt
    if not isinstance(when, datetime) or not isinstance(there, datetime):
        return icalendar.vDDDTypes(_plain(when))  # it's all day, or it was
    if there.tzinfo is None:
        return _like(when.astimezone(tz).replace(tzinfo=None), like)
    return _like(when.astimezone(there.tzinfo), like)


def _plain(when: When) -> When:
    """A time in UTC needs no time zone described in the file."""
    return when.astimezone(UTC) if isinstance(when, datetime) else when


def _series_fits(event: Any, dates: list[Any], times: tuple[When, When], tz: ZoneInfo) -> None:
    """Every date of a series moves with its first, so what's written by date would no longer
    fit: dates skipped, added or changed, a last date, or another day of the week."""
    before, after = event["DTSTART"].dt, times[0]
    same_kind = isinstance(before, datetime) == isinstance(after, datetime)
    if isinstance(before, datetime) and isinstance(after, datetime):
        after = after.astimezone(before.tzinfo or tz)
    rule = event.get("RRULE") or {}
    if (
        dates
        or any(name in event for name in ("EXDATE", "RDATE"))
        or "UNTIL" in rule
        or not same_kind
        or _day(before) != _day(after)
    ):
        raise CalendarError(SERIES_TIMES)


def _day(when: When) -> date:
    return when.date() if isinstance(when, datetime) else when


def _touched(event: Any, now: datetime) -> None:
    for name, value in (
        ("SEQUENCE", int(event.get("SEQUENCE", 0)) + 1),
        ("DTSTAMP", now.astimezone(UTC)),
        ("LAST-MODIFIED", now.astimezone(UTC)),
    ):
        event.pop(name, None)
        event.add(name, value)
