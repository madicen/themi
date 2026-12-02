"""F69c (Michael, 2026-11-30): the lists at the foot of the wall as a coverflow, driven with a
real pointer in headless Chrome at the frame's 1080 x 1920, as F65j's drags are. Only the
page's own scripts run (wall-fit.js and wall-flow.js); htmx isn't loaded, so a click that
would reach a card's row is recorded instead. Skipped without Chrome."""

from __future__ import annotations

import asyncio
import json
import re
import time

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_list_views import get
from tests.integration.test_wall_person_drag_browser import centre, mouse
from tests.integration.test_wall_screen import screen, wall
from tests.integration.test_wall_top_browser import the_wall
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


def lists(s: Scenario) -> None:
    """Groceries, then three household lists: five slots with Choose lists."""
    s.app.services.get(keys.groceries).add(["milk", "eggs"], by=s.member("Erin"))
    store = s.app.services.get(keys.lists)
    for name, items in (("Hardware store", ["Furnace filter", "AA batteries"]),
                        ("Packing for Tahoe", ["Snow boots", "Tire chains"]),
                        ("Birthday party", ["Balloons"])):  # fmt: skip
        nl = store.create(s.member("Erin"), name, personal=False)
        store.add(nl, items, s.member("Erin"))


async def flow_page(s: Scenario, tab: Tab) -> None:
    page = await screen(s)
    script = re.search(r'<script src="([^"]*wall-flow\.js[^"]*)"', page)
    assert script is not None
    await the_wall(tab, page, "Wednesday, October 21")
    await tab.value(
        "window.reached = [];"
        "document.addEventListener('click', function (e) {"
        " var row = e.target.closest('.small-row, .small-head, .flow-bring');"
        " if (row) window.reached.push(row.className); });"
        f"var s = document.createElement('script'); s.src = {json.dumps(script.group(1))};"
        "document.head.appendChild(s); true"
    )
    assert await until(lambda: tab.value("!!window.themiWallFlow"))
    await tab.value("window.themiWallFlow.start(document.querySelector('[data-flow]')); true")
    await asyncio.sleep(0.6)


async def middle(tab: Tab) -> str:
    return str(await tab.value("document.querySelector('.flow-slot.middle').dataset.flowKey"))


def key(s: Scenario, name: str) -> str:
    store = s.app.services.get(keys.lists)
    return f"list:{next(n.id for n in store.visible(s.member('Erin')) if n.name == name)}"


async def drag(tab: Tab, dx: float, *, quick: bool = False, late: float = 0) -> None:
    """A slow drag (12 moves 50 ms apart, then held still) or a quick flick (2 moves 16 ms
    apart). Each event carries its own time, so the flick's speed doesn't depend on how fast
    a loaded machine delivers them (nightly 2026-12-02: a flick read as a drag). `late`: real
    seconds between the events, as a busy frame delivers them."""
    x, y = await centre(tab, ".flow-slot.middle .small-rows, .flow-slot.middle .wall-card")
    t = time.time()
    await mouse(tab, "mousePressed", x, y, at=t)
    steps, gap = (2, 0.016) if quick else (12, 0.05)
    for step in range(1, steps + 1):
        t += gap
        await asyncio.sleep(late)
        await mouse(tab, "mouseMoved", x + dx * step / steps, y, at=t)
    if not quick:
        t += 0.15  # held still: no fling
        await mouse(tab, "mouseMoved", x + dx, y, at=t)
    await mouse(tab, "mouseReleased", x + dx, y, at=t + 0.016)
    await asyncio.sleep(0.6)


