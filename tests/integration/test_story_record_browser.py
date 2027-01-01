"""SY5 in a real browser: what a phone records is made into sound every browser plays."""

from __future__ import annotations

import io
import wave
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.chrome import CHROME, site_in_chrome, until
from tests.fixtures.family import SeededFamily
from tests.fixtures.new_year import with_new_year
from themi_home import keys

pytestmark = pytest.mark.skipif(CHROME is None, reason="needs Chrome or Chromium")

# A microphone that gives a second of a quiet tone, in two channels at 48 kHz, between silences.
MIC = """window.silent = false;
window.tone = () => { const rate = 48000, many = rate * 2, v = new DataView(new ArrayBuffer(44 + many * 4));
  const word = (o, t) => [...t].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  word(0, 'RIFF'); v.setUint32(4, 36 + many * 4, true); word(8, 'WAVEfmt '); v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); v.setUint16(22, 2, true); v.setUint32(24, rate, true);
  v.setUint32(28, rate * 4, true); v.setUint16(32, 4, true); v.setUint16(34, 16, true);
  word(36, 'data'); v.setUint32(40, many * 4, true);
  for (let i = 0; i < many; i++) { const on = !silent && i > rate / 2 && i < rate * 1.5;
    const s = on ? Math.sin(i / 20) * 6000 : 0;
    v.setInt16(44 + i * 4, s, true); v.setInt16(46 + i * 4, s, true); }
  return new Blob([v.buffer]); };
Object.defineProperty(navigator, 'mediaDevices', {value: {getUserMedia: () =>
  window.refused ? Promise.reject(new Error('no')) : Promise.resolve({getTracks: () => [{stop() {}}]})}});
window.MediaRecorder = class { start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; this.ondataavailable({data: tone()}); this.onstop(); } };
true"""  # noqa: E501
BUTTON = "document.querySelector('[data-%s]')"
SAID = "document.querySelector('[data-said]').textContent"


async def seen(tab: Any, expression: str) -> None:
    assert await until(lambda: tab.value(expression)), (expression, await tab.value(SAID))


async def tap(tab: Any, name: str) -> None:
    await seen(tab, f"!{BUTTON % name}.disabled")
    await tab.value(f"{BUTTON % name}.click(); true")


async def test_recorded_listened_to_and_done(
    family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    async with (
        with_new_year(family, fake_telegram) as s,
        site_in_chrome(s.app, s.member("Erin"), "/stories/fox/record") as tab,
    ):
        await tab.value(MIC)
        await tap(tab, "record")
        await seen(tab, f"{BUTTON % 'record'}.textContent === 'Stop'")
        await tap(tab, "record")
        await seen(tab, f"{SAID}.startsWith('Saved.')")
        kept = s.app.services.get(keys.stories)
        fox = kept.get("fox")
        assert fox is not None
        sound = kept.recorded.sound(fox, 0)
        assert sound is not None
        with wave.open(io.BytesIO(sound)) as file:
            assert (file.getnchannels(), file.getframerate()) == (1, 24000)
            frames = file.readframes(file.getnframes())
        assert 1.0 < len(frames) / 48000 < 1.5  # the silence at its ends is cut
        top = max(abs(v) for v in memoryview(frames).cast("h"))
        assert 25000 < top < 27000  # and a quiet voice is turned up
        await tap(tab, "listen")
        await tap(tab, "next")
        assert await tab.value("document.querySelector('[data-where]').textContent") == (
            f"2 of {len(fox.sentences)}"
        )
        assert await tab.value(f"{BUTTON % 'use'}.disabled")
        await tab.value("silent = true")
        await tap(tab, "record")
        await seen(tab, f"{BUTTON % 'record'}.textContent === 'Stop'")
        await tap(tab, "record")
        await seen(tab, f"{SAID} === 'Nothing was heard. Try it again.'")
        await tab.value("refused = true")
        await tap(tab, "record")
        await seen(tab, "!document.getElementById('no-mic').hidden")
