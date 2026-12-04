"""F77d (from the household mock-up, 4 Dec): with the people in two rows (five or more,
portrait), the lists carousel is a one-line bar: a button per list, its name and how many are
left, the first with its items too, each opening its list; then Choose lists. Nothing ticks
from the bar. The carousel is still drawn for landscape and the phone, hidden and unstarted
while the bar shows. Up to four people nothing changes."""

from __future__ import annotations

import json
import re

import pytest

from tests.fixtures.web import web_client
from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_flow_browser import key, lists
from tests.integration.test_wall_household_rows import add
from tests.integration.test_wall_landscape_browser import box, drawn
from tests.integration.test_wall_screen import frame, screen, wall
from tests.scenarios.harness import Scenario

__all__ = ["wall"]  # the fixture
chrome = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


def bar_of(page: str) -> str:
    start = page.index('<nav class="lists-bar"')
    return page[start : page.index("</nav>", start)]


async def test_five_people_get_the_bar_and_the_carousel_waits(wall: Scenario) -> None:
    add(wall, 3)
    lists(wall)
    page = await screen(wall)
    bar = bar_of(page)
    assert 'class="wall-flow has-bar"' in page
    names = re.findall(r'<span class="bar-name">([^<]+)</span>', bar)
    assert names == ["Groceries", "Hardware store", "Packing for Tahoe", "Birthday party"]
    assert '<span class="bar-items">Milk, Eggs</span>' in bar  # the first only
    assert bar.count('class="bar-items"') == 1
    assert 'hx-get="/wall/view/list/groceries"' in bar
    hardware = key(wall, "Hardware store").removeprefix("list:")
    assert f'hx-get="/wall/view/list/list/{hardware}"' in bar
    assert 'aria-label="Open Hardware store, 2 left"' in bar
    assert 'aria-label="Choose lists" hx-get="/wall/view/lists"' in bar
    assert "/wall/smalls/tap" not in bar  # nothing ticks from the bar


async def test_four_people_keep_the_carousel(wall: Scenario) -> None:
    add(wall, 2)
    lists(wall)
    page = await screen(wall)
    assert "lists-bar" not in page and 'class="wall-flow" data-flow' in page


async def test_the_bar_comes_back_with_a_refresh(wall: Scenario) -> None:
    add(wall, 4)
    lists(wall)
    async with web_client(wall) as client:
        await frame(wall, client)
        part = (await client.get("/wall/part/smalls")).text
    assert '<nav class="lists-bar"' in part and "has-bar" in part


@chrome
async def test_six_people_have_one_line_of_lists_and_taller_columns(wall: Scenario) -> None:
    add(wall, 4)
    lists(wall)
    page = await screen(wall)
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await drawn(tab, page)
        bar = await box(tab, ".lists-bar")
        assert 4.5 * 16 - 1 <= bar["height"] < 6 * 16  # one touch target tall
        tops = json.loads(
            await tab.value(
                "JSON.stringify([...document.querySelectorAll('.lists-bar button')]"
                ".map(b => b.getBoundingClientRect().top))"
            )
        )
        assert len(tops) == 5 and len({round(t) for t in tops}) == 1  # one line
        hidden = await tab.value(
            "getComputedStyle(document.querySelector('.wall-flow')).display === 'none'"
            " && !document.querySelector('.wall-flow').hasAttribute('data-flow-on')"
        )
        assert hidden is True  # the carousel waits, unstarted
        items = await tab.value(
            "(e => e.scrollWidth <= e.clientWidth + 1 || getComputedStyle(e).textOverflow"
            " === 'ellipsis')(document.querySelector('.bar-items'))"
        )
        assert items is True
        with_bar = (await box(tab, ".wall-col-rows"))["height"]
        await tab.value(
            "document.querySelector('.lists-bar').remove();"
            "document.querySelector('.wall-flow').classList.remove('has-bar');"
            "window.themiWallFit.fitWall(document); true"
        )
        with_flow = (await box(tab, ".wall-col-rows"))["height"]
        assert with_bar > with_flow + 150  # the carousel's height went to the columns


@chrome
async def test_landscape_with_six_people_keeps_the_stacked_lists(wall: Scenario) -> None:
    add(wall, 4)
    lists(wall)
    page = await screen(wall)
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        shown = await tab.value(
            "[getComputedStyle(document.querySelector('.lists-bar')).display,"
            " getComputedStyle(document.querySelector('.wall-flow')).display].join()"
        )
        assert shown.split(",")[0] == "none" and shown.split(",")[1] != "none"
