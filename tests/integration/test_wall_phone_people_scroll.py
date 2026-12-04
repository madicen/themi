"""F78a (from the household mock-up, Michael 4 Dec: "Scroll ... good picks for the phone"):
the phone's People switcher is a row of pills each as wide as its name, scrolling sideways when
they don't fit, with the chosen one brought into view and a fade on an edge with more. When
everyone fits they share the row as before."""

from __future__ import annotations

import json

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.web import web_client
from tests.integration.test_session_page_browser import Tab, page_in_chrome, until
from tests.integration.test_wall_alerts import leaving
from tests.integration.test_wall_household_rows import add
from tests.integration.test_wall_phone_browser import drawn, evening, pytestmark, rect
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario

__all__ = ["leaving", "pytestmark"]

PILLS = (
    "JSON.stringify([...document.querySelectorAll('.wall-who-pick')].map(p => {"
    " const r = p.getBoundingClientRect(); return [p.textContent.trim(), r.left, r.right,"
    " p.scrollWidth <= p.clientWidth + 1, r.width]; }))"
)


async def pills(tab: Tab) -> list[list]:
    return list(json.loads(await tab.value(PILLS)))


async def edges(tab: Tab) -> list[bool]:
    found = await tab.value(
        "(r => JSON.stringify([r.classList.contains('more-before'),"
        " r.classList.contains('more-after')]))(document.getElementById('wall-people'))"
    )
    return list(json.loads(found))


async def edges_are(tab: Tab, want: list[bool]) -> bool:
    return await edges(tab) == want


async def fully_in(tab: Tab, name: str) -> bool:
    row = await rect(tab, ".wall-people")
    pill = next(p for p in await pills(tab) if p[0] == name)
    return bool(pill[1] >= row["left"] - 1 and pill[2] <= row["right"] + 1)


async def people_page(s: Scenario, fake_gcal: FakeGcal, who: str = "") -> str:
    page = await evening(s, fake_gcal, tab="people")
    if not who:
        return page
    async with web_client(s) as client:
        await frame(s, client)
        return (await client.get(f"/wall?tab=people&who={who}")).text


@pytest.mark.parametrize(("width", "height"), [(390, 844), (844, 390)])
async def test_six_people_scroll_and_the_chosen_one_shows(
    leaving: Scenario, fake_gcal: FakeGcal, width: int, height: int
) -> None:
    add(leaving, 4)
    page = await people_page(leaving, fake_gcal)
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=width, height=height
    ) as tab:
        await drawn(tab, page)
        drawn_pills = await pills(tab)
        assert len(drawn_pills) == 7
        assert all(whole and w >= 44 for _, _, _, whole, w in drawn_pills)  # no name clipped
        assert await tab.value(
            "(r => r.scrollWidth > r.clientWidth)(document.getElementById('wall-people'))"
        )
        on = await tab.value("document.querySelector('.wall-who-pick.on').textContent.trim()")
        assert await fully_in(tab, on)
        assert await edges(tab) == [False, True]  # more to the right only
        last = drawn_pills[-1][0]
        await tab.value("[...document.querySelectorAll('.wall-who-pick')].at(-1).click(); true")
        assert await until(lambda: fully_in(tab, last))
        assert await until(lambda: edges_are(tab, [True, False]))


async def test_the_chosen_last_person_shows_on_load(leaving: Scenario, fake_gcal: FakeGcal) -> None:
    add(leaving, 4)
    page = await people_page(leaving, fake_gcal, who="together")
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=390, height=844
    ) as tab:
        await drawn(tab, page)
        on = await tab.value("document.querySelector('.wall-who-pick.on').textContent.trim()")
        assert on == "Together"
        assert await until(lambda: fully_in(tab, "Together"))


async def test_the_chosen_one_stays_in_view_when_the_row_narrows(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    """The row's width can change after load with no window resize (a scrollbar coming in as
    the view fills, the top bar tightening, a font arriving): the chosen pill is kept in."""
    add(leaving, 4)
    page = await people_page(leaving, fake_gcal, who="together")
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=390, height=844
    ) as tab:
        await drawn(tab, page)
        assert await until(lambda: fully_in(tab, "Together"))
        await tab.value("document.getElementById('wall-people').style.marginRight = '40px'; true")
        assert await until(lambda: fully_in(tab, "Together"))
        assert (await edges(tab))[0]  # scrolled to it: more before


async def test_two_people_share_the_row_as_before(leaving: Scenario, fake_gcal: FakeGcal) -> None:
    page = await people_page(leaving, fake_gcal)
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=390, height=844
    ) as tab:
        await drawn(tab, page)
        row, drawn_pills = await rect(tab, ".wall-people"), await pills(tab)
        widths = [p[4] for p in drawn_pills]
        assert max(widths) - min(widths) < 25  # about equal shares
        assert sum(widths) > row["width"] - 30  # filling the row
        assert await edges(tab) == [False, False]
