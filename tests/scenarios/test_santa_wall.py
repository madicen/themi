"""SN2: Santa's card on the wall on Christmas Eve, and the tracker a tap opens."""

from __future__ import annotations

import html
import json
import re

import httpx

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.family import SeededFamily
from tests.fixtures.santa import eve, go, with_santa
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, words
from tests.scenarios.harness import Scenario


def card(page: str) -> str:
    found = re.search(r'<button type="button" class="wall-santa".*?</button>', page, re.S)
    return html.unescape(words(found[0])).replace("\u00a0", " ") if found else ""


async def see(s: Scenario, path: str = "/wall") -> httpx.Response:
    async with web_client(s) as client:
        await frame(s, client)
        return await client.get(path)


async def test_the_card_on_christmas_eve_a_tap_and_back(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> None:
    async with with_santa(family, fake_telegram, fake_travel) as s:
        go(eve(18, 5))
        page = (await see(s)).text
        shown = card(page)
        assert shown.startswith("In Nuuk")
        assert "miles" not in shown  # the tracker says how far
        assert "Next: St. John's, around 7:30 pm" in shown
        assert "Our house, around 11:45 pm" in shown
        assert 'hx-get="/wall/view/santa"' in page

        tracker = (await see(s, "/wall/view/santa")).text
        assert ">In Nuuk</h3>" in tracker
        # it works by keyboard and says what it is: a real slider, with its label
        assert re.search(r'<label for="santa-slider">[^<]+</label>\s*<input id="santa-slider" '
                         r'type="range"', tracker)  # fmt: skip
        assert "data-close" in tracker  # the way back
        assert "cham-hat" in tracker

        way = (await see(s, "/wall/santa/way")).json()
        assert way["visits"][way["stays"]]["name"] == "Denver"  # till he's sent on
        assert [v["name"] for v in way["visits"] if v["home"]] == ["our house"]
        assert json.dumps(way).find("held") < 0


async def test_only_on_his_night(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> None:
    async with with_santa(family, fake_telegram, fake_travel) as s:
        for moment in (eve(18, day=23), eve(7, 30)):  # the wall wakes at 8
            go(moment)
            assert card((await see(s)).text) == ""
        go(eve(8, 5))
        assert "In Bangkok" not in card((await see(s)).text)
        assert "Manila" in card((await see(s)).text)
        go(eve(23, 20))  # a touch wakes the wall: he's still there, till he's been
        assert "Denver" in card((await see(s)).text)
        go(eve(9, day=26))
        assert card((await see(s)).text) == ""
        assert (await see(s, "/wall/view/santa")).status_code == 404
        assert (await see(s, "/wall/santa/way")).status_code == 404


async def test_with_no_travel_and_on_the_phone(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:
        go(eve(18, 5))
        shown = card((await see(s)).text)
        assert "miles" not in shown and "Our house, around 11:45 pm" in shown
        part = await see(s, "/wall/part/santa")  # it's polled by itself
        assert card(part.text).startswith("In Nuuk")


async def test_he_is_under_the_note_and_not_in_together(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:
        go(eve(18, 5))
        page = (await see(s)).text
        assert page.count('class="wall-santa"') == 1
        at = page.index('class="wall-santa"')
        assert page.index('id="wall-note"') < at < page.index('id="wall-today"')
        for path in ("/wall/part/columns", "/wall/view/together"):
            assert "wall-santa" not in (await see(s, path)).text
        go(eve(9, day=26))
        page = (await see(s)).text  # his place stays, empty, for the next poll to fill
        assert 'id="wall-santa"' in page and card(page) == ""


async def test_the_card_while_he_waits_for_a_word(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:
        go(eve(23, 55))
        shown = card((await see(s)).text)
        assert shown == "Circling Denver Our house, in a while"


async def test_somebody_who_isnt_looking_gets_nothing(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:
        go(eve(18, 5))
        async with web_client(s) as client:
            assert (await client.get("/wall/view/santa")).status_code == 401
            assert (await client.get("/wall/santa/way")).status_code == 401
