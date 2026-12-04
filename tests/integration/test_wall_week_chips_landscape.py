"""F78d (from the household mock-up, 4 Dec: "Landscape, 6 people"): in landscape the week
ahead's calendar chips are one line under its heading, scrolling sideways when they don't fit,
the edge with more fading; each still taps. Portrait and the phone are unchanged. Wednesday 21
October 2026, 9 am."""

from __future__ import annotations

import json

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome
from tests.integration.test_wall_phone_browser import drawn  # every wall script, wall.js too
from tests.integration.test_wall_screen import calendar, screen, share
from tests.scenarios.harness import Scenario
from tests.scenarios.test_travel import local
from tests.scenarios.test_triage import ERIN
from themi.core import keys

__all__ = ["calendar"]
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

NAMES = ("Work", "Riley's school", "Jordan's football", "Casey's nursery", "Morgan's swim",
         "Book club")  # fmt: skip


async def calendars(s: Scenario, fake: FakeGcal, count: int) -> None:
    """Erin's primary calendar and `count - 1` more, each with an event on Friday."""
    share(s)
    more = [(fake.add_calendar(ERIN, name), name) for name in NAMES[: count - 1]]
    account = int(s.app.db.scalar("SELECT id FROM linked_accounts WHERE member_id = ?",
                                  (s.member("Erin").id,)))  # fmt: skip
    chosen = s.app.services.maybe(keys.calendars)
    assert chosen is not None
    chosen.choose(account, [("primary", "primary"), *more])
    fake.add_event(ERIN, local(8, day=23), local(9, day=23), summary="Dentist")
    for hour, (key, name) in enumerate(more, start=9):
        fake.add_event(ERIN, local(hour, day=23), local(hour + 1, day=23), summary=name,
                       calendar=key)  # fmt: skip
    await s.run_periodic("calendar.busy")


CHIPS = (
    "JSON.stringify((row => ({scroll: row.scrollWidth > row.clientWidth,"
    " row: row.getBoundingClientRect(), head: row.parentElement.getBoundingClientRect(),"
    " edges: [row.classList.contains('more-before'), row.classList.contains('more-after')],"
    " chips: [...row.children].map(c => c.getBoundingClientRect())}))"
    "(document.querySelector('.wall-week .wk-cals')))"
)


async def chips_of(tab: Tab) -> dict:
    return dict(json.loads(await tab.value(CHIPS)))


async def test_seven_calendars_are_one_line_that_scrolls(
    calendar: Scenario, fake_gcal: FakeGcal
) -> None:
    await calendars(calendar, fake_gcal, 7)
    page = await screen(calendar)
    member = calendar.member("Erin")
    async with page_in_chrome(calendar, member, "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        await tab.value("window.dispatchEvent(new Event('resize')); true")
        found = await chips_of(tab)
        assert len(found["chips"]) == 7
        assert len({round(c["top"]) for c in found["chips"]}) == 1  # one line
        assert found["scroll"] and found["edges"] == [False, True]
        h2 = json.loads(await tab.value(
            "JSON.stringify(document.querySelector('.wall-week h2').getBoundingClientRect())"
        ))  # fmt: skip
        assert found["row"]["top"] >= h2["bottom"] - 1  # under the heading
        for i in range(7):
            hit = await tab.value(
                f"(c => {{ c.scrollIntoView({{inline: 'nearest', block: 'nearest'}});"
                " const r = c.getBoundingClientRect();"
                " return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)"
                " === c; })"
                f"(document.querySelectorAll('.wall-week .wk-cal')[{i}])"
            )
            assert hit, f"chip {i} can't be tapped"
        await tab.value("document.querySelector('.wall-week .wk-cals').dispatchEvent("
                        "new Event('scroll')); true")  # fmt: skip
        assert (await chips_of(tab))["edges"] == [True, False]


async def test_two_calendars_look_as_before(calendar: Scenario, fake_gcal: FakeGcal) -> None:
    # two, not three: "Erin", "Erin's Riley's school" and "Erin's Work" fill the row with 13 px
    # to spare in one system-ui and overflow it by 26 px in a wider one (CI's): a row that
    # doesn't fit rightly scrolls. Two leave half the row free in either.
    await calendars(calendar, fake_gcal, 2)
    page = await screen(calendar)
    member = calendar.member("Erin")
    async with page_in_chrome(calendar, member, "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        await tab.value("window.dispatchEvent(new Event('resize')); true")
        found = await chips_of(tab)
        assert len(found["chips"]) == 2 and not found["scroll"]
        assert len({round(c["top"]) for c in found["chips"]}) == 1
        assert found["chips"][-1]["right"] == pytest.approx(found["row"]["right"], abs=1)
        assert found["edges"] == [False, False]
