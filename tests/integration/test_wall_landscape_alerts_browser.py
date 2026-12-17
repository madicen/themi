"""F101i (bug #345) and F101l (Michael, 2026-12-16: "the popup alerts on the landscape
orientation of the wall aren't dismissable"): the alerts on a landscape frame, in a real
headless Chrome. Every card fits with its buttons on screen and tappable; tucked, the strip
is at the top with the wall below it."""

from __future__ import annotations

import pytest

from tests.integration.test_session_page_browser import CHROME, page_in_chrome
from tests.integration.test_wall_landscape_browser import box, drawn, evening
from tests.integration.test_wall_phone_alerts_browser import every_card, hits, show
from tests.integration.test_wall_screen import wall
from tests.integration.test_wall_shape_browser import size
from tests.scenarios.harness import Scenario

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

# the frame, a small tablet, and Michael's browser window (1893 x 985)
SCREENS = [(1920, 1080), (1280, 800), (1893, 985)]
BELOW = (".wall-when", "#wall-today", "#wall-week", "#wall-columns", "#wall-smalls")


async def test_every_cards_buttons_are_on_the_screen(
    wall: Scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = await evening(wall)
    cards = every_card()
    shown = {name: [card] for name, card in cards.items()}
    shown["behind and parcels"] = [cards["behind"], cards["parcel"]]
    shown["parcels and ready"] = [cards["parcel"], cards["ready"]]
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        for width, height in SCREENS:
            await size(tab, width, height)
            assert await tab.value("document.documentElement.dataset.shape") == "landscape"
            for name, some in shown.items():
                await show(wall, tab, monkeypatch, some)
                at = f"{name} at {width} x {height}"
                found = await hits(tab, ".wall-alert .alert-button")
                assert found, at
                for button in found:
                    assert button["hit"], f"{at}: {button}"
                    assert button["top"] >= 0 and button["bottom"] <= height, f"{at}: {button}"
                top = (await box(tab, ".wall-alert"))["top"]
                assert top >= (await box(tab, ".wall-time"))["bottom"] - 1, at


@pytest.mark.parametrize("several", [False, True])
async def test_bug_345_the_wall_is_under_the_tucked_strip(
    wall: Scenario, monkeypatch: pytest.MonkeyPatch, several: bool
) -> None:
    page = await evening(wall)
    cards = every_card()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1920, height=1080) as tab:
        await drawn(tab, page)
        for width, height in SCREENS:
            await size(tab, width, height)
            before = {each: await box(tab, each) for each in BELOW}
            for name, card in cards.items():
                at = f"{name} at {width} x {height}"
                some = [card, cards["fridge"]] if several and name != "fridge" else [card]
                await show(wall, tab, monkeypatch, some)
                full = {each: await box(tab, each) for each in BELOW}
                assert full == before, f"{at}: full size, nothing moves"
                await tab.value("document.body.classList.add('alerts-tucked'); true")
                strip = await box(tab, ".wall-alert-list")
                assert 0 <= strip["top"] < 30 and strip["height"] < 110, at
                for each in BELOW:
                    assert (await box(tab, each))["top"] >= strip["bottom"], f"{at}: {each}"
                foot = (await box(tab, "#wall-columns"))["bottom"]
                assert foot <= height, at
                for each in (".wall-item[data-key]", ".wall-asks > *"):
                    first = (await hits(tab, each))[0]
                    assert first["hit"], f"{at}: {each}"
                await tab.value("document.body.classList.remove('alerts-tucked'); true")
                assert {e: await box(tab, e) for e in BELOW} == before, at
