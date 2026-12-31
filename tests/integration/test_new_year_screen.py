"""NY2 in a real browser: the countdown from the banner, the ball coming down, and the ball drop
that opens itself, once, unless it's been closed on that frame."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.chrome import site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import eve, go, with_new_year
from themi import clock

BIG = "(document.querySelector('.ny-view [data-ny=big]') || {}).textContent"
PHASE = "(document.querySelector('.ny-view') || {dataset: {}}).dataset.phase"
OPEN = "document.querySelectorAll('.ny-view').length"
CLOSE = "document.querySelector('.ny-view .ny-x').click(); true"


async def seen(tab: Any, expression: str) -> None:
    assert await until(lambda: tab.value(expression)), expression


async def test_the_banner_a_tap_and_a_grown_ups_word(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 17, 42))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            # a frame whose own clock is ten minutes wrong counts the same
            await tab.value("Date.now = (was => () => was() + 600000)(Date.now); true")
            await seen(tab, "!!document.querySelector('.wall-ny')")
            await tab.value("document.querySelector('.wall-ny').click(); true")
            await seen(tab, f"/^42:1[0-8]$/.test({BIG})")
            assert await tab.value(PHASE) == "before"
            # the server's time moves on: the page is put right when it's looked at again
            go(eve(18, 59, 30))
            await tab.value("document.dispatchEvent(new Event('visibilitychange')); true")
            await seen(tab, f"{PHASE} === 'falling' && /^(30|2[0-9])$/.test({BIG})")
            await tab.value(CLOSE)
            await seen(tab, f"{OPEN} === 0")
            assert await polled(tab) == 0  # closed here: it doesn't come back by itself
            await tab.value("document.querySelector('.wall-ny').click(); true")
            await seen(tab, f"{OPEN} === 1")  # but the banner opens it again
            assert await polled(tab) == 1  # and never two


async def test_it_opens_by_itself_and_lands(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(18, 57, 57))
        clock.resume()
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await seen(tab, f"{OPEN} === 1")  # at 6:58, not at the next minute's poll
            assert await tab.value("!!document.querySelector('#wall-new_year_ball .ny-view')")
            clock.freeze(eve(18, 59, 57))
            clock.resume()
            await tab.value("document.dispatchEvent(new Event('visibilitychange')); true")
            await seen(tab, f"{PHASE} === 'landed'")
            assert await tab.value(BIG) == "2027"
            assert "Happy New Year!" in await tab.value(
                "document.querySelector('[data-ny=said]').textContent"
            )
            assert await tab.value(
                "document.querySelector('.ny-view [data-ny=ball]').getAttribute('transform')"
            ) == "translate(540 1132.0)"  # fmt: skip


async def polled(tab: Any) -> int:
    """The layer's own poll, now; how many ball drops are open after it."""
    await tab.value(
        "window.polled = 0; htmx.ajax('GET', '/wall/part/new_year_ball', {target:"
        " '#wall-new_year_ball', swap: 'innerHTML'}).then(() => { window.polled = 1; }); true"
    )
    await seen(tab, "window.polled === 1")
    count: int = await tab.value(OPEN)
    return count


SIZES = {"portrait": (1080, 1920), "landscape": (1920, 1080), "phone": (390, 844),
         "phone-wide": (844, 390)}  # fmt: skip


@pytest.mark.parametrize("shape", SIZES)
async def test_it_fits_every_shape(
    family: SeededFamily, fake_telegram: FakeTelegram, shape: str
) -> None:
    width, height = SIZES[shape]
    async with with_new_year(family, fake_telegram) as s:
        go(eve(8, 10))  # "10 h 50": the longest it says
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                           deviceScaleFactor=1, mobile=False)  # fmt: skip
            await seen(tab, f"document.documentElement.dataset.shape === '{shape}'")

            async def boxes(*queries: str) -> list[dict[str, float]]:
                found: list[dict[str, float]] = json.loads(await tab.value(
                    f"JSON.stringify({json.dumps(queries)}.map(q =>"
                    " document.querySelector(q).getBoundingClientRect()))"
                ))  # fmt: skip
                return found

            card, today, said, when = await boxes(
                ".wall-ny", "#wall-today", ".ny-words", ".ny-when"
            )
            assert card["left"] >= 0 and card["right"] <= width
            assert card["bottom"] <= today["top"]
            assert said["right"] <= when["left"] and when["right"] <= card["right"]
            await tab.value("document.querySelector('.wall-ny').click(); true")
            await seen(tab, f"/^10:4\\d:\\d\\d$/.test({BIG})")
            view, board, big, close = await boxes(
                ".ny-view", ".ny-board", "[data-ny=big]", ".ny-view .ny-x"
            )
            assert view["bottom"] <= height
            assert big["left"] >= board["left"] and big["right"] <= board["right"]
            assert board["bottom"] <= view["bottom"] and close["right"] <= width
            if shape == "phone":
                [tabs] = await boxes(".wall-tabs")
                assert view["bottom"] <= tabs["top"] + 1
