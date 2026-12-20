"""F70f (Michael, 1 Dec): the home screen's columns are held and dragged with a real pointer in
headless Chrome at the frame's 1080 x 1920, as the drilled-in pages are (F64i, F65j). The
server's side is in test_wall_column_moves; `htmx.ajax` is stood in for. Skipped without
Chrome."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_person_drag_browser import centre, mouse
from tests.integration.test_wall_screen import screen, task, wall
from tests.integration.test_wall_top_browser import the_wall
from tests.scenarios.harness import Scenario
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

SENT = "JSON.stringify(window.sent)"


async def home(s: Scenario, tab: Tab) -> None:
    page = await screen(s)
    script = re.search(r'<script src="([^"]*wall\.js[^"]*)"', page)
    assert script is not None
    await the_wall(tab, page, "Wednesday, October 21")
    await tab.value(
        "window.sent = []; window.htmx = { ajax: function (m, u, o) {"
        " window.sent.push([m, u, o.target, o.values]); } };"
        f"var s = document.createElement('script'); s.src = {json.dumps(script.group(1))};"
        "s.onload = function () { window.wallLoaded = true; };"
        "document.head.appendChild(s); true"
    )
    assert await until(lambda: tab.value("!!document.querySelector('#wall-columns [data-drag]')"))
    assert await until(lambda: tab.value("window.wallLoaded === true"))  # wall.js listening


async def hold(tab: Tab, x: float, y: float) -> None:
    await mouse(tab, "mousePressed", x, y)
    await asyncio.sleep(0.6)  # past the 450 ms hold


async def glide(tab: Tab, x: float, y: float, tx: float, ty: float) -> None:
    for step in range(1, 9):
        await mouse(tab, "mouseMoved", x + (tx - x) * step / 8, y + (ty - y) * step / 8)
        await asyncio.sleep(0.02)


async def test_reordered_in_its_own_column(wall: Scenario) -> None:
    vet, _, gate = [await task(wall, "Erin", t) for t in ("Vet", "Mail", "Gate")]
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)
        x, y = await centre(tab, f'#wall-columns [data-task="{gate.id}"]')
        _, ty = await centre(tab, f'#wall-columns [data-task="{vet.id}"]')
        await hold(tab, x, y)
        assert await tab.value("!document.querySelector('.wall-drop-delete').hidden")
        await glide(tab, x, y, x, ty - 20)
        await mouse(tab, "mouseReleased", x, ty - 20)
        moved = {"task": str(gate.id), "op": "move", "before": str(vet.id),
                 "to": str(wall.member("Erin").id)}  # fmt: skip
        assert json.loads(await tab.value(SENT)) == [
            ["POST", "/wall/columns/move", "#wall-columns", moved]
        ]
        assert await tab.value("document.querySelector('.wall-drop-delete').hidden")


async def test_dragged_into_another_column(wall: Scenario) -> None:
    vet = await task(wall, "Erin", "Vet")
    roof = await task(wall, "Husband", "Roof")
    him = wall.member("Husband")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)
        x, y = await centre(tab, f'#wall-columns [data-task="{vet.id}"]')
        tx, ty = await centre(tab, f'#wall-columns [data-task="{roof.id}"]')
        await hold(tab, x, y)
        await glide(tab, x, y, tx, ty - 20)
        outlined = await tab.value(
            "[...document.querySelectorAll('.wall-col.drop-over')].map(c => c.id).join()"
        )
        assert outlined == f"col-m{him.id}"
        await mouse(tab, "mouseReleased", tx, ty - 20)
        moved = {"task": str(vet.id), "op": "move", "before": str(roof.id), "to": str(him.id)}
        assert json.loads(await tab.value(SENT)) == [
            ["POST", "/wall/columns/move", "#wall-columns", moved]
        ]


async def test_the_held_task_follows_the_finger_sideways(wall: Scenario) -> None:
    """A held task moves under the finger both ways, not only up and down (it was pinned to
    its own column's left edge while the drop still went where the finger was)."""
    vet = await task(wall, "Erin", "Vet")
    roof = await task(wall, "Husband", "Roof")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)
        x, y = await centre(tab, f'#wall-columns [data-task="{vet.id}"]')
        tx, ty = await centre(tab, f'#wall-columns [data-task="{roof.id}"]')
        await hold(tab, x, y)
        await glide(tab, x, y, tx, ty - 20)
        held = await centre(tab, f'#wall-columns [data-task="{vet.id}"].held')
        assert held[0] == pytest.approx(tx, abs=2)
        assert held[1] == pytest.approx(ty - 20, abs=2)
        await mouse(tab, "mouseReleased", tx, ty - 20)


async def test_a_chore_held_over_a_column_with_none_finds_its_place(wall: Scenario) -> None:
    """Husband has no chores today: his Chores shows while Erin's chore is over his column."""
    chore = await task(wall, "Erin", "Clean the bird cage", chore=True, due=wall.today())
    await task(wall, "Husband", "Roof")
    him = wall.member("Husband")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)
        spare = f'#col-m{him.id} [data-spare="chores"]'
        assert await tab.value(f"document.querySelector('{spare}').hidden")
        x, y = await centre(tab, f'#wall-columns [data-task="{chore.id}"]')
        tx, ty = await centre(tab, f"#col-m{him.id} .wall-col-head")
        await hold(tab, x, y)
        await glide(tab, x, y, tx, ty + 120)
        assert not await tab.value(f"document.querySelector('{spare}').hidden")
        await mouse(tab, "mouseReleased", tx, ty + 120)
        sent = json.loads(await tab.value(SENT))
        moved = {"task": str(chore.id), "op": "move", "before": "", "to": str(him.id)}
        assert sent == [["POST", "/wall/columns/move", "#wall-columns", moved]]
        assert await tab.value(f"document.querySelector('{spare}').hidden")


async def test_dropped_on_delete(wall: Scenario) -> None:
    vet = await task(wall, "Erin", "Vet")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)
        x, y = await centre(tab, f'#wall-columns [data-task="{vet.id}"]')
        await hold(tab, x, y)
        dx, dy = await centre(tab, ".wall-drop-delete")
        await glide(tab, x, y, dx, dy)
        assert await tab.value(
            "document.querySelector('.wall-drop-delete').classList.contains('over')"
        )
        await mouse(tab, "mouseReleased", dx, dy)
        assert json.loads(await tab.value(SENT)) == [
            ["POST", "/wall/columns/move", "#wall-columns", {"task": str(vet.id), "op": "delete"}]
        ]


async def test_a_quick_move_isnt_a_hold_and_a_tap_still_ticks(wall: Scenario) -> None:
    vet = await task(wall, "Erin", "Vet")
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await home(wall, tab)
        await tab.value(
            "window.ticks = 0; document.addEventListener('click', function (e) {"
            " if (e.target.closest('.wall-item')) window.ticks++; }); true"
        )
        x, y = await centre(tab, f'#wall-columns [data-task="{vet.id}"]')
        await mouse(tab, "mousePressed", x, y)
        await glide(tab, x, y, x, y - 60)  # moved at once: a scroll, not a hold
        await asyncio.sleep(0.6)
        await mouse(tab, "mouseReleased", x, y - 60)
        assert await tab.value("document.querySelector('.wall-drop-delete').hidden")
        assert json.loads(await tab.value(SENT)) == []
        await tab.tap(x, y)
        assert await tab.value("window.ticks") == 1  # a tap ticks (htmx's own)
        assert json.loads(await tab.value(SENT)) == []  # and opens no editor (F65k is pages only)
