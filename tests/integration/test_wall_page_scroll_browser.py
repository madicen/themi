"""F71a (bug #310): a whole page over the wall (a person's day, Together) scrolls as one, and at
the end of the scroll its last item sits wholly above "The whole family, at a glance"; with
little on it that bar still sits at the foot of the screen. A re-render of the same page keeps
where it was scrolled to. Headless Chrome at the frame's 1080 x 1920; skipped without Chrome."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_screen import screen, task, wall
from tests.integration.test_wall_top_browser import the_wall
from tests.integration.test_wall_views import get
from tests.scenarios.harness import Scenario
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

PAGE = "#wall-view .wall-page"


async def open_page(s: Scenario, tab: Tab, path: str) -> None:
    page = await screen(s)
    sheet = (await get(s, path)).text
    script = re.search(r'<script src="([^"]*wall\.js[^"]*)"', page)
    assert script is not None
    await the_wall(tab, page, "Wednesday, October 21")
    await tab.value(
        "window.sent = []; window.htmx = { ajax: function (m, u, o) {"
        " window.sent.push([m, u, o.values]); } };"
        f"document.getElementById('wall-view').innerHTML = {json.dumps(sheet)};"
        f"var s = document.createElement('script'); s.src = {json.dumps(script.group(1))};"
        "s.onload = function () { window.wallLoaded = true; };"
        "document.head.appendChild(s); true"
    )
    assert await until(lambda: tab.value(f"!!document.querySelector({json.dumps(PAGE)})"))
    assert await until(lambda: tab.value("window.wallLoaded === true"))  # wall.js listening


async def layout(tab: Tab, items: str) -> dict[str, float]:
    return json.loads(await tab.value(
        "(function () {"
        f" var page = document.querySelector({json.dumps(PAGE)});"
        " var home = page.querySelector('.page-home').getBoundingClientRect();"
        f" var all = page.querySelectorAll({json.dumps(items)});"
        " var last = all[all.length - 1].getBoundingClientRect();"
        " return JSON.stringify({scroll: page.scrollHeight - page.clientHeight,"
        "  top: page.scrollTop, homeTop: home.top, homeBottom: home.bottom,"
        "  lastBottom: last.bottom, height: window.innerHeight}); })()"
    ))  # fmt: skip


async def to_the_end(tab: Tab) -> None:
    await tab.value(
        f"var p = document.querySelector({json.dumps(PAGE)}); p.scrollTop = p.scrollHeight; true"
    )
    await asyncio.sleep(0.1)


async def test_bug_310_a_long_to_do_list_scrolls_clear_of_the_foot_bar(wall: Scenario) -> None:
    for n in range(24):
        await task(wall, "Erin", f"Weigh one 4 x 8 inch sheet of dried kombu, number {n}")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await open_page(wall, tab, f"/wall/view/person/{wall.member('Erin').id}")
        before = await layout(tab, ".page-box .wall-entry")
        assert before["scroll"] > 0  # the page scrolls
        await to_the_end(tab)
        after = await layout(tab, ".page-box .wall-entry")
        assert after["top"] > 0
        assert after["lastBottom"] <= after["homeTop"]  # nothing under the foot bar
        assert after["homeBottom"] <= after["height"]


async def test_with_little_on_it_the_foot_bar_sits_at_the_foot(wall: Scenario) -> None:
    await task(wall, "Erin", "Vet")
    await task(wall, "Erin", "Mail")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await open_page(wall, tab, f"/wall/view/person/{wall.member('Erin').id}")
        seen = await layout(tab, ".page-box .wall-entry")
        assert seen["scroll"] <= 1
        assert seen["homeBottom"] > seen["height"] - 80  # at the foot, not after the list
        assert seen["lastBottom"] <= seen["homeTop"]


async def test_together_scrolls_clear_of_the_foot_bar(wall: Scenario) -> None:
    for n in range(24):
        await task(wall, "Erin", f"A family to-do with a long title, number {n}", both="shared")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await open_page(wall, tab, "/wall/view/together")
        assert (await layout(tab, ".wall-entry"))["scroll"] > 0
        await to_the_end(tab)
        after = await layout(tab, ".wall-entry")
        assert after["lastBottom"] <= after["homeTop"]


async def test_a_re_render_of_the_same_page_keeps_its_scroll(wall: Scenario) -> None:
    for n in range(24):
        await task(wall, "Erin", f"Errand number {n}")
    path = f"/wall/view/person/{wall.member('Erin').id}"
    sheet = (await get(wall, path)).text
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await open_page(wall, tab, path)
        await tab.value(f"document.querySelector({json.dumps(PAGE)}).scrollTop = 600; true")
        await tab.value(
            "var view = document.getElementById('wall-view');"
            "document.dispatchEvent(new CustomEvent('htmx:beforeSwap', {detail: {target: view}}));"
            f"view.innerHTML = {json.dumps(sheet)};"
            "view.dispatchEvent(new CustomEvent('htmx:afterSwap', {bubbles: true})); true"
        )
        assert await tab.value(f"document.querySelector({json.dumps(PAGE)}).scrollTop") == 600


async def test_a_held_task_on_a_scrolled_page_still_shows_delete(wall: Scenario) -> None:
    made = [await task(wall, "Erin", f"Errand number {n}") for n in range(24)]
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await open_page(wall, tab, f"/wall/view/person/{wall.member('Erin').id}")
        await to_the_end(tab)
        held = f'#wall-view [data-task="{made[-1].id}"]'
        box = json.loads(await tab.value(
            f"JSON.stringify(document.querySelector({json.dumps(held)}).getBoundingClientRect())"
        ))  # fmt: skip
        x, y = box["left"] + box["width"] / 2, box["top"] + box["height"] / 2
        await tab.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y,
                       button="left", buttons=1, clickCount=1)  # fmt: skip
        await asyncio.sleep(0.6)  # held
        delete = json.loads(await tab.value(
            "JSON.stringify(document.querySelector('#wall-view .drag-delete')"
            ".getBoundingClientRect())"
        ))  # fmt: skip
        assert delete["height"] > 0
        assert delete["top"] >= 0 and delete["bottom"] <= 1920
        await tab.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y,
                       button="left", buttons=0, clickCount=1)  # fmt: skip
