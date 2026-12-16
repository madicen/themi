"""WL10 (Michael, 2026-12-03): the wall picks its shape from the screen in a real headless
Chrome: portrait at the frame's 1080 x 1920, landscape at 1920 x 1080 (1rem 16 px in both),
phone at 390 x 844 and phone-wide at 844 x 390; turning the screen flips it with no reload,
and a frame held to portrait stays portrait. Skipped without Chrome."""

from __future__ import annotations

import json
import re

import pytest

from tests.integration.test_session_page_browser import CHROME, Tab, page_in_chrome, until
from tests.integration.test_wall_screen import screen, wall
from tests.scenarios.harness import Scenario
from themi import clock

__all__ = ["wall"]  # the fixture
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def size(tab: Tab, width: int, height: int) -> None:
    await tab.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                   deviceScaleFactor=1, mobile=False)  # fmt: skip


async def wall_in(tab: Tab, page: str, layout: str = "") -> None:
    """The wall's page drawn in the tab with its shape script run (as the frame's head runs
    it), counting the "wall-shape" events it sends. Waits for its stylesheet, which the sizes
    come from."""
    script = re.search(r'<script src="([^"]*wall-shape\.js[^"]*)"></script>', page)
    assert script is not None
    await tab.value(
        "document.documentElement.className = 'wall-root dark';"
        + (f"document.documentElement.setAttribute('data-layout', {json.dumps(layout)});"
           if layout else "")
        + f"document.documentElement.innerHTML = {json.dumps(page)};"
        "window.turns = 0; window.addEventListener('wall-shape', () => window.turns++);"
        f"var s = document.createElement('script'); s.src = {json.dumps(script.group(1))};"
        "document.head.appendChild(s); true"
    )  # fmt: skip
    assert await until(lambda: tab.value("!!window.themiWallShape"))
    assert await until(lambda: tab.value(
        "[...document.styleSheets].some(s => /wall\\.css/.test(s.href) && s.cssRules.length > 0)"
    ))  # fmt: skip


async def shape(tab: Tab) -> str:
    return str(await tab.value("document.documentElement.dataset.shape"))


async def rem(tab: Tab) -> float:
    return float(await tab.value("parseFloat(getComputedStyle(document.documentElement).fontSize)"))


async def test_the_shape_follows_the_screen_and_turns_without_a_reload(wall: Scenario) -> None:
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1080, height=1920) as tab:
        await wall_in(tab, page)
        assert await until(lambda: tab.value("document.readyState === 'complete'"))
        assert await shape(tab) == "portrait"
        assert await until(lambda: _is(tab, 16.0))
        await tab.value("window.before = performance.timeOrigin; true")
        await size(tab, 1920, 1080)
        assert await until(lambda: _shape_is(tab, "landscape"))
        assert await rem(tab) == pytest.approx(16.0)
        assert await tab.value("window.turns") >= 1
        assert await tab.value("window.before === performance.timeOrigin"), "reloaded"
        await size(tab, 390, 844)
        assert await until(lambda: _shape_is(tab, "phone"))
        assert await rem(tab) == pytest.approx(16.0)
        await size(tab, 844, 390)
        assert await until(lambda: _shape_is(tab, "phone-wide"))
        await size(tab, 1080, 1920)
        assert await until(lambda: _shape_is(tab, "portrait"))
        assert await rem(tab) == pytest.approx(16.0)


async def test_a_frame_held_to_portrait_stays_portrait_on_a_wide_screen(wall: Scenario) -> None:
    page = await screen(wall)
    clock.resume()
    async with page_in_chrome(wall, wall.member("Erin"), "body", width=1920, height=1080) as tab:
        await wall_in(tab, page, layout="portrait")
        assert await shape(tab) == "portrait"
        # fitted to the height: the 1920-tall design in 1080
        assert await rem(tab) == pytest.approx(9.0)
        await size(tab, 1080, 1920)
        assert await until(lambda: _is(tab, 16.0))
        assert await shape(tab) == "portrait"


async def _shape_is(tab: Tab, wanted: str) -> bool:
    return await shape(tab) == wanted


async def _is(tab: Tab, px: float) -> bool:
    return abs(await rem(tab) - px) < 0.01
