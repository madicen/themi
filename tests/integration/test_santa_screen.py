"""SN2, SN4 in a real browser: the slider and Now, and closing Christmas morning."""

from __future__ import annotations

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
