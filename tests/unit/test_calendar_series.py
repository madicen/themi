"""IN9d: a series in Themi's own shape: what's carried, and what's refused rather than carried
wrong."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from themi.calendars import CalendarError
from themi.calendars.event import Draft
from themi.calendars.ics_write import new_series, series_of
from themi.calendars.series import ChangedDate, Series, as_lines, from_lines, same

HOME = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 10, 21, 16, tzinfo=UTC)


def at(month: int, day: int, hour: int, tz: ZoneInfo = HOME) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=tz)


CHOIR = Series(
    "choir",
    Draft("Choir", at(10, 20, 19), at(10, 20, 20), place="The church", notes="Bring music"),
    "FREQ=WEEKLY;BYDAY=TU;UNTIL=20261230T075959Z",
    extra=(at(12, 25, 19),),
    skipped=(at(10, 27, 19),),
    changed=(ChangedDate(at(11, 3, 19), Draft("Choir", at(11, 3, 20), at(11, 3, 21))),),
)
BINS = Series(
    "bins",
    Draft("Bins", date(2026, 10, 21), date(2026, 10, 22), free=True),
    "FREQ=MONTHLY;COUNT=4",
    skipped=(date(2026, 11, 21),),
)


@pytest.mark.parametrize("series", [CHOIR, BINS], ids=["choir", "bins"])
def test_a_series_is_the_same_out_of_its_file(series: Series) -> None:
    text = new_series("uid-1", series, NOW).decode()
    read = series_of(series.id, text, ZoneInfo("Europe/Paris"), ["erin@fastmail.example"])
    assert same(read, series) and read.first == series.first and read.zone == series.zone
    assert not same(read, replace(series, skipped=()))
    assert not same(read, replace(series, rule="FREQ=DAILY"))


@pytest.mark.parametrize("series", [CHOIR, BINS], ids=["choir", "bins"])
def test_its_dates_as_lines_and_back(series: Series) -> None:
    rule, extra, skipped = from_lines(as_lines(series), series.first.starts, HOME)
    assert same(replace(series, rule=rule, extra=extra, skipped=skipped), series)


def test_a_last_day_becomes_a_last_moment() -> None:
    rule, _, _ = from_lines(["RRULE:FREQ=WEEKLY;UNTIL=20261124"], at(10, 20, 19), HOME)
    assert "UNTIL=20261125T075959Z" in rule  # all of the 24th, at home


@pytest.mark.parametrize(
    "lines",
    [
        ["RRULE:FREQ=WEEKLY", "RRULE:FREQ=DAILY"],
        ["RRULE:FREQ=WEEKLY", "EXRULE:FREQ=MONTHLY"],
        ["RDATE;VALUE=PERIOD:20261020T190000Z/PT2H"],
        ["EXDATE:20261020T190000Z"],
    ],
    ids=["two-rules", "a-rule-against", "a-length-of-its-own", "nothing-repeats"],
)
def test_what_cant_be_carried_is_refused(lines: list[str]) -> None:
    with pytest.raises(CalendarError):
        from_lines(lines, at(10, 20, 19), HOME)


def test_a_zone_or_a_change_nobody_else_knows_is_refused() -> None:
    text = new_series("uid-1", CHOIR, NOW).decode()
    later = text.replace("RECURRENCE-ID;", "RECURRENCE-ID;RANGE=THISANDFUTURE;")
    with pytest.raises(CalendarError, match="every later date"):
        series_of("choir", later, HOME, [])
    odd = text.replace("America/Los_Angeles", "Our own time")
    with pytest.raises(CalendarError, match="time zone"):
        series_of("choir", odd, HOME, [])
