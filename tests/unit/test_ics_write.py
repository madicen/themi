"""IN9b: an event's file, changed without losing anything in it that wasn't named."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.calendar_service import calendar_file
from themi.calendars import CalendarError, Change, Draft, Event, ics, ics_write

HOME = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 10, 21, 16, tzinfo=UTC)
ZONE = "TZID=America/Los_Angeles"
SWIM = calendar_file([
    "UID:swim", "SUMMARY:Swim", f"DTSTART;{ZONE}:20261027T090000", f"DTEND;{ZONE}:20261027T100000",
    "RRULE:FREQ=WEEKLY;COUNT=4", "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC",
    "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-PT15M", "DESCRIPTION:Soon", "END:VALARM",
])  # fmt: skip


def at(day: int, hour: int, *, month: int = 10) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=HOME)


def dates(text: bytes | str) -> list[Event]:
    file = ics.File("swim.ics", text if isinstance(text, str) else text.decode())
    found = ics.read_files([file], at(1, 0), at(1, 0, month=12), HOME, ["me@home.example"])
    return sorted(found.events, key=lambda e: e.starts)


def test_one_date_of_a_series_moves_across_the_clock_change() -> None:
    second = dates(SWIM)[1]
    assert second.starts == at(3, 9, month=11)  # an hour later in UTC than the first
    text = ics_write.changed(
        SWIM, second.occurs, Change(times=(at(4, 14, month=11), at(4, 15, month=11))), HOME, NOW
    )
    assert [e.starts for e in dates(text)] == [
        at(27, 9), at(4, 14, month=11), at(10, 9, month=11), at(17, 9, month=11),
    ]  # fmt: skip
    assert dates(text)[1].id == second.id  # still that date of it
    again = ics_write.changed(text.decode(), second.occurs, Change(title="Gala"), HOME, NOW)
    assert [e.title for e in dates(again)] == ["Swim", "Gala", "Swim", "Swim"]
    assert dates(again)[1].starts == at(4, 14, month=11)
    left = ics_write.without_date(again.decode(), second.occurs, HOME, NOW)
    assert left is not None and [e.title for e in dates(left)] == ["Swim"] * 3
    assert ics_write.without_date(left.decode(), second.occurs, HOME, NOW) is not None


def test_a_change_to_the_series_is_for_all_of_it_and_keeps_the_rest() -> None:
    text = ics_write.changed(
        SWIM, "", Change(title="Swimming", times=(at(27, 10), at(27, 11))), HOME, NOW
    )
    assert [e.starts.astimezone(HOME).hour for e in dates(text)] == [10] * 4
    assert {e.title for e in dates(text)} == {"Swimming"}
    said = text.decode()
    assert "X-APPLE-TRAVEL-ADVISORY-BEHAVIOR:AUTOMATIC" in said and "TRIGGER:-PT15M" in said
    assert "SEQUENCE:1" in said and f"DTSTART;{ZONE}:20261027T100000" in said


def test_a_series_with_dates_of_its_own_keeps_its_times() -> None:
    text = ics_write.without_date(SWIM, dates(SWIM)[1].occurs, HOME, NOW)
    assert text is not None
    with pytest.raises(CalendarError):
        ics_write.changed(text.decode(), "", Change(times=(at(27, 10), at(27, 11))), HOME, NOW)
    with pytest.raises(CalendarError):  # to another day of the week
        ics_write.changed(SWIM, "", Change(times=(at(28, 9), at(28, 10))), HOME, NOW)


def test_times_without_a_zone_and_days_stay_that_way() -> None:
    floating = calendar_file(["UID:f", "SUMMARY:Walk", "DTSTART:20261022T090000", "DURATION:PT1H"])
    text = ics_write.changed(floating, "", Change(times=(at(22, 11), at(22, 12))), HOME, NOW)
    assert b"DTSTART:20261022T110000\r\n" in text and b"DURATION" not in text
    day = calendar_file(["UID:d", "SUMMARY:Off", "DTSTART;VALUE=DATE:20261022"])
    times = (date(2026, 10, 23), date(2026, 10, 24))
    text = ics_write.changed(day, "", Change(times=times), HOME, NOW)
    assert b"DTSTART;VALUE=DATE:20261023" in text and dates(text)[0].all_day


def test_written_over_its_still_the_same_event() -> None:
    theirs = calendar_file(["UID:their-own-uid", "SEQUENCE:4", "SUMMARY:Rent",
                            "DTSTART:20261022T190000Z"])  # fmt: skip
    draft = Draft("Rent, moved", at(22, 13), at(22, 13) + timedelta(hours=1), mark="task:12")
    text = ics_write.written_whole(theirs, draft, NOW)
    assert ics_write.uid_of(text.decode()) == "their-own-uid" and b"SEQUENCE:5" in text
    assert dates(text)[0].mark == "task:12"


def test_one_date_of_someone_elses_series_is_all_there_is() -> None:
    invited = calendar_file([
        "UID:theirs", "SUMMARY:Review", "RECURRENCE-ID:20261022T190000Z",
        "DTSTART:20261022T190000Z", "DTEND:20261022T200000Z",
    ])  # fmt: skip
    (only,) = dates(invited)
    assert ics_write.without_date(invited, only.occurs, HOME, NOW) is None
