"""F70e (Michael's bug #309, a photo of his column: "Evening routine +4 more", "To-do +10
more" over a tall empty space: "there's unused space already where tasks could go. Maybe these
elements should be scrollable so we can show them all"): a column draws every item the server
sends and scrolls, with a fade at its foot while there's more below. Nothing is cut and
counted into "+N more" on the page, so F65c's bug #283 ("It says there are 2 more, but that's
just a lie") can't come back. The real page at the frame's 1080 x 1920 in a headless Chrome.
Skipped where Chrome isn't installed."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_fold import ticked
from tests.integration.test_wall_screen import screen, task, wall
from tests.integration.test_wall_top_browser import the_wall
from tests.scenarios.harness import Scenario
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

BODY = "#col-together .wall-col-body"


async def sixteen_family_todos(s: Scenario) -> None:
    open_ones = [
        await task(s, "Erin", f"Family to-do number {n} with a longer name", both="shared")
        for n in range(12)
    ]
    for t in open_ones[:4]:
        await ticked(s, f"task-{t.id}", by=str(s.member("Erin").id))  # just done


async def state(tab: Tab) -> dict[str, object]:
    return dict(json.loads(await tab.value(
        "(() => { const b = document.querySelector('" + BODY + "');"
        "const entries = [...b.querySelectorAll('.wall-entry')];"
        "return JSON.stringify({"
        " hidden: entries.filter(e => getComputedStyle(e).display === 'none').length,"
        " entries: entries.length,"
        " scrolls: b.scrollHeight > b.clientHeight + 4,"
        " overflow: getComputedStyle(b).overflowY,"
        " fade: b.classList.contains('more-below'),"
        " more: [...document.querySelectorAll('#col-together .wall-more:not([hidden])')]"
        "   .map(m => m.textContent.trim()) }); })()"
    )))  # fmt: skip


async def test_bug_309_every_item_is_drawn_and_the_column_scrolls(wall: Scenario) -> None:
    await sixteen_family_todos(wall)
    page = await screen(wall)
    clock.unfreeze()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, date="Sunday, May 3")
        # a column with less room, as on the frame with Today, the week and the lists
        await tab.value(
            f"document.querySelector('{BODY}').style.flex = '0 0 24rem';"
            "window.themiWallFit.fitWall(document); true"
        )
        got = await state(tab)
        assert got["entries"] == 12 and got["hidden"] == 0, got  # nothing cut
        assert got["more"] == [], got  # no "+N more" made up on the page
        assert got["overflow"] == "auto" and got["scrolls"], got
        assert got["fade"], got  # more below: the foot fades
        await tab.value(
            f"var b = document.querySelector('{BODY}'); b.scrollTop = b.scrollHeight; true"
        )
        assert await until(lambda: tab.value(
            f"!document.querySelector('{BODY}').classList.contains('more-below')"
        ))  # fmt: skip  # at the end: no fade


async def test_the_fade_follows_the_columns_size(wall: Scenario) -> None:
    """The column's height changes without a swap or a resize (the alerts tucking into the
    strip, the night): the fade is worked out again then, not only on load."""
    await task(wall, "Erin", "One family to-do", both="shared")
    page = await screen(wall)
    clock.unfreeze()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, date="Sunday, May 3")
        assert not (await state(tab))["fade"]
        await tab.value(f"document.querySelector('{BODY}').style.flex = '0 0 6rem'; true")
        assert await until(lambda: tab.value(
            f"document.querySelector('{BODY}').classList.contains('more-below')"
        ))  # fmt: skip


async def test_a_refresh_keeps_where_a_column_was_scrolled(wall: Scenario) -> None:
    await sixteen_family_todos(wall)
    page = await screen(wall)
    script = re.search(r'<script src="([^"]*wall\.js[^"]*)"', page)
    assert script is not None
    clock.unfreeze()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await the_wall(tab, page, date="Sunday, May 3")
        await tab.value(
            f"var s = document.createElement('script'); s.src = {json.dumps(script.group(1))};"
            "document.head.appendChild(s); true"
        )
        await asyncio.sleep(0.5)
        await tab.value(  # less room, as on the frame (a rule: the page's policy has no <style>)
            "document.styleSheets[document.styleSheets.length - 1].insertRule("
            "'#col-together .wall-col-body { flex: 0 0 24rem; }'); true"
        )
        await tab.value(f"document.querySelector('{BODY}').scrollTop = 120; true")
        assert await tab.value(f"document.querySelector('{BODY}').scrollTop") == 120
        columns = await tab.value("document.getElementById('wall-columns').innerHTML")
        await tab.value(
            "var box = document.getElementById('wall-columns');"
            "var at = {bubbles: true, detail: {target: box}};"
            "box.dispatchEvent(new CustomEvent('htmx:beforeSwap', at));"
            f"box.innerHTML = {json.dumps(columns)};"
            "box.dispatchEvent(new CustomEvent('htmx:afterSwap', at));"
            "true"
        )
        assert await tab.value(f"document.querySelector('{BODY}').scrollTop") == 120
