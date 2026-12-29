"""IN10a: a calendar file as events (`themi.calendars.ics`)."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from themi.calendars import ics
from themi.calendars.event import Event

HOME = ZoneInfo("America/Los_Angeles")
SINCE = datetime(2026, 10, 1, tzinfo=HOME)
UNTIL = datetime(2026, 12, 1, tzinfo=HOME)


def event(*lines: str) -> str:
    return "\r\n".join(["BEGIN:VEVENT", *lines, "END:VEVENT", ""])


def file(*events: str, head: str = "") -> bytes:
    start = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\n{head}"
    return f"{start}{''.join(events)}END:VCALENDAR\r\n".encode()


def read(*events: str, head: str = "") -> list[Event]:
    return sorted(
        ics.read(file(*events, head=head), SINCE, UNTIL, HOME).events, key=lambda e: e.starts
    )


def at(day: int, hour: int, *, month: int = 10) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=HOME)


def test_an_event_as_themi_reads_it() -> None:
    (dentist,) = read(event(
        "UID:abc@school", "SUMMARY:Open house\\, all years", "LOCATION:12 Main St",
        "DESCRIPTION:Bring a chair\\nand a friend",
        "DTSTART;TZID=America/Los_Angeles:20261022T180000",
        "DTEND;TZID=America/Los_Angeles:20261022T190000",
        "ATTENDEE:mailto:me@home.example", "ATTENDEE:mailto:ana@friends.example",
    ))  # fmt: skip
    assert (dentist.title, dentist.place) == ("Open house, all years", "12 Main St")
    assert dentist.notes == "Bring a chair\nand a friend" and dentist.uid == "abc@school"
    assert (dentist.starts, dentist.ends) == (at(22, 18), at(22, 19))
    assert dentist.guests == 1 and dentist.busy and dentist.mark is None and not dentist.repeats


def test_a_weekly_event_through_a_clock_change_with_a_date_skipped_and_one_moved() -> None:
    """The clocks go back on 1 November."""
    zone = "TZID=America/Los_Angeles"
    events = read(
        event("UID:p", "SUMMARY:Piano", f"DTSTART;{zone}:20261020T170000",
              f"DTEND;{zone}:20261020T180000", "RRULE:FREQ=WEEKLY;COUNT=5",
              f"EXDATE;{zone}:20261103T170000"),
        event("UID:p", f"RECURRENCE-ID;{zone}:20261110T170000", "SUMMARY:Piano",
              f"DTSTART;{zone}:20261111T150000", f"DTEND;{zone}:20261111T160000"),
    )  # fmt: skip
    assert [e.starts for e in events] == [
        at(20, 17), at(27, 17), at(11, 15, month=11), at(17, 17, month=11),
    ]  # fmt: skip
    assert len({e.id for e in events}) == 4 and all(e.repeats for e in events)
    assert events[2].occurs == "2026-11-11T01:00:00+00:00"  # the date it was meant for


@pytest.mark.parametrize(
    ("line", "starts"),
    [
        ("DTSTART:20261022T180000", at(22, 18)),  # no zone: the household's
        ("DTSTART:20261023T010000Z", at(22, 18)),
        ("DTSTART;TZID=Pacific Standard Time:20261022T180000", at(22, 18)),  # Outlook's name
        ("DTSTART;TZID=Eastern Standard Time:20261022T180000", at(22, 15)),
    ],
)
def test_times_in_each_way_of_writing_a_zone(line: str, starts: datetime) -> None:
    (one,) = read(event("UID:a", "SUMMARY:x", line, "DURATION:PT1H"))
    assert (one.starts, one.ends) == (starts, starts + timedelta(hours=1))


def test_a_zone_the_file_defines_itself() -> None:
    zone = (
        "BEGIN:VTIMEZONE\r\nTZID:School time\r\nBEGIN:STANDARD\r\nDTSTART:19700101T000000\r\n"
        "TZOFFSETFROM:-0700\r\nTZOFFSETTO:-0700\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n"
    )
    (one,) = read(
        event("UID:a", "SUMMARY:x", "DTSTART;TZID=School time:20261022T180000", "DURATION:PT1H"),
        head=zone,
    )
    assert one.starts == at(22, 18)


def test_days_off_free_time_and_cancelled_ones() -> None:
    events = read(
        event("UID:1", "SUMMARY:No school", "DTSTART;VALUE=DATE:20261012"),
        event("UID:2", "SUMMARY:Bins", "DTSTART:20261013T080000", "DURATION:PT1H",
              "TRANSP:TRANSPARENT"),
        event("UID:3", "SUMMARY:Off", "DTSTART:20261014T080000", "STATUS:CANCELLED"),
    )  # fmt: skip
    assert [(e.title, e.all_day, e.busy) for e in events] == [
        ("No school", True, False), ("Bins", False, False),
    ]  # fmt: skip
    assert events[0].ends - events[0].starts == timedelta(days=1)


def test_one_event_written_badly_leaves_the_others() -> None:
    events = read(
        event("UID:1", "SUMMARY:Bad", "DTSTART:nonsense"),
        event("UID:2", "SUMMARY:None at all"),
        event("UID:3", "SUMMARY:Good", "DTSTART:20261014T080000", "DURATION:PT1H"),
    )
    assert [e.title for e in events] == ["Good"]


@pytest.mark.parametrize(
    "rule",
    [
        "FREQ=SECONDLY",
        "FREQ=MINUTELY;INTERVAL=5",
        "FREQ=DAILY;BYHOUR=1,2,3;BYMINUTE=1,2,3",
    ],
)
def test_one_that_repeats_too_often_shows_only_its_first_date(rule: str) -> None:
    found = ics.read(
        file(event("UID:s", "SUMMARY:Tick", "DTSTART:20261020T080000", "DURATION:PT1M",
                   f"RRULE:{rule}")), SINCE, UNTIL, HOME,
    )  # fmt: skip
    assert [e.starts for e in found.events] == [at(20, 8)] and found.cut


def test_too_many_events_keep_the_first_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ics, "MAX_EVENTS", 3)
    many = [event(f"UID:{n}", f"SUMMARY:{n}", "DTSTART:20261014T080000") for n in range(5)]
    found = ics.read(file(*many), SINCE, UNTIL, HOME)
    assert len(found.events) == 3 and found.cut


def test_what_the_file_says_of_itself() -> None:
    head = "X-WR-CALNAME:Maple Street\r\nREFRESH-INTERVAL;VALUE=DURATION:PT12H\r\n"
    found = ics.read(file(head=head), SINCE, UNTIL, HOME)
    assert (found.name, found.every) == ("Maple Street", timedelta(hours=12))
    outlook = ics.read(file(head="X-PUBLISHED-TTL:PT1H\r\n"), SINCE, UNTIL, HOME)
    assert outlook.every == timedelta(hours=1) and not outlook.cut


@pytest.mark.parametrize("data", [b"", b"<html>sign in</html>", b"\xff\xfe\x00"])
def test_what_isnt_a_calendar(data: bytes) -> None:
    with pytest.raises(ics.NotACalendar):
        ics.read(data, SINCE, UNTIL, HOME)


async def test_in_its_own_process_it_reads_the_same() -> None:
    data = file(event("UID:1", "SUMMARY:Café", "DTSTART:20261014T080000", "DURATION:PT1H",
                      "RRULE:FREQ=DAILY;COUNT=2"))  # fmt: skip
    apart = await ics.read_apart(data, SINCE, UNTIL, HOME)
    assert apart == ics.read(data, SINCE, UNTIL, HOME) and len(apart.events) == 2
    with pytest.raises(ics.NotACalendar):
        await ics.read_apart(b"nothing", SINCE, UNTIL, HOME)


async def test_one_that_takes_too_long_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ics, "MAX_SECONDS", 0.01)
    with pytest.raises(ics.NotACalendar, match="too long"):
        await ics.read_apart(file(), SINCE, UNTIL, HOME)


def test_only_one_that_repeats_says_which_date_it_is() -> None:
    """Or the same event at Google, which has none, wouldn't be known as the same."""
    once = event("UID:once", "SUMMARY:Once", "DTSTART:20261022T190000Z", "DTEND:20261022T200000Z")
    alone = event(  # an invitation to one date of someone's series
        "UID:theirs", "SUMMARY:One of theirs", "RECURRENCE-ID:20261022T190000Z",
        "DTSTART:20261022T190000Z", "DTEND:20261022T200000Z",
    )  # fmt: skip
    found = {e.title: e for e in read(once, alone)}
    assert (found["Once"].occurs, found["Once"].repeats) == ("", False)
    assert found["One of theirs"].occurs == "2026-10-22T19:00:00+00:00"
