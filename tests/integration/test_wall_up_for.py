"""BO10: "Up for something?" on the wall, at the top of a resting person's column and their
phone page. One thing, only when asked; nothing on it says why. Wednesday 21 October 2026."""

from __future__ import annotations

import html
import re

import httpx
import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_landscape_browser import box, drawn
from tests.integration.test_wall_list_views import csrf
from tests.integration.test_wall_resting import col, rests
from tests.integration.test_wall_screen import frame, screen, task, wall, with_wall, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys
from themi.standard import burnout_offers as up
from themi_home.wall_view import WallView

__all__ = ["wall"]  # the fixture


async def two(s: Scenario) -> None:
    await task(s, "Erin", "Water the basil")
    await task(s, "Erin", "Reply to Grandma")


async def press(s: Scenario, client: httpx.AsyncClient, op: str, part: str = "columns") -> str:
    answer = await client.post(
        "/wall/up-for",
        data={"member": str(s.member("Erin").id), "op": op, "part": part},
        headers={"X-CSRF-Token": await csrf(client)},
    )
    assert answer.status_code == 200
    return answer.text


def card(page: str) -> str:
    found = re.search(r'<div class="wall-up-for"[^>]*>(.*?)</div><!-- /up-for -->', page, re.S)
    return html.unescape(words(found[1])) if found else ""


async def test_the_card_asks_and_nothing_says_why(wall: Scenario) -> None:
    await two(wall)
    assert up.TITLE not in await screen(wall)  # not resting: no card
    await rests(wall)
    page = await screen(wall)
    hers = col(wall, page, "Erin")
    assert card(page) == f"{up.TITLE} {up.ASKING} {up.SHOW}"
    assert hers.index(up.TITLE) < hers.index("The rest is kept.")
    assert up.TITLE not in col(wall, page, "Husband")
    for word in ("burnout", "burnt out", "rest mode", "resting", "empty,"):
        assert word not in words(page).lower()


async def test_show_something_else_and_not_now(wall: Scenario) -> None:
    await two(wall)
    await rests(wall)
    async with web_client(wall) as client:
        await frame(wall, client)
        shown = card(await press(wall, client, "show"))
        assert "Water the basil" in shown and up.OTHER in shown and up.NOT_NOW in shown
        assert "since" not in shown.lower()
        assert "Reply to Grandma" in card(await press(wall, client, "other"))
        assert "Water the basil" in card(await press(wall, client, "other"))  # round again
        assert card(await press(wall, client, "not_now")) == f"{up.TITLE} {up.ASKING} {up.SHOW}"
    assert wall.app.db.query("SELECT * FROM burnout_offers") == []


async def test_the_ring_ticks_it_and_undo_takes_it_back(wall: Scenario) -> None:
    basil = await task(wall, "Erin", "Water the basil")
    await rests(wall)
    board = wall.app.services.get(keys.taskboard)
    async with web_client(wall) as client:
        await frame(wall, client)
        await press(wall, client, "show")
        done = card(await press(wall, client, "tick"))
        assert board.get(basil.id).status == "done"
        assert "Water the basil" in done and "Undo" in done and up.ANOTHER in done
        hers = col(wall, await screen(wall), "Erin")
        assert hers.count("Water the basil") == 1  # on the card, not struck through below it
        again = card(await press(wall, client, "undo"))
        assert board.get(basil.id).status == "open"
        assert "Water the basil" in again and up.OTHER in again


async def test_on_the_phone_it_answers_with_the_page(wall: Scenario) -> None:
    await two(wall)
    await rests(wall)
    who = f"/wall/view/person/{wall.member('Erin').id}?short=1"
    async with web_client(wall) as client:
        await frame(wall, client)
        assert up.SHOW in card((await client.get(who)).text)
        page = await press(wall, client, "show", part="person")
        assert "sheet-person" in page and "Water the basil" in card(page)


async def test_asks_for_one_passes_one_by_and_ticks_the_next(wall: Scenario) -> None:
    """The prompt's scenario: Erin rests, asks for one, passes it by, ticks the next. Nobody is
    told anything about it, and the column says nothing about why."""
    await two(wall)
    await task(wall, "Erin", "Sort the garage")
    await rests(wall)
    sent = {name: len(wall.inbox(name)) for name in ("Erin", "Husband")}
    board = wall.app.services.get(keys.taskboard)
    async with web_client(wall) as client:
        await frame(wall, client)
        assert "Water the basil" in card(await press(wall, client, "show"))
        assert "Reply to Grandma" in card(await press(wall, client, "other"))
        await press(wall, client, "tick")
    ticked = [t for t in board.open_for(wall.member("Erin")) if t.title == "Reply to Grandma"]
    assert ticked == []
    basil = [t for t in board.open_for(wall.member("Erin")) if t.title == "Water the basil"]
    assert basil  # passed by: still open, and nothing says so
    assert {name: len(wall.inbox(name)) for name in sent} == sent
    hers = html.unescape(col(wall, await screen(wall), "Erin"))
    assert "Reply to Grandma" in hers and up.ANOTHER in hers


async def test_the_wall_without_the_module(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    scenario = with_wall(family, fake_telegram)
    await scenario.start()
    try:
        await two(scenario)
        await rests(scenario)
        scenario.app.services.provide(keys.burnout, None)
        view = WallView(scenario.app.services)
        assert view.offer(scenario.member("Erin")) is None
        assert all(c.offer is None for c in view.columns())
    finally:
        await scenario.stop()


@pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")
@pytest.mark.parametrize(("width", "height"), [(1080, 1920), (1920, 1080)])
async def test_the_card_is_seen(wall: Scenario, width: int, height: int) -> None:
    await two(wall)
    await rests(wall)
    async with web_client(wall) as client:
        await frame(wall, client)
        await press(wall, client, "show")
    page = await screen(wall)
    clock.resume()
    here = f"#col-m{wall.member('Erin').id}"
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=width, height=height) as tab:
        await drawn(tab, page)
        shown = await box(tab, f"{here} .wall-up-for")
        ring = await box(tab, f"{here} .wall-up-for-item")
        foot = await box(tab, f"{here} .wall-col-foot")
        assert shown["height"] > 0 and shown["right"] <= width
        assert shown["left"] == pytest.approx(foot["left"], abs=1)
        assert ring["height"] >= 44 and ring["bottom"] <= shown["bottom"]
