"""SN4: Santa's line on the night screen, and Christmas morning once he's been."""

from __future__ import annotations

import html
import re
from pathlib import Path

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.family import SeededFamily
from tests.fixtures.santa import eve, go, with_santa
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, words
from tests.scenarios.harness import Scenario
from tests.unit.test_wall_look import contrast
from themi_home import keys

LAYER = "/wall/part/santa_morning"


async def part(s: Scenario, path: str) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        return html.unescape(words((await client.get(path)).text)).replace("\u00a0", " ")


async def night(s: Scenario) -> str:
    return await part(s, "/wall/part/night")


async def say(s: Scenario, name: str, op: str) -> str:
    side = s.app.services.get(keys.santa).side
    return await side.asked(s.member(name), op, "Santa")


async def test_a_night_with_the_word(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> None:
    async with with_santa(family, fake_telegram, fake_travel) as s:
        go(eve(22, 50))
        assert "Santa" not in await night(s)  # not the wall's bedtime yet
        go(eve(23, 10))
        assert "Santa's in Denver. Chicago Denver Us Honolulu North Pole" in await night(s)
        go(eve(23, 35))
        assert "Santa's between Denver and our house." in await night(s)
        await say(s, "Erin", "hold")
        go(eve(23, 55))
        assert "Santa's circling Denver." in await night(s)
        await say(s, "Husband", "send_on")
        go(eve(0, 16, day=25))
        assert "Santa's at our house." in await night(s)
        assert await part(s, LAYER) == ""
        await say(s, "Husband", "been")
        assert "Santa" not in await night(s)

        go(eve(5, 52, day=25))
        assert "Santa" not in await night(s)
        shown = await part(s, LAYER)
        assert shown == (
            "Friday, December 25 He's been. Around 12:15 am, after a while circling Denver. "
            "It's 5:52 am. The grown-ups are up around 7 am. A story See where he went Close"
        )
        assert not re.search(r"(?i)\b(sleep|bed|bedtime|good|nice|naughty)\b", shown)
        assert "He's been" in await part(s, "/wall")
        assert "Where's Santa" in await part(s, "/wall/view/santa")  # where he went
        go(eve(7, 30, day=25))
        assert "It's 7:30 am. A story See where he went" in await part(s, LAYER)
        go(eve(8, 0, day=25))
        assert await part(s, LAYER) == ""


async def test_a_night_without_it(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> None:
    async with with_santa(family, fake_telegram, fake_travel) as s:
        go(eve(0, 30, day=25))
        assert "Santa's circling Denver." in await night(s)
        for hour in (4, 5, 9, 15):  # an early child finds nothing half said
            go(eve(hour, 1, day=25))
            assert "Santa" not in await part(s, "/wall")
            assert await part(s, LAYER) == ""
            assert "Santa" not in await part(s, "/wall/view/santa")


async def test_closed_on_one_frame_is_gone_on_the_other(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:
        s.app.store.set_household_value("santa", "wait_for_word", False)
        s.app.store.set_household_value("santa", "up_at", "06:30")
        go(eve(6, day=25))
        assert "Around 11:45 pm. It's 6 am. The grown-ups are up around 6:30 am" in (
            await part(s, LAYER)
        )
        async with web_client(s) as client:
            assert (await client.post("/wall/santa/close")).status_code in (401, 403)
            await frame(s, client)
            page = (await client.get("/wall")).text
            csrf = page.split('"X-CSRF-Token": "')[1].split('"')[0]
            closed = await client.post("/wall/santa/close", headers={"X-CSRF-Token": csrf})
            assert closed.status_code == 200 and words(closed.text) == ""
        assert await part(s, LAYER) == ""


async def test_not_on_other_nights_and_with_a_late_bedtime(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:
        go(eve(23, 30, day=23))
        assert "Santa" not in await night(s)
        s.app.store.set_household_value("wall", "bedtime", "00:15")
        go(eve(23, 30))
        assert "Santa" not in await night(s)
        go(eve(0, 20, day=25))
        assert "Santa's circling Denver." in await night(s)
        go(eve(23, 30, day=25))
        assert "Santa" not in await night(s)


async def test_the_walls_alerts_still_come(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_santa(family, fake_telegram) as s:
        s.app.store.set_household_value("santa", "wait_for_word", False)
        go(eve(6, day=25))
        from themi_home.wall_view import WallView

        layers, quiet = WallView(s.app.services).layers()
        assert any(card.name == "santa_morning" and card.shown for card in layers)
        assert not quiet


@pytest.mark.parametrize(
    ("fore", "back"),
    [("fg", "sky"), ("ink", "snow"), ("on-close", "close")],
)
def test_the_mornings_words_can_be_read(fore: str, back: str) -> None:
    css = Path("src/themi_home/web/static/santa.css").read_text()
    colours = dict(re.findall(r"--morning-([a-z-]+): (#\w{6});", css))
    assert contrast(colours[fore], colours[back]) >= 4.5
