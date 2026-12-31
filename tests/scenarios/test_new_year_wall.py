"""NY2: New Year's Eve on the wall: the banner, the countdown a tap opens, and the ball drop
opening itself for the last minute."""

from __future__ import annotations

import html
import json
import re
from datetime import date
from typing import Any

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily, adults
from tests.fixtures.new_year import chosen, eve, go, page, read, with_new_year
from tests.fixtures.web import web_client
from tests.scenarios.harness import Scenario
from themi_home import keys

VIEW = "/wall/view/new-year"
LAYER = "/wall/part/new_year_ball"


def banner(page: str) -> str:
    found = re.search(r'<button type="button" class="wall-ny".*?</button>', page, re.S)
    return " ".join(read(found[0]).split()) if found else ""


def ball(page: str) -> dict[str, Any] | None:
    """What new-year.js is given."""
    found = re.search(r'data-ball="([^"]+)"', page)
    return json.loads(html.unescape(found[1])) if found else None


def born(s: Scenario, name: str, nickname: str = "") -> None:
    store = s.app.store
    child = store.create_child(s.member("Erin"), name, date(2019, 8, 14), nickname=nickname,
                               pronouns="she", guardians=adults(store))  # fmt: skip
    s.app.services.get(keys.children).turn_on(s.member("Erin"), child.id, "school")


async def test_the_evening(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        born(s, "Alexandra", "Allie")
        go(eve(18, 18))
        wall = await page(s)
        assert banner(wall) == "The ball drops tonight Midnight in Rio de Janeiro In 42 min"
        assert 'hx-get="/wall/view/new-year"' in wall
        assert ball(wall) is None  # it's still a while yet

        opened = await page(s, VIEW)
        assert "New Year's Eve" in read(opened) and "Midnight in Rio de Janeiro" in read(opened)
        assert 'data-after="Happy New Year, Allie!"' in html.unescape(opened)
        assert 'data-year="2027"' in opened and "cham-party" in opened
        assert 'data-close-after="0"' in opened and "data-close" in opened
        told = ball(opened)
        assert told is not None
        assert (told["phase"], told["left"], told["fall"]) == ("before", 42 * 60000, 60000)
        assert json.loads(await page(s, "/wall/new-year/ball")) == told
        # neither the frame's words nor its data say when that is
        assert not re.search(r"19:00|7:00|7 pm|1798772400|2027-01-01", opened)

        go(eve(18, 55))  # the page is told when to ask for it
        assert 'data-ball-opens="180000"' in await page(s, LAYER)
        go(eve(18, 58))
        over = ball(await page(s))
        assert over is not None and over["id"] == told["id"]
        go(eve(18, 59, 30))
        assert (ball(await page(s, LAYER)) or {})["phase"] == "falling"
        assert banner(await page(s)).endswith("Rio de Janeiro Now")
        go(eve(19, 0, 1))
        assert (ball(await page(s, LAYER)) or {})["phase"] == "landed"
        assert banner(await page(s)) == "Happy New Year! Midnight in Rio de Janeiro Now"

        go(eve(19, 5))  # over: and nothing says there's another to come
        wall = await page(s)
        assert banner(wall) == "" and ball(wall) is None
        assert ball(await page(s, VIEW)) is None
        go(eve(22))
        assert banner(await page(s)) == ""


async def test_only_that_day(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_new_year(family, fake_telegram) as s:
        for moment in (eve(18, day=30), eve(7, 30)):  # the wall wakes at 8
            go(moment)
            assert banner(await page(s)) == ""
        go(eve(8, 5))
        assert banner(await page(s)).endswith("In 10 h 55")
        go(eve(9, day=1))
        assert banner(await page(s)) == ""
        assert ball(await page(s, LAYER)) is None


async def test_which_drop_the_banner_counts_to(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram, drops_at="19:20") as s:
        go(eve(18, 20))
        assert banner(await page(s)) == "The ball drops tonight Our own midnight In 1 h"
        chosen(s, early_drop=False)
        assert banner(await page(s)) == ("The ball drops tonight Midnight, here at home In 5 h 40")
        # midnight's names nobody, and is in the night's colours
        opened = await page(s, VIEW)
        assert 'data-after="Happy New Year!"' in opened and "ny-night" in opened
        chosen(s, midnight_drop=False)
        assert banner(await page(s)) == ""


async def test_the_names_are_left_out_when_there_are_too_many(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 18))
        assert 'data-after="Happy New Year!"' in await page(s, VIEW)
        born(s, "Allie")
        born(s, "Wren")
        assert 'data-after="Happy New Year, Allie and Wren!"' in await page(s, VIEW)
        for name in ("Bartholomew", "Maximilian", "Persephone"):
            born(s, name)
        assert 'data-after="Happy New Year, everyone!"' in await page(s, VIEW)


async def test_where_it_is_and_who_sees_it(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 18))
        wall = await page(s)
        assert wall.index('id="wall-note"') < wall.index('class="wall-ny"')
        assert wall.index('class="wall-ny"') < wall.index('id="wall-today"')
        assert "home/new-year.js" in wall and "home/new-year.css" in wall
        async with web_client(s) as client:  # nobody's looking
            for path in (VIEW, "/wall/new-year/ball"):
                assert (await client.get(path)).status_code == 401


async def test_the_fireworks_that_were_chosen(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    """NY3."""
    async with with_new_year(family, fake_telegram) as s:
        go(eve(19, 1))
        shown = await page(s, LAYER)
        assert 'data-look="bright"' in shown and "<canvas" in shown and "Send one up" in shown
        # with their sounds, to start (Michael, 31 Dec 2026)
        assert shown.count("audio/pops/pop-") == 3 and 'data-volume="1.0"' in shown
        chosen(s, sound="silent", fireworks="soft")
        shown = await page(s, LAYER)
        assert 'data-look="soft"' in shown and "data-pops" not in shown
        chosen(s, sound="pops")
        chosen(s, fireworks="none")  # the sign and the ball stay lit for as long
        shown = await page(s, LAYER)
        assert "<canvas" not in shown and "Send one up" not in shown
        assert (ball(shown) or {})["phase"] == "landed"
        chosen(s, fireworks_for=2)
        go(eve(19, 2))
        assert ball(await page(s, LAYER)) is None

        chosen(s, fireworks="bright")  # midnight's is soft and silent whatever's chosen
        go(eve(23, 59, 30))
        shown = await page(s, LAYER)
        assert 'data-look="soft"' in shown and "data-pops" not in shown