async def test_it_starts_on_groceries_with_turned_sides_flat_names_and_choose_last(
    wall: Scenario,
) -> None:
    lists(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await flow_page(wall, tab)
        assert await middle(tab) == "groceries"
        order = json.loads(await tab.value(
            "JSON.stringify([...document.querySelectorAll('.flow-slot')]"
            ".map(s => s.dataset.flowKey))"
        ))  # fmt: skip
        assert order[0] == "groceries" and order[-1] == "choose" and len(order) == 5
        side = await tab.value("document.querySelectorAll('.flow-slot')[1].style.transform")
        assert "rotateY(-50" in side
        tag = f'[data-flow-tag="{key(wall, "Hardware store")}"]'
        assert float(await tab.value(f"document.querySelector('{tag}').style.opacity")) > 0.9
        assert "rotate" not in await tab.value(f"document.querySelector('{tag}').style.transform")
        assert await tab.value(  # only the middle card can be used
            "document.querySelectorAll('.flow-slot')[1].querySelector('.wall-card').inert"
        )
        bottom = await tab.value(
            "document.querySelector('[data-flow]').getBoundingClientRect().bottom"
        )
        assert bottom <= 1920  # the strip stays on the frame (wall-fit gives the columns less)


async def test_a_drag_moves_one_list_on_and_a_flick_two(wall: Scenario) -> None:
    lists(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await flow_page(wall, tab)
        await drag(tab, -260)
        assert await middle(tab) == key(wall, "Hardware store")
        assert await tab.value("JSON.stringify(window.reached)") == "[]"  # the drag ticked nothing
        await drag(tab, -150, quick=True)
        assert await middle(tab) == key(wall, "Birthday party")
        await drag(tab, 260)
        assert await middle(tab) == key(wall, "Packing for Tahoe")


async def test_a_flick_is_timed_by_its_events_however_late_they_arrive(wall: Scenario) -> None:
    """Nightly 2026-12-02: under load the flick's moves reached the page slowly, its speed was
    read from when they arrived, and it moved one list on instead of two."""
    lists(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await flow_page(wall, tab)
        await drag(tab, -150, quick=True, late=0.3)
        assert await middle(tab) == key(wall, "Packing for Tahoe")


async def test_a_tap_on_a_side_card_brings_it_to_the_middle_and_ticks_nothing(
    wall: Scenario,
) -> None:
    lists(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await flow_page(wall, tab)
        box = json.loads(await tab.value(
            "JSON.stringify(document.querySelectorAll('.flow-slot')[1]"
            ".querySelector('.flow-bring').getBoundingClientRect())"
        ))  # fmt: skip
        x, y = min(box["right"], 1070) - 40, box["top"] + box["height"] / 2
        await mouse(tab, "mousePressed", x, y)
        await mouse(tab, "mouseReleased", x, y)
        await asyncio.sleep(0.6)
        assert await middle(tab) == key(wall, "Hardware store")
        reached = json.loads(await tab.value("JSON.stringify(window.reached)"))
        assert not [r for r in reached if "small-row" in r]


async def test_the_middle_list_stays_through_a_refresh(wall: Scenario) -> None:
    lists(wall)
    clock.resume()
    fresh = (await get(wall, "/wall/part/smalls")).text
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await flow_page(wall, tab)
        await tab.value("window.themiWallFlow.go(document.querySelector('[data-flow]'), 2); true")
        await tab.value(
            "var box = document.getElementById('wall-smalls');"
            f"box.innerHTML = {json.dumps(fresh)};"
            "box.dispatchEvent(new CustomEvent('htmx:afterSwap', {bubbles: true})); true"
        )
        await asyncio.sleep(0.3)
        assert await middle(tab) == key(wall, "Packing for Tahoe")


async def test_reduced_motion_turns_nothing(wall: Scenario) -> None:
    lists(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        reduce = [{"name": "prefers-reduced-motion", "value": "reduce"}]
        await tab.call("Emulation.setEmulatedMedia", features=reduce)
        await flow_page(wall, tab)
        transforms = json.loads(await tab.value(
            "JSON.stringify([...document.querySelectorAll('.flow-slot')]"
            ".map(s => s.style.transform))"
        ))  # fmt: skip
        assert transforms and not [t for t in transforms if "rotate" in t]
        assert await tab.value("document.querySelectorAll('.flow-slot')[1].style.opacity") == "0"


async def test_left_alone_it_stays_on_the_list_chosen(wall: Scenario) -> None:
    """F70d (Michael, 1 Dec: "keeps resetting back to the first one instead of staying on the
    one I selected"): F69c's slide back after two minutes is gone. The old idle attribute is
    set short here; nothing moves."""
    lists(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await flow_page(wall, tab)
        await tab.value("document.querySelector('[data-flow]').dataset.idleAfter = '1'; true")
        await drag(tab, -260)
        assert await middle(tab) == key(wall, "Hardware store")
        await asyncio.sleep(2)
        assert await middle(tab) == key(wall, "Hardware store")


async def test_a_reload_starts_on_the_list_chosen(wall: Scenario) -> None:
    """F70d: the list in the middle is kept in localStorage, so a frame restart or an update
    (a reload of the page) comes back to it."""
    lists(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await flow_page(wall, tab)
        await tab.value("window.themiWallFlow.go(document.querySelector('[data-flow]'), 2); true")
        await tab.value("location.reload(); true")
        await asyncio.sleep(0.5)
        await flow_page(wall, tab)
        assert await middle(tab) == key(wall, "Packing for Tahoe")


async def test_a_list_no_longer_shown_starts_at_the_first(wall: Scenario) -> None:
    lists(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await tab.value("localStorage.setItem('themi.wall.flow', 'list:999'); true")
        await flow_page(wall, tab)
        assert await middle(tab) == "groceries"


async def test_the_strip_is_a_head_and_three_rows_tall(wall: Scenario) -> None:
    """F70d (bug #308, "a lot of empty space after the third item and below that"): the card
    ends just under its third row; no band below it."""
    lists(wall)
    store = wall.app.services.get(keys.lists)
    nl = store.create(wall.member("Erin"), "Christmas gift ideas", personal=False)
    store.add(nl, ["CD", "Snugs", "Basket", "Bottle", "Shirt set"], wall.member("Erin"))
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await flow_page(wall, tab)
        await tab.value("window.themiWallFlow.go(document.querySelector('[data-flow]'), 4); true")
        await asyncio.sleep(0.6)
        gap = await tab.value(
            "(function () { var card = document.querySelector('.flow-slot.middle .wall-card');"
            " var rows = card.querySelectorAll('.small-rows li');"
            " return card.getBoundingClientRect().bottom"
            " - rows[rows.length - 1].getBoundingClientRect().bottom; })()"
        )
        assert 0 <= gap <= 16, gap  # the rows' own padding, about 0.65rem
