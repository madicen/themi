"""IN12: what's particular to Outlook's calendars, besides what every calendar service must do
(`tests/integration/test_calendar_services.py`)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta

import pytest

from tests.fakes.outlook_calendar import global_id
from tests.fixtures.calendar_service import HOME, Outlook
from themi import clock
from themi.calendars import MAIN, Change, Draft, EventNotFound
from themi.calendars.service import CalendarError
from themi_microsoft.outlook_calendar import shared_uid

START = datetime(2026, 10, 22, 10, tzinfo=HOME)
HOUR = timedelta(hours=1)
UID = "meeting-1@google.example"


@pytest.fixture
async def outlook(request: pytest.FixtureRequest) -> AsyncIterator[Outlook]:
    clock.freeze(datetime(2026, 10, 21, 17, 0, tzinfo=UTC))
    yield await Outlook.linked(request)


def test_an_id_from_another_service_is_read_as_that_service_writes_it() -> None:
    assert shared_uid(UID) == UID
    assert shared_uid(global_id(UID)) == UID
    assert shared_uid(global_id(UID, date(2026, 10, 22))) == UID


def test_each_date_of_exchanges_own_series_has_the_series_id() -> None:
    whole = "040000008200E00074C5B7101A82E00800000000" + "AB" * 28
    assert shared_uid(whole[:32] + "07EA0A16" + whole[40:]) == shared_uid(whole) == whole
    assert shared_uid(whole[:-1]).startswith(whole[:32])  # cut short: kept, not an error


async def test_adding_to_an_online_meetings_notes_keeps_the_meeting(outlook: Outlook) -> None:
    kept = outlook.has_event("Planning", START, START + HOUR, notes="Bring figures", call=True)
    event = await outlook.theirs.get(MAIN, kept)
    assert event.call
    more = f"{event.description}\n\nPack: laptop & <cable>"
    await outlook.theirs.change(MAIN, event, Change(notes=more))
    body = outlook.kept.events[kept]["body"]
    assert "<div id='meeting'>Join</div>" in body["content"]
    assert "laptop &amp; &lt;cable&gt;</div></body>" in body["content"]
    again = await outlook.theirs.get(MAIN, kept)
    with pytest.raises(CalendarError, match="online meeting"):
        await outlook.theirs.change(MAIN, again, Change(notes="Something else"))


async def test_a_key_outlook_remembers_from_a_deleted_event_still_adds(outlook: Outlook) -> None:
    dentist = Draft("Dentist", START, START + HOUR)
    first, _ = await outlook.theirs.add(MAIN, "themi1", dentist)
    await outlook.theirs.remove(MAIN, first)
    second, _ = await outlook.theirs.add(MAIN, "themi1", dentist)
    assert second != first and list(outlook.kept.events) == [second]


async def test_a_key_that_begins_like_another_is_another(outlook: Outlook) -> None:
    dentist = Draft("Dentist", START, START + HOUR)
    first, _ = await outlook.theirs.add(MAIN, "themi12", dentist)
    second, _ = await outlook.theirs.add(MAIN, "themi1", dentist)
    assert first != second


async def test_a_whole_series_keeps_its_times(outlook: Outlook) -> None:
    weekly = outlook.has_event("Piano", START, START + HOUR, repeats=["RRULE:FREQ=WEEKLY;COUNT=4"])
    event = await outlook.theirs.get(MAIN, weekly)
    with pytest.raises(CalendarError, match="series"):
        await outlook.theirs.change(MAIN, event, Change(times=(START + HOUR, START + 2 * HOUR)))


async def test_every_page_of_a_range_is_read(outlook: Outlook) -> None:
    for n in range(8):  # the fake gives three at a time
        outlook.has_event(f"Event {n}", START + n * HOUR, START + (n + 1) * HOUR)
    found = await outlook.theirs.read(MAIN, START - HOUR, START + 24 * HOUR)
    assert len(found) == 8
    with pytest.raises(EventNotFound):
        await outlook.theirs.get(MAIN, "gone=")
