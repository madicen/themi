"""F103e (bug #361): a task moved in chat to a later routine leaves a line in its place for an
hour, saying where it went, with Undo; and the open wall hears of a change to a task or a
routine within seconds. Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest

from tests.fakes.cozyla import FakeCozyla
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_list_views import post
from tests.integration.test_wall_page_scroll_browser import open_page
from tests.integration.test_wall_screen import column, screen, task, with_wall
from tests.integration.test_wall_views import get
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys

REFILL = "Refill the water tank"


@pytest.fixture
async def wall(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_cozyla: FakeCozyla
) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram, cozyla=fake_cozyla)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


async def moved(s: Scenario, who: str = "Erin") -> int:
    made = await task(s, "Erin", REFILL)
    s.primary.queue_tool_call(
        "add_to_wall_routine",
        {"title": REFILL, "part": "Evening", "repeat": "today", "position": "end",
         "task_id": made.id},
    )  # fmt: skip
    s.primary.queue_text("")
    await s.say(who, "Move refill the water tank to my evening routine")
    return made.id


async def her_column(s: Scenario) -> str:
    return column(await screen(s), f"m{s.member('Erin').id}")


def line(html: str, task_id: int) -> str:
    """The moved task's row, its tags gone."""
    found = re.search(rf'data-key="moved-{task_id}">(.*?)</li>', html, re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", found[1]).split()) if found else ""


async def test_the_moved_task_says_where_it_went_for_an_hour(wall: Scenario) -> None:
    task_id = await moved(wall)
    page = f"/wall/view/person/{wall.member('Erin').id}"
    for html in (await her_column(wall), (await get(wall, page)).text):
        shown = line(html, task_id)
        assert REFILL in shown and "this evening" in shown and shown.endswith("Undo")
    assert "Evening routine" in (await get(wall, page)).text  # there, folded, before any sync
    clock.advance(timedelta(minutes=59))
    assert line(await her_column(wall), task_id)
    clock.advance(timedelta(minutes=1))
    assert not line(await her_column(wall), task_id)


async def test_a_partners_says_whose_routine(wall: Scenario) -> None:
    task_id = await moved(wall, "Husband")
    assert "Husband's evening routine" in line(await her_column(wall), task_id).replace(
        "&#39;", "'"
    )


async def test_undo_puts_the_task_back_and_takes_the_step_off(
    wall: Scenario, fake_cozyla: FakeCozyla
) -> None:
    task_id = await moved(wall)
    await post(wall, "/wall/columns/move", op="undo_moved", task=str(task_id))
    assert wall.app.services.get(keys.taskboard).get(task_id).status == "open"
    html = await her_column(wall)
    assert REFILL in html and not line(html, task_id)
    await wall.run_periodic("routines.wall")
    assert fake_cozyla.routines == {}
    routines = wall.app.services.get(keys.routines)
    evening = routines.find(wall.member("Erin"), "Evening")
    assert evening is not None and routines.items(evening) == []


async def test_the_mark_changes_with_a_task_or_a_routine_only(wall: Scenario) -> None:
    async def mark() -> str:
        return (await get(wall, "/wall/alerts/mark")).headers["X-Day-Mark"]

    marks = [await mark()]
    clock.advance(timedelta(minutes=2))
    assert await mark() == marks[0]
    made = await task(wall, "Erin", "Vet")
    marks.append(await mark())
    await wall.app.services.get(keys.taskboard).update(made.id, wall.member("Erin"), title="Vets")
    marks.append(await mark())
    routines = wall.app.services.get(keys.routines)
    evening = routines.find(wall.member("Erin"), "Evening")
    assert evening is not None
    item = routines.add_item(evening, "Gym bag")
    marks.append(await mark())
    routines.tick(item, wall.today())
    marks.append(await mark())
    assert len(set(marks)) == len(marks)


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
async def test_an_open_page_is_drawn_again_when_the_mark_changes(wall: Scenario) -> None:
    await task(wall, "Erin", "Vet")
    clock.resume()
    path = f"/wall/view/person/{wall.member('Erin').id}"
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await tab.value(
            "window.mark = 'a'; window.fetch = function () { return Promise.resolve({ok: true,"
            " headers: {get: function () { return window.mark; }},"
            " text: function () { return Promise.resolve(''); }}); }; true"
        )
        await open_page(wall, tab, path)
        await tab.value("window.fired = []; window.htmx.trigger = function (t, n) {"
                        " window.fired.push(n); }; true")  # fmt: skip
        await asyncio.sleep(3.5)  # the mark is asked for every 3 seconds
        assert await tab.value("window.sent.length") == 0  # the same mark: nothing
        bar = "document.querySelector('.sheet-person').insertAdjacentHTML('afterbegin', "
        await tab.value(bar + "'<p id=\"bar\" data-undo-for=\"8\"></p>'); window.mark = 'b'; true")
        await asyncio.sleep(3.5)  # the mark is asked for every 3 seconds
        assert await tab.value("window.sent.length") == 0  # its Undo is up: it waits
        await tab.value("document.getElementById('bar').remove(); true")
        await asyncio.sleep(3.5)
        assert await tab.value("window.sent.length") == 1
        assert await tab.value("window.sent[0][1]") == path
        assert await tab.value("window.fired.join()") == "wall-refresh"
