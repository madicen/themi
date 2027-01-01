"""SY3 in a real browser: a story read aloud, with the page's audio faked: what's started, how
loud, and what stops it. The test ends each clip itself."""

from __future__ import annotations

from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.chrome import CHROME, site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import eve, go, with_new_year
from tests.integration.test_stories_screen import OPEN, PAGE, READY, TAP, chosen, key

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

# `heard`: [sentence, level] as each starts; `done()`: the one that's playing ends
FAKE = """window.heard = []; window.stopped = 0; window.slow = null;
window.AudioContext = class {
  constructor() { this.state = 'suspended'; }
  resume() { this.state = 'running'; return Promise.resolve(); }
  decodeAudioData(bytes, done) { if (window.slow) window.slow.push(done); else done({}); }
  createGain() { return {gain: {value: 1}, connect() {}}; }
  createBufferSource() {
    const s = {connect(g) { this.g = g; }, stop() { window.stopped++; },
      start() { window.playing = s;
        const at = Number(document.querySelector('.saying').dataset.sentence);
        heard.push([at, s.g.gain.value]); }};
    return s; }
};
window.done = () => { const s = window.playing; window.playing = null; s.onended(); };
setTimeout = (was => (f, ms) => was(f, ms < 1000 ? 0 : ms))(setTimeout); true"""
SAID = "heard.map(h => h[0]).join()"
PAUSE = "[data-story-pause]"
LABEL = f"document.querySelector('{PAUSE}').getAttribute('aria-label')"


async def seen(tab: Any, expression: str) -> None:
    assert await until(lambda: tab.value(expression)), (expression, await tab.value(SAID))


async def opened(tab: Any, *, slow: bool = False) -> None:
    """The snail's, opened from the Stories page by a tap."""
    await tab.value(FAKE + (";slow = []; true" if slow else ""))
    await seen(tab, "'htmx-internal-data' in document.querySelector('#story-snail a.primary')")
    await tab.value(TAP % "#story-snail a.primary")
    if not slow:
        await seen(tab, f"{SAID} === '0'")


async def test_it_reads_to_the_end(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with (
        with_new_year(family, fake_telegram) as s,
        site_in_chrome(s.app, s.member("Erin"), "/stories") as tab,
    ):
        await opened(tab)
        many = await tab.value("document.querySelectorAll('[data-sentence]').length")
        for n in range(1, many):
            await tab.value("done(); true")
            await seen(tab, f"heard.length === {n + 1}")
            assert await tab.value("!document.querySelector('.saying').closest('p').hidden")
        assert await tab.value(SAID) == ",".join(map(str, range(many)))
        assert await tab.value("heard.every(h => h[1] === 1)")  # as loud as the phone is set
        await tab.value("done(); true")
        await seen(tab, f"{PAGE} === 'The end.'")
        assert await tab.value(f"document.querySelector('{PAUSE}').hidden")


async def test_pause_back_on_and_close(family: SeededFamily, fake_telegram: FakeTelegram) -> None:
    async with (
        with_new_year(family, fake_telegram) as s,
        site_in_chrome(s.app, s.member("Erin"), "/stories") as tab,
    ):
        await opened(tab)
        await tab.value("done(); true")
        await seen(tab, f"{SAID} === '0,1'")
        await key(tab, " ")
        assert await tab.value("stopped === 1 && !document.querySelector('.saying')")
        assert await tab.value(LABEL) == "Read aloud"
        await key(tab, " ")
        await seen(tab, f"{SAID} === '0,1,1'")
        await tab.value(TAP % "[data-story-back]")
        await seen(tab, f"{SAID} === '0,1,1,0'")
        await tab.value(TAP % "[data-story-on]")  # the next page's first
        await seen(tab, f"{SAID} === '0,1,1,0,2'")


async def test_a_clip_that_comes_after_close_isnt_played(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with (
        with_new_year(family, fake_telegram) as s,
        site_in_chrome(s.app, s.member("Erin"), "/stories") as tab,
    ):
        await opened(tab, slow=True)
        await seen(tab, "document.querySelector('.saying') && slow.length === 2")
        await key(tab, "Escape")
        await seen(tab, f"{OPEN} === 0")
        await tab.value("slow.forEach(f => f({})); true")
        assert await tab.value(SAID) == ""


async def test_a_missing_clip_leaves_the_words(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with (
        with_new_year(family, fake_telegram) as s,
        site_in_chrome(s.app, s.member("Erin"), "/stories") as tab,
    ):
        await tab.value("fetch = (was => (u, o) => String(u).includes('snail-1.m4a')"
                        " ? Promise.resolve(new Response('', {status: 404})) : was(u, o))"
                        "(fetch); true")  # fmt: skip
        await opened(tab)
        await tab.value("done(); true")
        await seen(tab, "document.querySelector('.saying').dataset.sentence === '1'")
        await tab.value(TAP % "[data-story-on]")
        await seen(tab, f"{SAID} === '0,2'")


async def test_on_a_page_of_its_own_it_waits_for_a_tap(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with (
        with_new_year(family, fake_telegram) as s,
        site_in_chrome(s.app, s.member("Erin"), "/stories/snail/read") as tab,
    ):
        await seen_page(tab)
        await tab.value(FAKE)
        assert await tab.value(LABEL) == "Read aloud"
        await tab.value(TAP % PAUSE)
        await seen(tab, f"{SAID} === '0'")


async def seen_page(tab: Any) -> None:
    assert await until(lambda: tab.value(f"{PAGE}.startsWith('Snail woke up')"))


async def test_the_wall_is_quiet_and_an_alert_stops_it(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with with_new_year(family, fake_telegram) as s:
        go(eve(10, day=2))
        async with site_in_chrome(s.app, s.member("Erin"), "/wall") as tab:
            await tab.value(FAKE)
            await chosen(tab)
            assert await tab.value(READY)
            await tab.value(TAP % ".story-choices button")
            await seen(tab, f"{OPEN} === 1")
            await seen(tab, "heard.length === 1 && heard[0][1] === 0.3")
            await tab.value("document.body.classList.add('alerting'); true")
            await seen(tab, "stopped === 1 && !document.querySelector('.saying')")
            await tab.value("document.body.classList.remove('alerting'); true")
            await tab.value(TAP % "[data-story-on]")  # a tap carries on, from the same sentence
            await seen(tab, f"{SAID} === '0,0'")
            # and when nobody can see it
            await tab.value("Object.defineProperty(document, 'hidden', {value: true});"
                            "document.dispatchEvent(new Event('visibilitychange'));"
                            "true")  # fmt: skip
            assert await tab.value("stopped === 2")
