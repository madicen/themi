"""KB7: the baby card on the wall, day and night."""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator
from datetime import date, datetime
from html import unescape
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, with_wall, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, baby_logs, shifts
from themi import clock
from themi.accounts import Child
from themi.app import family_modules
from themi.core import keys
from themi_home.wall import WallModule

PACIFIC = ZoneInfo("America/Los_Angeles")
GOLDEN = Path(__file__).parent.parent / "golden"


@pytest.fixture
async def wall(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = with_wall(family, fake_telegram)
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PACIFIC)


async def get_part(s: Scenario, part: str) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        return (await client.get(f"/wall/part/{part}", headers={"HX-Request": "true"})).text


async def post_tap(s: Scenario, **form: str) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        page = await client.get("/wall")
        csrf = page.text.split('"X-CSRF-Token": "')[1].split('"')[0]
        response = await client.post("/wall/baby", data={**form, "csrf": csrf})
        assert response.status_code == 200
        return response.text


def card(html: str) -> str:
    """The card's words, as the family reads them."""
    found = re.search(r'<div class="wall-baby.*?</div>\s*</div>', html, re.DOTALL)
    assert found is not None, "no baby card"
    return unescape(words(found.group(0)))


def golden(name: str, text: str) -> None:
    path = GOLDEN / name
    if os.environ.get("THEMI_WRITE_GOLDEN"):
        path.write_text(text + "\n")
    assert text + "\n" == path.read_text()


def an_afternoon(s: Scenario) -> Child:
    clock.freeze(at(13, 14, 0))
    allie = allie_as_a_baby(s)
    erin = s.member("Erin")
    logs = baby_logs(s)
    logs.log(allie.id, "diaper", {"diaper": "wet"}, at=at(13, 13, 50), by=erin)
    logs.log(allie.id, "feed", {"amount": "4oz", "side": "left"}, at=at(13, 14, 10), by=erin)
    logs.log(allie.id, "sleep", at=at(13, 14, 25), by=erin)
    shifts(s).set(erin, erin, date(2026, 12, 13))
    clock.freeze(at(13, 15, 0))
    return allie


async def test_the_day_layout(wall: Scenario) -> None:
    an_afternoon(wall)
    text = card(await get_part(wall, "columns"))
    golden("baby_card_day.txt", text)
    assert "total" not in text.lower()


