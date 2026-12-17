"""The session page's own script, run in a real (headless) Chrome: a tap on [Go] moves the
session. Bug 2026-11-07: every other test posted to the server directly, so none ran the
script, and a tap posted to "[object HTMLInputElement]" (each form's hidden input named
"action" shadows `form.action`) without anyone noticing. Skipped where Chrome isn't
installed."""

from __future__ import annotations

import asyncio
import os
import socket

import httpx
import pytest

from tests.fakes.spotify import FakeSpotify
from tests.fixtures import chrome
from tests.fixtures.chrome import (
    CHROME,
    CHROME_PROFILE_PREFIX,
    Chrome,
    Tab,
    blank_tab,
    page_in_chrome,
    shared_chrome,
    stop_chrome,
    until,
)
from tests.scenarios.harness import Scenario
from tests.scenarios.test_body_double import own_playlists, start
from themi import clock

__all__ = ["CHROME", "Tab", "page_in_chrome", "until"]  # the other browser tests' too (AR1b)
pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")


async def test_a_port_taken_by_another_worker_doesnt_stop_the_page(
    scenario: Scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CI 2026-11-24: `free_port` closed its socket before uvicorn bound the port, another
    worker's Chrome test took it in between, and uvicorn's `sys.exit(3)` broke that worker's
    later tests. Here every port `free_port` gives is already taken."""
    clock.unfreeze()
    taken = socket.socket()
    taken.bind(("127.0.0.1", 0))
    taken.listen()
    try:
        monkeypatch.setattr(chrome, "free_port", lambda: taken.getsockname()[1])
        await start(scenario, "Sit with me while I do the dishes", mode="quiet", minutes=30)
        async with page_in_chrome(scenario, scenario.member("Erin"), ".session") as tab:
            assert await tab.value("!!document.querySelector('.session')")
    finally:
        taken.close()


async def test_chrome_leaves_no_profile_behind() -> None:
    """2026-11-10: each Chrome's profile was left in the temp folder and filled the disk."""
    own = Chrome()
    assert os.path.basename(own.profile).startswith(CHROME_PROFILE_PREFIX)
    assert await until(lambda: asyncio.sleep(0, own.address()), seconds=30)
    assert os.path.isdir(own.profile)  # its own, while it runs
    own.stop()
    assert not own.running() and not os.path.exists(own.profile)


async def test_pages_share_a_chrome_and_nothing_in_it(scenario: Scenario) -> None:
    """AR1b: one Chrome for the whole run, and each page as if in a new one."""
    clock.unfreeze()
    await start(scenario, "Sit with me while I do the dishes", mode="quiet", minutes=30)
    kept = "document.cookie + '|' + JSON.stringify(localStorage)"
    async with page_in_chrome(scenario, scenario.member("Erin"), ".session") as first:
        before = await first.value(kept)
        await first.value("document.cookie = 'left=1; path=/'")
        await first.value("localStorage.setItem('left', '1')")
        assert await first.value(kept) != before
        async with page_in_chrome(scenario, scenario.member("Erin"), ".session") as second:
            assert second.profile == first.profile  # the same Chrome
            assert await second.value(kept) == before
            assert not await second.value("document.hidden")


async def test_a_chrome_that_died_is_started_again() -> None:
    running, _ = await shared_chrome()
    stop_chrome(running.process, running.profile)
    async with blank_tab() as tab:
        assert await tab.value("1 + 1") == 2
        assert tab.profile != running.profile


async def test_go_on_the_page_moves_the_session(scenario: Scenario) -> None:
    clock.unfreeze()  # the browser keeps real time
    erin = scenario.member("Erin")
    scenario.primary.queue_tool_call(
        "start_body_double",
        {"mode": "steps", "minutes": 0, "task_id": 0, "what": "the bathroom", "then": []},
    )
    scenario.primary.queue_structured(
        {"steps": [{"text": "Spray the shower", "optional": False},
                   {"text": "Mop the floor", "optional": False}]}
    )  # fmt: skip
    await scenario.say("Erin", "walk me through the bathroom")
    async with page_in_chrome(scenario, erin) as tab:
        line = "document.querySelector('.session-line') && " \
               "document.querySelector('.session-line').textContent"  # fmt: skip
        assert (await until(lambda: tab.value(line))).startswith("Here's how I'd break it up")
        await tab.value("document.querySelector('.session-answers .primary').click()")
        moved = await until(lambda: tab.value(f"({line}) === 'Spray the shower' ? 'moved' : ''"))
        assert moved == "moved"
        # BD4b, bug 2026-11-07: the picture was made but never showed. The page loads it
        # with its session header into a blob: address, which the CSP refused.
        await scenario.run_jobs()  # the step pictures (the scripted model's PNG)
        shown = await until(lambda: tab.value(
            "(() => { const i = document.querySelector('.session-picture img');"
            " return !!i && !i.hidden && i.complete && i.naturalWidth > 0; })()"
        ))  # fmt: skip
        assert shown, "the step's picture never loaded on the page"
    row = scenario.app.db.one("SELECT phase, step FROM body_double_sessions ORDER BY id DESC")
    assert row is not None and (row["phase"], row["step"]) == ("work", 0)


async def test_play_on_my_spotify_plays_and_stays_on_the_page(
    scenario: Scenario, site: httpx.AsyncClient, fake_spotify: FakeSpotify
) -> None:
    """Bug 2026-11-08 (Michael, in the Mini App): Play under My Spotify was a plain form post,
    without the page's session header, so the page reloaded, nothing played, and the
    playlist they'd picked went back to the first one."""
    clock.unfreeze()
    await own_playlists(scenario, site, fake_spotify)
    await start(scenario, "keep me company while I write", mode="quiet",
                what="writing the newsletter")  # fmt: skip
    async with page_in_chrome(scenario, scenario.member("Erin")) as tab:
        await tab.value("window.themiStayed = true")  # gone if the page reloads
        await tab.value(
            "(() => { const s = document.querySelector('.session-spotify select');"
            " s.value = 'spotify:playlist:kitchendance'; })()"
        )
        await tab.value("document.querySelector('.session-spotify button[value=play]').click()")
        said = "document.querySelector('.session-spotify-said').textContent"
        assert await until(lambda: tab.value(f"({said}).startsWith('Playing')"))
        assert fake_spotify.playing == {"context_uri": "spotify:playlist:kitchendance",
                                        "device_id": "dev-1"}  # fmt: skip
        assert await tab.value("window.themiStayed === true")
        chosen = "document.querySelector('.session-spotify select').value"
        assert await tab.value(chosen) == "spotify:playlist:kitchendance"
        await tab.value("document.querySelector('.session-spotify button[value=pause]').click()")
        assert await until(lambda: tab.value(f"({said}) === 'Paused.'"))
        assert fake_spotify.paused
