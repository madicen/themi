"""What people see for an event whose title Themi can't show (Michael, 2026-12-17: his work
calendar, which hides its titles, filled the wall with "(no title)"; Erin's private one said
"Busy"): each chooses the words, and nothing is put on the family calendar for it. The clock
starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from datetime import datetime

import httpx

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.web import sign_in
from tests.integration.test_wall_screen import calendar, share
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_copies import account_id, family, linked, read, work_calendar
from tests.scenarios.test_calendar_events import local
from tests.scenarios.test_triage import ERIN
from themi.core.calendar_view import CalendarPreferences
from themi.core.wording import NO_TITLE
from themi_google import keys
from themi_home.wall_view import WallEvent, WallView

__all__ = ["calendar", "linked"]


def on_the_wall(s: Scenario) -> list[WallEvent]:
    view = WallView(s.app.services)
    return view.events(view.household_day())


def reads(s: Scenario, fake: FakeGcal) -> str:
    """Erin reads her own calendar and a Work one, as Michael does. Returns Work's id."""
    work = fake.add_calendar(ERIN, "Work")
    s.app.services.get(keys.calendars).choose(
        account_id(s), [("primary", "primary"), (work, "Work")]
    )
    return work


async def test_events_with_no_title_show_the_words_chosen_for_that_calendar(
    scenario: Scenario, linked: FakeGcal, site: httpx.AsyncClient
) -> None:
    work = reads(scenario, linked)
    linked.add_event(ERIN, local(13), local(14), summary="", calendar=work)
    linked.add_event(ERIN, local(15), local(16), summary="Planning", calendar=work)
    linked.add_event(ERIN, local(17), local(18), summary="")
    await read(scenario)
    csrf = await sign_in(scenario, site, "Erin")
    url = f"/accounts/{account_id(scenario)}/calendars"
    assert "Events with no title" in (await site.get(url)).text
    await site.post(f"{url}/untitled", data={"csrf": csrf, f"words_{work}": " Michael | work "})
    assert 'value="Michael work"' in (await site.get(url)).text

    erin, summary = scenario.member("Erin"), scenario.app.services.get(keys.day_summary)
    text = summary.text(erin, summary.today(erin))
    assert text is not None
    assert "1-2 pm: Michael work" in text and "3-4 pm: Planning" in text
    assert f"5-6 pm: {NO_TITLE}" in text  # the other calendar has no words
    # What the calendar gave is kept: two untitled events are still never the same thing
    titles = scenario.app.db.query("SELECT title FROM calendar_entries ORDER BY starts_at")
    assert [r["title"] for r in titles] == [NO_TITLE, "Planning", NO_TITLE]
    assert family(linked) == []  # and nothing is on the family calendar

    await site.post(f"{url}/untitled", data={"csrf": csrf, f"words_{work}": ""})
    text = summary.text(erin, summary.today(erin))
    assert text is not None and f"1-2 pm: {NO_TITLE}" in text


async def test_a_main_calendars_words_work_however_its_read(
    scenario: Scenario, linked: FakeGcal
) -> None:
    """Google lists a main calendar by its address; until calendars are chosen it's read as
    "primary"."""
    linked.add_event(ERIN, local(13), local(14), summary="")
    await read(scenario)
    erin, reader = scenario.member("Erin"), scenario.app.services.get(keys.calendars)
    reader.name_untitled(erin, {ERIN: "Work"})
    (entry,) = reader.entries(erin, *_today())
    assert (entry.title, entry.shown) == (NO_TITLE, "Work")


def _today() -> tuple[datetime, datetime]:
    return datetime.fromisoformat(local(0)), datetime.fromisoformat(local(23))


async def test_someone_else_cant_name_them(
    scenario: Scenario, linked: FakeGcal, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Husband")
    await site.post(
        f"/accounts/{account_id(scenario)}/calendars/untitled",
        data={"csrf": csrf, "words_primary": "Work"},
    )
    for who in ("Erin", "Husband"):
        prefs = scenario.app.store.preferences(scenario.member(who).id, CalendarPreferences)
        assert prefs.no_title == ()


async def test_the_wall_says_both_kinds_of_words(calendar: Scenario, fake_gcal: FakeGcal) -> None:
    work = reads(calendar, fake_gcal)
    fake_gcal.add_event(ERIN, local(13), local(14), summary="", calendar=work, location="Desk 4")
    await read(calendar)
    erin, store = calendar.member("Erin"), calendar.app.store
    calendar.app.services.get(keys.calendars).name_untitled(erin, {work: "Work"})
    assert [e.title for e in on_the_wall(calendar)] == ["Busy"]  # private: never more than this

    store.save_preferences(erin, erin.id, CalendarPreferences, private_as="Erin's plans")
    (event,) = on_the_wall(calendar)
    assert (event.title, event.place, event.private) == ("Erin's plans", "", True)
    store.save_preferences(erin, erin.id, CalendarPreferences, private_as="  ")
    assert [e.title for e in on_the_wall(calendar)] == ["Busy"]

    share(calendar)
    (event,) = on_the_wall(calendar)
    assert (event.title, event.place, event.private) == ("Work", "Desk 4", False)


async def test_an_event_and_its_copy_are_on_the_wall_once(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    """Someone who does show a calendar on the family one: whoever reads the copy, the wall
    has the event itself, in its owner's row."""
    work = await work_calendar(calendar, fake_gcal)
    source = fake_gcal.add_event(ERIN, local(13), local(14), summary="Budget", calendar=work)
    await read(calendar)
    (copy,) = family(fake_gcal)
    erin, husband = calendar.member("Erin"), calendar.member("Husband")
    # The husband reads the family calendar, so the copy is among his events
    calendar.app.db.execute(
        "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, title, "
        "location, starts_at, ends_at, all_day, video, busy, source, fetched_at) "
        "SELECT ?, account_id, 'family', ?, ?, '', starts_at, ends_at, 0, 0, 0, ?, fetched_at "
        "FROM calendar_entries WHERE event_id = ?",
        (husband.id, copy["id"], copy["summary"], f"copy:{source}", source),
    )
    calendar.app.store.save_preferences(
        husband, husband.id, CalendarPreferences, calendar_details="partner", wall_details=True
    )
    (event,) = on_the_wall(calendar)
    assert event.event_id == source and event.row == f"m{erin.id}"
    assert event.title == "Erin busy"  # hers is private: what she has the family told
    share(calendar)
    assert [e.title for e in on_the_wall(calendar)] == ["Budget"]
    summary = calendar.app.services.get(keys.day_summary)
    found = summary.events(erin, summary.today(erin), partner=True)
    assert [e.event_id for e, _ in found] == [source]
