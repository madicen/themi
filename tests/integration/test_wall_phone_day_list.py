"""F78b (from the household mock-up, 4 Dec): on the phone a day (Calendar's Day mode, the Day
view) is Today's agenda list, not the planner: each event's time, a bar and its title in its
row's colour, and whose it is. Today's has the now line; another day's doesn't. The frames
keep the planner. Wednesday 21 October 2026, Los Angeles, 9 am."""

from __future__ import annotations

import json

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_session_page_browser import CHROME, page_in_chrome, until
from tests.integration.test_wall_phone_browser import drawn
from tests.integration.test_wall_screen import calendar, screen, share
from tests.integration.test_wall_views import get
from tests.scenarios.harness import Scenario
from tests.scenarios.test_day_summary import local
from tests.scenarios.test_triage import ERIN
from themi import clock

__all__ = ["calendar"]  # the fixture


def agenda_of(text: str) -> str:
    start = text.index('<ol class="wall-agenda">')
    return text[start : text.index("</ol>", start)]


async def days(calendar: Scenario, fake_gcal: FakeGcal) -> None:
    share(calendar)
    fake_gcal.add_event(ERIN, local(8), local(8, 30), summary="School run")  # today, ended
    fake_gcal.add_event(ERIN, local(15), local(16), summary="Dentist")  # today, ahead
    fake_gcal.add_event(ERIN, local(15, day=23), local(16, day=23), summary="Tea Time!")
    await calendar.run_periodic("calendar.busy")


async def test_a_day_ahead_is_a_list_and_a_planner_without_now(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    await days(calendar, fake_gcal)
    for url in ("/wall/view/day/2026-10-23", "/wall/calendar?day=2026-10-23"):
        text = (await get(calendar, url)).text
        listed = agenda_of(text)
        assert '<span class="agenda-when">3\u20134 pm</span>' in listed
        assert '<span class="agenda-title">Tea Time!</span>' in listed
        assert '<span class="agenda-who">Erin</span>' in listed
        assert 'hx-get="/wall/view/event?' in listed
        assert 'class="pl"' in text or 'class="pl ' in text  # the planner, for the frames
        assert "agenda-now" not in listed and " past" not in listed


async def test_todays_day_has_the_now_line_and_dims_what_ended(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    await days(calendar, fake_gcal)
    listed = agenda_of((await get(calendar, "/wall/view/day/2026-10-21")).text)
    run, now, dentist = (
        listed.index("School run"),
        listed.index('class="agenda-now"'),
        listed.index("Dentist"),
    )
    assert run < now < dentist
    assert '<li class="agenda-item tone-p0 past">' in listed


async def test_an_empty_day_says_so_for_the_phone(calendar: Scenario) -> None:
    text = (await get(calendar, "/wall/view/day/2026-10-24")).text
    assert '<p class="wall-empty agenda-empty">Nothing on the calendar</p>' in text


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
@pytest.mark.parametrize(("width", "height", "phone"), [(390, 844, True), (1080, 1920, False)])
async def test_the_phone_shows_the_list_and_the_frame_the_planner(
    calendar: Scenario, fake_gcal: FakeGcal, width: int, height: int, phone: bool
) -> None:
    await days(calendar, fake_gcal)
    page = await screen(calendar)
    sheet = (await get(calendar, "/wall/view/day/2026-10-23")).text
    clock.resume()
    member = calendar.member("Erin")
    async with page_in_chrome(calendar, member, "body", width=width, height=height) as tab:
        await drawn(tab, page)
        await tab.value(
            f"document.getElementById('wall-view').innerHTML = {json.dumps(sheet)}; true"
        )
        assert await until(lambda: tab.value("!!document.querySelector('.wall-day')"))
        shown = json.loads(
            await tab.value(
                "JSON.stringify(['.wall-day .pl', '.wall-day .wall-agenda'].map(s =>"
                " getComputedStyle(document.querySelector(s)).display !== 'none'))"
            )
        )
        assert shown == ([False, True] if phone else [True, False])