async def test_the_night_layout(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    husband = wall.member("Husband")
    shifts(wall).set(husband, husband, date(2026, 12, 13))
    logs = baby_logs(wall)
    logs.log(allie.id, "wake", at=at(14, 0, 30), by=husband)
    logs.log(allie.id, "feed", {"amount": "4oz"}, at=at(14, 0, 40), by=husband)
    logs.log(allie.id, "sleep", at=at(14, 1, 5), by=husband)
    clock.freeze(at(14, 3, 10))
    golden("baby_card_night.txt", card(await get_part(wall, "night")))


async def test_a_tap_logs_it(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    html = await post_tap(wall, child=str(allie.id), kind="wake", amount="", diaper="")
    assert "Allie · awake 0 min" in card(html)
    last = baby_logs(wall).last(allie.id, "wake")
    assert last is not None and last.at == clock.now() and last.logged_by is None
    # at night on a frame, it's the parent on shift's
    clock.freeze(at(14, 2, 0))
    await post_tap(wall, child=str(allie.id), kind="feed", amount="4oz", diaper="", part="night")
    fed = baby_logs(wall).last(allie.id, "feed")
    assert fed is not None and fed.by_name == "Erin" and fed.details == {"amount": "4oz"}
    # nothing that isn't a button
    await post_tap(wall, child=str(allie.id), kind="dose", amount="", diaper="")
    assert baby_logs(wall).last(allie.id, "dose") is None


async def test_no_card_without_a_baby(wall: Scenario) -> None:
    clock.freeze(at(13, 15, 0))
    erin = wall.member("Erin")
    wall.app.store.create_child(
        erin, "Beatrice", date(2026, 9, 1), nickname="Bea", pronouns="she"
    )  # stage off
    assert "wall-baby" not in await get_part(wall, "columns")


async def test_no_card_without_the_module(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    clock.freeze(at(13, 15, 0))
    options = connector_options(timezone=family.family.timezone)
    modules = [m for m in family_modules(**options) if m.name != "children_baby"]
    off = Scenario(family, fake_telegram, modules=[*modules, WallModule()])
    await off.start()
    try:
        assert off.app.services.maybe(keys.baby_wall) is None
        assert "wall-baby" not in await get_part(off, "columns")
    finally:
        await off.stop()


async def test_f88_no_card_by_day_until_something_is_logged(wall: Scenario) -> None:
    clock.freeze(at(13, 15, 0))
    allie, erin = allie_as_a_baby(wall), wall.member("Erin")
    assert "wall-baby" not in await get_part(wall, "columns")
    shifts(wall).set(erin, erin, date(2026, 12, 13))
    baby_logs(wall).log(allie.id, "dose", {"medicine": "Tylenol"}, by=erin)
    assert "wall-baby" not in await get_part(wall, "columns")  # the card doesn't show a dose
    clock.freeze(at(14, 2, 0))  # at night, who's on is worth reading
    assert "Erin is on tonight" in words(await get_part(wall, "night"))
    clock.freeze(at(14, 15, 0))
    baby_logs(wall).log(allie.id, "feed", {"amount": "4oz"}, by=erin)
    assert "Last fed" in card(await get_part(wall, "columns"))


async def test_f89_a_second_down_on_the_wall_keeps_the_naps_start(wall: Scenario) -> None:
    allie = an_afternoon(wall)  # down since 2:25, no waking ever logged
    html = await post_tap(wall, child=str(allie.id), kind="sleep", amount="", diaper="")
    text = card(html)
    assert "Nap from 2:25 pm" in text and "She's up" in text and "Down" not in text
    await post_tap(wall, child=str(allie.id), kind="wake", amount="", diaper="")
    clock.freeze(at(13, 15, 20))
    text = card(await post_tap(wall, child=str(allie.id), kind="wake", amount="", diaper=""))
    assert "Allie · awake 20 min" in text and "Down for a nap" in text


async def test_f91_the_wall_asks_how_much(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    logs = baby_logs(wall)
    html = await post_tap(wall, child=str(allie.id), ask="feed")
    text = card(html)
    assert "How much? 3oz 4oz 5oz No amount Back" in text and "She's up" not in text
    assert "data-hold-for" in html  # the columns' refresh waits for the answer
    assert "How much?" not in card(await post_tap(wall, child=str(allie.id), back="1"))
    text = card(await post_tap(wall, child=str(allie.id), kind="feed", amount="5oz", diaper=""))
    assert "Last fed 3:00 pm, 5oz" in text and "Undo 5oz feed" in text
    fed = logs.last(allie.id, "feed")
    assert fed is not None
    text = card(await post_tap(wall, child=str(allie.id), undo=fed.key))
    assert "Last fed 2:10 pm, 4oz" in text and "Undo" not in text  # a second tap finds nothing
    # at night it's the night card that asks
    clock.freeze(at(14, 2, 0))
    html = await post_tap(wall, child=str(allie.id), ask="feed", part="night")
    assert "wall-baby-night" in html and "How much?" in card(html)


async def test_f91_undo_goes_after_ten_minutes(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    logs = baby_logs(wall)
    logs.log(allie.id, "diaper", {"diaper": "wet"})
    assert "Undo wet diaper" in card(await get_part(wall, "columns"))
    clock.freeze(at(13, 15, 11))
    assert "Undo" not in card(await get_part(wall, "columns"))
    wet = logs.last(allie.id, "diaper")
    assert wet is not None
    await post_tap(wall, child=str(allie.id), undo=wet.key)  # from a page left open
    assert logs.last(allie.id, "diaper") == wet


async def test_f91_nursing_stays_one_tap(wall: Scenario) -> None:
    clock.freeze(at(13, 15, 0))
    allie = allie_as_a_baby(wall)
    baby_logs(wall).log(allie.id, "feed", {"side": "left"}, at=at(13, 12, 0))
    html = await get_part(wall, "columns")
    assert '"ask"' not in html and "Log a feed" in card(html)


async def test_f92_the_wall_asks_which_diaper(wall: Scenario) -> None:
    allie = an_afternoon(wall)
    assert "Log a diaper" in card(await get_part(wall, "columns"))
    text = card(await post_tap(wall, child=str(allie.id), ask="diaper"))
    assert "Wet, dirty or both? Wet Dirty Both Back" in text
    text = card(await post_tap(wall, child=str(allie.id), kind="diaper", diaper="dirty"))
    assert "Last diaper 3:00 pm" in text and "Undo dirty diaper" in text
    clock.freeze(at(14, 2, 0))
    text = card(await post_tap(wall, child=str(allie.id), ask="diaper", part="night"))
    assert "Wet, dirty or both?" in text
