"""SY4: a voice for the family's own stories: downloaded once, a story at a time, and thrown away
when it's turned off. The voice here is a fake, and so is where it's downloaded from."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator, Sequence
from datetime import timedelta
from html import unescape
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import csrf_of, sign_in, web_client
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario
from themi import clock
from themi_home import keys, story_voice
from themi_home.stories import Stories, Told
from themi_home.story_sounds import words_of
from themi_home.story_speaker import Job, as_wav
from themi_home.story_voice import File, StoryVoice, speak_apart
from themi_home.wall import WallModule

PARTS = {"tokens": b"t" * 10, "model": b"m" * 3000}
FILES = [File(n, len(b), hashlib.sha256(b).hexdigest()) for n, b in PARTS.items()]
WORDS = "Wren sat down. The cat sat too. They sat."


class Shop:
    """Where the voice comes from: it can break off, and it can send the wrong thing."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []
        self.breaks_at = 0  # bytes of a file, once
        self.wrong = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[1]
        part = request.headers.get("Range", "")
        self.asked.append((name, part))
        body = PARTS[name]
        if self.wrong:
            return httpx.Response(200, content=body[::-1] if name == "tokens" else b"x" * len(body))
        start = int(part.removeprefix("bytes=").removesuffix("-")) if part else 0
        body = body[start:]
        if self.breaks_at and len(body) > self.breaks_at:
            body, self.breaks_at = body[: self.breaks_at], 0
        return httpx.Response(206 if part else 200, content=body)


class Voice:
    """The engine: it says anything but names, and can stop part way."""

    def __init__(self) -> None:
        self.jobs: list[Job] = []
        self.stops_after: int | None = None
        self.waits: asyncio.Event | None = None

    async def __call__(self, job: Job) -> Sequence[str]:
        self.jobs.append(job)
        if self.waits is not None:
            await self.waits.wait()
        said = words_of(" ".join(job.sentences))
        if missing := [w for w in said if w == "wren" and w not in job.likes]:
            return missing
        out = Path(job.out)
        out.mkdir(parents=True, exist_ok=True)
        for n in range(len(job.sentences)):
            if self.stops_after is not None and n >= self.stops_after:
                raise RuntimeError("the reading voice ended with -9")
            (out / f"{n}.wav").write_bytes(as_wav([0.5, -0.5] * (n + 1), 24000))
        return []


class Home:
    def __init__(self, s: Scenario, folder: Path) -> None:
        self.s = s
        self.stories: Stories = s.app.services.get(keys.stories)
        self.shop, self.says = Shop(), Voice()
        self.folder = folder / "story_voice"
        self.there = True
        self.again()

    def again(self) -> None:
        """As after a restart: what was in memory is gone."""
        voice = StoryVoice(self.stories, folder=self.folder, speak=self.says, files=FILES,
                           transport=httpx.MockTransport(self.shop),
                           there=lambda: self.there)  # fmt: skip
        self.stories.voice = voice
        self.stories.changed[:] = [voice.kick]

    @property
    def voice(self) -> StoryVoice:
        return self.stories.voice

    def switch(self, on: bool) -> None:
        self.s.app.store.set_household_value("stories", "own_voice", on)

    async def settle(self) -> None:
        await self.voice.look()
        assert self.voice.going is not None
        await self.voice.going

    def keep(self, words: str = WORDS, *, on_wall: bool = True) -> Told:
        from themi_home.stories import GENTLE, Written

        erin = self.s.member("Erin")
        self.stories.last[erin.id] = Written("A cat", GENTLE, None, words)
        kept = self.stories.keep(erin, on_wall=on_wall)
        assert kept is not None
        return kept

    def state(self, told: Told) -> str:
        return self.voice.reading(told).state

    def clips(self) -> list[str]:
        return sorted(str(p.relative_to(self.folder / "clips"))
                      for p in self.folder.glob("clips/*/*"))  # fmt: skip


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, tmp_path: Path
) -> AsyncIterator[Home]:
    s = Scenario(
        family, fake_telegram, modules=[*family_modules(connector_options()), WallModule()]
    )
    await s.start()
    yield Home(s, tmp_path)
    await s.app.services.get(keys.stories).voice.close()
    await s.stop()


async def page(home: Home, path: str = "/stories") -> str:
    async with web_client(home.s) as client:
        await sign_in(home.s, client, "Erin")
        return " ".join(unescape((await client.get(path)).text).split())


async def test_nothing_is_fetched_until_its_turned_on(home: Home) -> None:
    told = home.keep("The cat sat.")
    await home.settle()
    assert home.shop.asked == [] and home.says.jobs == [] and not home.folder.exists()
    assert home.state(told) == "none" and home.stories.sound(told) is None


async def test_on_a_story_off_and_on_again(home: Home) -> None:
    told = home.keep("The cat sat. Then it slept.")
    home.switch(True)
    assert home.voice.state().words == "Downloading the voice: 0%."
    await home.settle()
    assert [n for n, _ in home.shop.asked] == ["tokens", "model"]
    assert home.state(told) == "ready" and len(home.clips()) == 2
    shown = await page(home)
    assert "Themi reads it aloud." in shown and "Downloading" not in shown
    sound = home.stories.sound(told)
    assert sound is not None and len(sound.clips) == 2
    async with web_client(home.s) as client:
        assert (await client.get(sound.clips[0])).status_code in (303, 401)
        await sign_in(home.s, client, "Husband")
        heard = await client.get(sound.clips[1])
        assert heard.headers["content-type"] == "audio/wav" and heard.content[:4] == b"RIFF"
        assert (await client.get(f"/stories/{told.key}/clip/2")).status_code == 404
        assert sound.clips[1] in (await client.get(f"/stories/{told.key}/read")).text
    async with web_client(home.s) as client:
        await frame(home.s, client)
        on_wall = home.stories.sound(told, wall=True)
        assert on_wall is not None and (await client.get(on_wall.clips[0])).status_code == 200

    home.switch(False)
    assert home.stories.sound(told) is None
    await home.settle()
    assert not home.folder.exists()
    home.switch(True)
    await home.settle()
    assert home.state(told) == "ready" and len(home.shop.asked) == 4


