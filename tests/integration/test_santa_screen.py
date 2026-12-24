"""SN2, SN4 in a real browser: the slider and Now, and closing Christmas morning; the card on each
shape of screen."""

from __future__ import annotations

import json

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.chrome import site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.fixtures.santa import eve, go, with_santa

HEAD = "document.querySelector('.santa-view [data-santa=head]').innerText"
SLIDER = "document.querySelector('#santa-slider')"


async def test_the_slider_and_now(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_travel: FakeTravel
) -> None:
    async with with_santa(family, fake_telegram, fake_travel) as s:
        go(eve(18, 5))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            assert await until(lambda: tab.value("!!document.querySelector('.wall-santa')"))
            await tab.value("document.querySelector('.wall-santa').click(); true")
            assert await until(lambda: tab.value(f"{SLIDER} && {HEAD} === 'In Nuuk'"))
            await tab.value(
                f"{SLIDER}.value = 0; "
                f"{SLIDER}.dispatchEvent(new Event('input', {{bubbles: true}})); true"
            )
            assert await until(lambda: tab.value(f"{HEAD}.includes('North Pole')"))
            await tab.value("document.querySelector('.santa-view [data-santa=now]').click(); true")
            assert await until(lambda: tab.value(f"{HEAD} === 'In Nuuk'"))


async def test_christmas_morning_closes(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with with_santa(family, fake_telegram) as s:
        s.app.store.set_household_value("santa", "wait_for_word", False)
        s.app.store.set_household_value("santa", "up_at", "08:00")
        go(eve(8, 10, day=25))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            assert await until(lambda: tab.value("!!document.querySelector('.santa-morning')"))
            await tab.value("document.querySelector('.morning-close').click(); true")
            assert await until(lambda: tab.value("!document.querySelector('.santa-morning')"))


SIZES = {"portrait": (1080, 1920), "landscape": (1920, 1080), "phone": (390, 844),
         "phone-wide": (844, 390)}  # fmt: skip


@pytest.mark.parametrize("shape", SIZES)
async def test_the_card_fits_under_the_note_on_every_shape(
    family: SeededFamily, fake_telegram: FakeTelegram, shape: str
) -> None:
    width, height = SIZES[shape]
    async with with_santa(family, fake_telegram) as s:
        go(eve(21, 30))  # "Between New York and Chicago": the longest it says
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                           deviceScaleFactor=1, mobile=False)  # fmt: skip
            assert await until(
                lambda: tab.value(f"document.documentElement.dataset.shape === '{shape}'")
            )
            boxes = json.loads(await tab.value(
                "JSON.stringify(Object.fromEntries(['.wall-santa', '#wall-today', '.wall-top',"
                " '.wall-santa .santa-words', '.wall-santa .santa-ours'].map(q =>"
                " [q, document.querySelector(q).getBoundingClientRect()])))"
            ))  # fmt: skip
            card = boxes[".wall-santa"]
            assert card["height"] > 40
            assert card["left"] >= 0 and card["right"] <= width
            assert card["bottom"] <= boxes["#wall-today"]["top"]
            for q in (".wall-santa .santa-words", ".wall-santa .santa-ours"):
                assert boxes[q]["left"] >= card["left"] and boxes[q]["right"] <= card["right"]
                assert boxes[q]["bottom"] <= card["bottom"]
            if shape.startswith("phone"):  # only on Today
                await tab.value("document.querySelector('.wall-tab[data-tab=lists]').click(); true")
                assert await tab.value("document.querySelector('.wall-santa').offsetHeight") == 0
