"""F74a (Michael, 2026-12-03): the frame goes full screen from a faint button in its corner,
not on the first touch, in a real headless Chrome with the wall's own scripts and the
Fullscreen API faked as CK11 fakes it (headless Chrome needs a real tap for the real one). The
phone, upright or sideways, never shows the button. Skipped without Chrome."""

from __future__ import annotations

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.integration.test_kitchen_tablet_browser import FAKE_FULLSCREEN, NO_FULLSCREEN
from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_alerts import leaving
from tests.integration.test_wall_phone_browser import drawn, evening, rect, shown
from tests.scenarios.harness import Scenario

__all__ = ["leaving"]  # the fixture

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

BUTTON = "#wall-full"
FULL = "document.fullscreenElement === document.documentElement"
TOUCH = (
    "document.querySelector({0}).dispatchEvent("
    "new PointerEvent('pointerdown', {{bubbles: true}})); true"
)


async def hidden(tab: Tab) -> bool:
    return not await shown(tab, BUTTON)


async def touched(tab: Tab, selector: str) -> None:
    await tab.value(TOUCH.format(repr(selector)))


async def test_the_frame_goes_full_screen_from_its_corner_button_only(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    page = await evening(leaving, fake_gcal)
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=1280, height=800, before=FAKE_FULLSCREEN
    ) as tab:
        await drawn(tab, page)
        assert await tab.value("document.documentElement.dataset.shape") == "landscape"
        assert await shown(tab, BUTTON)
        label = f"document.querySelector('{BUTTON}').getAttribute('aria-label')"
        assert await tab.value(label) == "Full screen"
        corner = await rect(tab, BUTTON)
        assert corner["right"] > 1280 - 60 and corner["bottom"] > 800 - 60
        # a touch on the wall does what it's for, and nothing more
        await touched(tab, ".wall-columns")
        await touched(tab, "body")
        assert await tab.value("document.fullscreenElement === null")
        await tab.value(f"document.querySelector('{BUTTON}').click(); true")
        assert await until(lambda: tab.value(FULL))
        assert await until(lambda: hidden(tab))
        # Back or a swipe leaves full screen: the button is there again
        await tab.value("document.exitFullscreen(); true")
        assert await until(lambda: shown(tab, BUTTON))


async def test_no_button_where_the_browser_has_no_full_screen(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    page = await evening(leaving, fake_gcal)
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=1280, height=800, before=NO_FULLSCREEN
    ) as tab:
        await drawn(tab, page)
        assert await hidden(tab)


async def test_no_button_in_the_themi_app(leaving: Scenario, fake_gcal: FakeGcal) -> None:
    """AP2: the app is full screen already, and says it's the app."""
    page = await evening(leaving, fake_gcal)
    agent = (
        "Object.defineProperty(navigator, 'userAgent', {value: 'Mozilla/5.0 wv ThemiApp/1.2.3'});"
    )
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=1280, height=800,
        before=FAKE_FULLSCREEN + agent,
    ) as tab:  # fmt: skip
        await drawn(tab, page)
        assert await hidden(tab)


@pytest.mark.parametrize(("width", "height"), [(390, 844), (844, 390)])
async def test_the_phone_never_shows_the_button_or_goes_full_screen(
    leaving: Scenario, fake_gcal: FakeGcal, width: int, height: int
) -> None:
    page = await evening(leaving, fake_gcal)
    async with page_in_chrome(
        leaving, leaving.member("Erin"), "body", width=width, height=height,
        before=FAKE_FULLSCREEN,
    ) as tab:  # fmt: skip
        await drawn(tab, page)
        assert str(await tab.value("document.documentElement.dataset.shape")).startswith("phone")
        assert await hidden(tab)
        await touched(tab, ".wall-screen")
        assert await tab.value("document.fullscreenElement === null")