async def test_a_story_that_goes_takes_its_clips(home: Home) -> None:
    home.switch(True)
    erin = home.s.member("Erin")
    told, other = home.keep("The cat sat."), home.keep("It slept.")
    await home.settle()
    assert len(home.clips()) == 2
    home.stories.put(erin, told.key, on_wall=False)
    await home.settle()
    assert len(home.clips()) == 1 and home.clips()[0].startswith(f"{other.key}-")
    home.stories.put(erin, told.key, on_wall=True)
    await home.settle()
    home.stories.delete(erin, other.key)
    await home.settle()
    assert len(home.clips()) == 1 and home.clips()[0].startswith(f"{told.key}-")


async def test_one_thats_deleted_while_its_being_read(home: Home) -> None:
    home.switch(True)
    home.says.waits = asyncio.Event()
    told = home.keep("The cat sat.")
    while not home.says.jobs:
        await asyncio.sleep(0)
    assert home.state(told) == "making" and "Getting its voice ready" in await page(home)
    home.stories.delete(home.s.member("Erin"), told.key)
    home.says.waits.set()
    await home.settle()
    assert home.clips() == [] and len(home.says.jobs) == 1


async def test_a_word_it_cant_say_is_asked_about(home: Home) -> None:
    home.switch(True)
    told = home.keep()
    await home.settle()
    assert home.state(told) == "words" and home.clips() == []
    shown = await page(home)
    assert "Themi doesn't know how to say this word" in shown and "wren sounds like" in shown
    async with web_client(home.s) as client:
        await sign_in(home.s, client, "Erin")
        csrf = csrf_of((await client.get("/stories")).text)
        form = {"csrf": csrf, "action": "say", "story": told.key, "word": "wren"}
        await client.post("/stories", data={**form, "like": "12"})
        assert home.state(told) == "words"
        await client.post("/stories", data={**form, "like": " ren "})
    await home.settle()
    assert home.says.jobs[-1].likes == {"wren": "ren"}
    assert home.state(told) == "ready"


async def test_a_download_that_breaks_off_goes_on(home: Home) -> None:
    home.switch(True)
    home.shop.breaks_at = 1000
    await home.settle()
    assert "The voice couldn't be downloaded. Themi will try again" in await page(home)
    await home.settle()
    assert len(home.shop.asked) == 2  # not at once
    clock.advance(timedelta(hours=1))
    await home.settle()
    assert home.shop.asked[2:] == [("model", "bytes=1000-")]
    assert home.voice.has_voice()


async def test_what_isnt_the_voice_is_deleted(home: Home) -> None:
    home.switch(True)
    home.shop.wrong = True
    await home.settle()
    assert "wasn't the voice Themi expects" in await page(home)
    left = [p.name for p in (home.folder / "voice").iterdir()]
    assert left == ["tokens"]  # its fake is the same backwards
    home.shop.wrong = False
    clock.advance(timedelta(hours=1))
    await home.settle()
    assert home.voice.has_voice() and home.shop.asked[-1] == ("model", "")


async def test_no_room_on_the_disk(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(path: Any) -> Any:
        return type("Usage", (), {"free": story_voice.SPARE})

    monkeypatch.setattr(story_voice.shutil, "disk_usage", full)
    home.switch(True)
    await home.settle()
    assert home.shop.asked == [] and "There isn't room on the disk" in await page(home)


async def test_a_voice_that_dies_goes_on_where_it_was(home: Home) -> None:
    home.switch(True)
    home.says.stops_after = 1
    told = home.keep("The cat sat. It slept. It woke.")
    await home.settle()  # one sentence, then it died; tried again at once, and no further
    assert len(home.says.jobs) == 2 and home.state(told) == "failed"
    assert home.stories.sound(told) is None
    home.says.stops_after = None
    home.again()
    await home.settle()
    assert home.state(told) == "ready"


async def test_an_install_without_it(home: Home) -> None:
    home.there = False
    home.switch(True)
    told = home.keep("The cat sat.")
    await home.settle()
    assert home.shop.asked == [] and home.state(told) == "none"
    assert "doesn't have the reading voice in it" in await page(home)


async def test_the_process_is_killed_when_its_too_slow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "slow.py").write_text("import time\ntime.sleep(60)\n")
    monkeypatch.setattr(story_voice.sys, "executable", "/bin/sleep")
    with pytest.raises((TimeoutError, RuntimeError)):
        await speak_apart(Job("v", "o", ("Hi.",), {}), seconds=0.2)


async def test_the_process_without_an_engine_fails_plainly(tmp_path: Path) -> None:
    """The real process, with no voice to load."""
    with pytest.raises(RuntimeError, match="ended with"):
        await speak_apart(Job(str(tmp_path), str(tmp_path / "out"), ("Hi.",), {}))
