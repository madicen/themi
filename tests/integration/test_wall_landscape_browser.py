"""WL11 (Michael, 2026-12-03): the wall on a landscape frame, 1920 x 1080, in a real headless
Chrome with the page's own shape, fit and flow scripts: the timeline and the three columns
on the left, the week ahead and the household lists down a rail on the right, nothing past
the screen, the lists stacked (no coverflow), a view centred no wider than the portrait
frame; and turned back upright, the portrait wall as it was. Skipped without Chrome."""

from __future__ import annotations

import json
import re
from datetime import timedelta

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_flow_browser import lists
from tests.integration.test_wall_screen import EVENING, screen, step, task, wall
from tests.integration.test_wall_shape_browser import size
from tests.scenarios.harness import Scenario
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def evening(s: Scenario) -> str:
    """The evening of `test_wall_evening.py`, and three household lists: the wall's page."""
    day = s.today()
    for title in ("Cycle the dishwasher", "Take meds", "Cover the birdcage"):
        step(s, "Husband", "Evening", title)
    await task(s, "Husband", "Refill pet feeders", due=day, chore=True)
    await task(s, "Husband", "Declutter the kitchen", due=day - timedelta(days=1), chore=True)
    for title in ("Vacuum upstairs", "Fix the gate", "Call the vet", "Return the library books"):
        await task(s, "Husband", title)
    await task(s, "Erin", "Clean the upstairs bathroom", due=day, chore=True)
    await task(s, "Erin", "Process the mail")
    await task(s, "Erin", "Move Mimi's box upstairs", both="shared")
    await task(s, "Husband", "Unjam the vacuum", both="shared")
    lists(s)
    clock.advance(EVENING)
    page = await screen(s)
    clock.resume()
    return page


async def drawn(tab: Tab, page: str) -> None:
    """The page in the tab with its shape, fit and flow scripts run, as the frame runs them."""
    scripts = [
        re.search(rf'<script src="([^"]*{name}\.js[^"]*)"', page)
        for name in ("wall-shape", "wall-fit", "wall-flow")
    ]
    assert all(scripts)
    srcs = [m.group(1) for m in scripts if m]
    await tab.value(
        "document.documentElement.className = 'wall-root';"
        f"document.documentElement.innerHTML = {json.dumps(page)};"
        f"window.srcs = {json.dumps(srcs)};"
        "(function next(i) { if (i >= srcs.length) { window.loaded = true; return; }"
        " var s = document.createElement('script'); s.src = srcs[i];"
        " s.onload = function () { next(i + 1); }; document.head.appendChild(s); })(0); true"
    )
    assert await until(lambda: tab.value("window.loaded === true"))
    await tab.value(
        "window.themiWallFit.fitWall(document);"
        "window.themiWallFlow.start(document.querySelector('[data-flow]')); true"
    )


async def box(tab: Tab, selector: str) -> dict[str, float]:
    found = await tab.value(
        f"JSON.stringify(document.querySelector({json.dumps(selector)}).getBoundingClientRect())"
    )
    return dict(json.loads(found))


async def test_the_landscape_wall_puts_the_lists_and_week_down_a_rail(wall: Scenario) -> None:
    page = await evening(wall)
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        assert await tab.value("document.documentElement.dataset.shape") == "landscape"
        columns = await box(tab, ".wall-screen > .wall-columns")
        week = await box(tab, "#wall-week")
        lists_ = await box(tab, ".wall-smalls")
        # F82a: the top bar's parts are cells of the grid (the bar has no box of its own);
        # without weather the last column is empty, so the row is measured by what's in it
        across = await tab.value(
            "(() => { const r = [...document.querySelectorAll('.wall-top > *, #wall-note')]"
            ".map(e => e.getBoundingClientRect()).filter(b => b.width > 0);"
            " return Math.max(...r.map(b => b.right)) - Math.min(...r.map(b => b.left)); })()"
        )
        today_card = await box(tab, "#wall-today")
        assert across >= today_card["width"] - 1  # across the timeline's width, at least
        assert columns["right"] < week["left"] and columns["right"] < lists_["left"]
        assert week["width"] == pytest.approx(27 * 16, abs=2)
        assert lists_["top"] > week["bottom"] - 1  # the lists under the week
        cols = json.loads(await tab.value(
            "JSON.stringify([...document.querySelectorAll('.wall-col')]"
            ".map(c => c.getBoundingClientRect().top))"
        ))  # fmt: skip
        assert len(cols) == 3 and max(cols) - min(cols) < 1  # side by side
        screen_ = "document.querySelector('.wall-screen')"
        assert await tab.value(f"{screen_}.scrollHeight <= {screen_}.clientHeight + 1")
        assert await tab.value(f"{screen_}.scrollWidth <= {screen_}.clientWidth + 1")
        # the lists are stacked cards: all shown and usable, none turned
        slots = json.loads(await tab.value(
            "JSON.stringify([...document.querySelectorAll('.flow-slot')].map(s => ["
            " getComputedStyle(s).transform, getComputedStyle(s).visibility,"
            " s.querySelector('.wall-card').inert]))"
        ))  # fmt: skip
        assert len(slots) == 5
        assert all(t == "none" and v == "visible" and not inert for t, v, inert in slots)
        lefts = json.loads(await tab.value(
            "JSON.stringify([...document.querySelectorAll('.flow-slot')]"
            ".map(s => s.getBoundingClientRect().left))"
        ))  # fmt: skip
        assert max(lefts) - min(lefts) < 1  # one above the other
        # a long column scrolls and fades at its foot
        assert await tab.value("!!document.querySelector('.wall-col-body.more-below')")
        # a view opens centred, no wider than the portrait frame
        await tab.value(
            "document.getElementById('wall-view').innerHTML ="
            ' \'<div class="wall-backdrop"></div>'
            '<section class="wall-sheet"><p>View</p></section>\';'
            " true"
        )
        sheet = await box(tab, ".wall-sheet")
        assert sheet["width"] <= 67.5 * 16
        assert (sheet["left"] + sheet["right"]) / 2 == pytest.approx(960, abs=2)
        # the top bar still takes taps: the view's holder sits over nothing
        hit = await tab.value(
            "document.elementFromPoint(1880, 60) && document.elementFromPoint(1880, 60)"
            ".closest('.wall-top') !== null"
        )
        assert hit or await tab.value("document.querySelector('.wall-weather') === null")


async def test_turned_upright_it_is_the_portrait_wall_again(wall: Scenario) -> None:
    page = await evening(wall)
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        await size(tab, 1080, 1920)
        assert await until(
            lambda: tab.value("document.documentElement.dataset.shape === 'portrait'")
        )
        assert (
            await tab.value("getComputedStyle(document.querySelector('.wall-screen')).display")
            == "flex"
        )
        # the coverflow is back: the side cards turned away and only the middle one usable
        assert await until(lambda: tab.value(
            "getComputedStyle(document.querySelectorAll('.flow-slot')[1]).transform !== 'none'"
        ))  # fmt: skip
        assert await tab.value(
            "document.querySelectorAll('.flow-slot')[1].querySelector('.wall-card').inert"
        )
        bottom = await tab.value(
            "document.querySelector('[data-flow]').getBoundingClientRect().bottom"
        )
        assert bottom <= 1920
