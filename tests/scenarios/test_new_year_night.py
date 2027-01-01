"""NY6: midnight's drop over the night screen, the line on it, and New Year's morning."""

from __future__ import annotations

import re

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import chosen, eve, go, new_year, page, read, with_new_year
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario
from tests.scenarios.test_new_year_wall import ball, born
from themi_home.wall_view import WallView

MORNING = "/wall/part/new_year_morning"
AGAIN = "/wall/view/new-year?again=1"
LAYER = "/wall/part/new_year_ball"


async def night(s: Scenario) -> str:
    return " ".join(read(await page(s, "/wall/part/night")).split())


async def morning(s: Scenario) -> str:
    return " ".join(read(await page(s, MORNING)).split())


async def test_the_whole_night(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        born(s, "Alexandra", "Allie")
        go(eve(19, 1))
        assert (ball(await page(s, LAYER)) or {})["phase"] == "landed"
        go(eve(22, 50))
        assert "2027" not in await night(s)  # not the wall's bedtime yet
        assert await morning(s) == ""
        go(eve(23, 10))
        said = await night(s)
        assert "It's 2027 in Denver. We're next." in said and " Us " in said
        assert "19:00" not in said and "7 pm" not in said

        go(eve(23, 58, 30))
        shown = await page(s, LAYER)
        assert (ball(shown) or {})["phase"] == "before"
        assert "ny-night" in shown and "data-works-at-night" in shown
        assert 'data-pops=""' in shown or "data-pops" not in shown  # silent, whatever's chosen
        go(eve(0, 0, 30, day=1))
        shown = await page(s, LAYER)
        assert (ball(shown) or {})["phase"] == "landed"
        assert "Happy New Year!" in shown and "Allie" not in shown
        go(eve(0, 3, day=1))
        assert ball(await page(s, LAYER)) is None
        assert "It's 2027 here." in await night(s)
        go(eve(0, 59, day=1))
        assert "It's 2027 here." in await night(s) and await morning(s) == ""
        go(eve(1, 1, day=1))
        assert "2027" not in await night(s)

        go(eve(6, 20, day=1))
        shown = await morning(s)
        assert shown == (
            "Friday, January 1 It's 2027. It's 6:20 am. The grown-ups are up around 8 am. "
            "A story Fireworks again Close"
        )
        assert not re.search(r"(?i)\b(sleep|bed|bedtime|7 pm|19:00)\b", await page(s, MORNING))
        again = ball(await page(s, AGAIN))
        assert again is not None
        assert (again["id"], again["phase"], again["show"]) == ("2026-again", "landed", 60000)
        go(eve(8, 30, day=1))
        assert "It's 8:30 am. A story Fireworks again" in await morning(s)
        go(eve(9, 0, day=1))
        assert await morning(s) == ""
        assert ball(await page(s, AGAIN)) is None


async def test_with_neither_drop(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram, early_drop=False, midnight_drop=False) as s:
        go(eve(23, 30))
        assert "2027" not in await night(s)
        go(eve(23, 59, 30))
        assert ball(await page(s, LAYER)) is None
        go(eve(0, 30, day=1))
        assert "2027" not in await night(s)
        go(eve(6, 20, day=1))
        assert await morning(s) == ""


async def test_midnights_alone_and_without_fireworks(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(
        family, fake_telegram, early_drop=False, fireworks="none", up_at="07:30"
    ) as s:
        go(eve(6, 20, day=1))
        shown = await morning(s)
        assert "The grown-ups are up around 7:30 am. A story Close" in shown
        assert ball(await page(s, AGAIN)) is None
        go(eve(8, 30, day=1))
        assert await morning(s) == ""


async def test_no_morning_when_nothing_dropped(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    """The children's waited for a word that never came, and midnight's is off."""
    async with with_new_year(family, fake_telegram, wait_for_word=True, midnight_drop=False) as s:
        go(eve(6, 20, day=1))
        assert await morning(s) == ""


async def test_a_bedtime_after_midnight(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        s.app.store.set_household_value("wall", "bedtime", "00:15")
        go(eve(23, 30))
        assert "2027" not in await night(s)
        go(eve(0, 20, day=1))
        assert "It's 2027 here." in await night(s)
        s.app.store.set_household_value("wall", "bedtime", "02:00")
        go(eve(1, 30, day=1))
        assert await morning(s) == ""  # the grown-ups' evening isn't over
        go(eve(2, 1, day=1))
        assert "It's 2027." in await morning(s)


async def test_closed_on_one_frame_and_gone_on_the_other(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(6, 20, day=1))
        async with web_client(s) as client:
            await frame(s, client)
            csrf = (await client.get("/wall")).text.split('"X-CSRF-Token": "')[1].split('"')[0]
            closed = await client.post("/wall/new-year/close", headers={"X-CSRF-Token": csrf})
            assert closed.status_code == 200 and read(closed.text).strip() == ""
        assert await morning(s) == ""  # another frame
        assert ball(await page(s, AGAIN)) is None


async def test_a_paired_frame_only(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(6, 20, day=1))
        async with web_client(s) as client:
            await client.post("/wall/new-year/close")
        assert new_year(s).side.row().get("closed_at") is None


@pytest.mark.parametrize(("hour", "day"), [(23, 31), (6, 1)])
async def test_the_walls_alerts_still_come(
    family: SeededFamily, fake_telegram: FakeTelegram, hour: int, day: int
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(hour, 59 if hour == 23 else 0, 30, day=day))
        layers, quiet = WallView(s.app.services).layers()
        assert any(card.name.startswith("new_year") and card.shown for card in layers)
        assert not quiet


async def test_the_away_screen_is_over_it(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        chosen(s, early_drop=False)
        css = await page(s, "/static/home/wall.css")
        away = re.search(r"\.wall-away \{[^}]*z-index: (\d+)", css)
        mine = re.findall(r"z-index: (\d+)", await page(s, "/static/home/new-year.css"))
        assert away is not None and all(int(z) < int(away[1]) for z in mine)
