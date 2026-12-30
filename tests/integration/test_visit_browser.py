"""AP5: a visit in a real browser: the screen goes back to the wall by itself when nobody
touches it, and a touch keeps it open."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.chrome import CHROME, site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.scenarios.harness import Scenario
from themi.web.auth import WebAuth
from themi_home.wall import WallModule

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


@pytest.fixture
async def home(family: SeededFamily, fake_telegram: FakeTelegram) -> AsyncIterator[Scenario]:
    scenario = Scenario(family, fake_telegram, modules=[*family_modules(), WallModule()])
    await scenario.start()
    try:
        yield scenario
    finally:
        await scenario.stop()


async def test_untouched_it_goes_back_to_the_wall(home: Scenario) -> None:
    erin = home.member("Erin")
    auth = WebAuth(home.app.store)
    token = auth.start_visit(erin, "Hall", "wall:1", "/wall", idle=timedelta(seconds=2))
    async with site_in_chrome(home.app, erin, "/tasks", "#visit", session=token) as tab:
        # unpaired here, so the wall asks to be paired
        assert await until(lambda: tab.value("location.pathname.indexOf('/wall') === 0"))
        assert auth.session(token) is None  # ended on the server too


async def test_a_touch_keeps_it_open(home: Scenario) -> None:
    erin = home.member("Erin")
    auth = WebAuth(home.app.store)
    token = auth.start_visit(erin, "Hall", "wall:1", "/wall", idle=timedelta(minutes=3))
    async with site_in_chrome(home.app, erin, "/tasks", "#visit", session=token) as tab:
        await tab.value(
            "window.said = []; navigator.sendBeacon = function (to) { window.said.push(to); }; 1"
        )
        await tab.value("window.dispatchEvent(new Event('pointerdown')); 1")
        assert await tab.value("window.said.length") == 0  # a script's touch isn't a person's
        await tab.tap(300, 400)
        assert await until(lambda: tab.value("window.said.join()"))
        assert await tab.value("window.said.join()") == "/visit/still"
