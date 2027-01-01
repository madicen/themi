"""SY4: a voice for the family's own stories, made on this computer and nowhere else.

Off until a grown-up turns it on. Then the voice is downloaded once, from one pinned address and
checked against its fingerprint; and a kept story on the wall is read into a clip a sentence, one
story at a time, in a process of its own (`story_speaker`) with a limit on its memory and time.
Left part way, it goes on from the sentence it was at. Until a story is ready the wall shows its
words.

The voice and the clips are files beside the database, in no backup: they can be made again. Off
deletes both.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import logging
import shutil
import sys
import tempfile
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import httpx

from themi import clock
from themi_home.story_sounds import words_of
from themi_home.story_speaker import MODEL, TOKENS, VOICES, WORDS, Job

if TYPE_CHECKING:
    from themi_home.stories import Stories, Told

log = logging.getLogger(__name__)

FOLDER = "story_voice"  # beside the database
FROM = (
    "https://huggingface.co/csukuangfj/kokoro-int8-multi-lang-v1_0/resolve/"
    "d384ef19c482b7ada4a247f3441a652c9c3a7c87/"
)


@dataclass(frozen=True)
class File:
    name: str
    size: int
    sha256: str


FILES = (
    File(TOKENS, 687, "6ebb6bb288f20f3ae8d004d3c2ca27697da27c037d75e81a60e2a6a663f95425"),
    File(WORDS, 5_956_885, "7daaab53a181be9885b853a8582bf1838186317e5dadacbcef9c426d6fa0da14"),
    File(VOICES, 28_200_960, "1c5a5b983d3d50d8586d437a51f3faa2da7919ce76a013c081e65671a3447c29"),
    File(MODEL, 114_260_535, "6bd8278f9da7ef00b4efba1478b05a8d284187dc3de441685ffe23e96c13ec61"),
)
SPARE = 500_000_000  # bytes left free on the disk, whatever else is on it
LONGEST = 45 * 60  # seconds for one go at a story: a Raspberry Pi 4 takes about five minutes
AGAIN = timedelta(hours=1)  # after a download or a story that went wrong
MADE_BY = "kokoro-1"  # changed when every clip should be made again

State = Literal["ready", "making", "waiting", "words", "failed", "none"]


class WontDownload(Exception):
    """In words for the Stories page."""


@dataclass(frozen=True)
class VoiceState:
    """What the Stories page says of the voice itself."""

    on: bool
    words: str = ""  # "" when it's there and nothing needs saying


@dataclass(frozen=True)
class Reading:
    """And of one story."""

    state: State
    missing: tuple[str, ...] = ()  # the words the voice can't say


Speak = Callable[[Job], Awaitable[Sequence[str]]]


def installed() -> bool:
    return importlib.util.find_spec("sherpa_onnx") is not None


class StoryVoice:
    def __init__(
        self, stories: Stories, *, folder: Path | None = None, speak: Speak | None = None,
        files: Sequence[File] = FILES, transport: httpx.AsyncBaseTransport | None = None,
        there: Callable[[], bool] = installed,
    ) -> None:  # fmt: skip
        self.stories = stories
        self.folder = folder or _folder(stories.db.path)
        self.speak = speak or speak_apart
        self.files = files
        self.transport = transport
        self.there = there
        self.going: asyncio.Task[None] | None = None
        self.making = ""  # the clips' folder of the story being read now
        self.got = 0  # bytes of the voice so far
        self.trouble = ""  # why it couldn't be downloaded
        self.later: dict[str, datetime] = {}  # what went wrong, and when to try it again
        self.missing: dict[str, tuple[str, ...]] = {}  # by clips' folder

    # ----- what's there -------------------------------------------------------------------

    def on(self) -> bool:
        return self.stories.settings().own_voice

    @property
    def voice(self) -> Path:
        return self.folder / "voice"

    def has_voice(self) -> bool:
        return all(_size(self.voice / f.name) == f.size for f in self.files)

    def likes(self, told: Told) -> dict[str, str]:
        """How a grown-up said to say this story's words."""
        said = self.stories.said_like()
        words = words_of(told.words)
        stems = {w.removesuffix("'s").removesuffix("'") for w in words}
        return {w: said[w] for w in sorted({*words, *stems}) if w in said}

    def _mark(self, told: Told) -> str:
        """Its clips' folder: another as soon as its words, or how they're said, change."""
        what = json.dumps([MADE_BY, told.sentences, self.likes(told)], sort_keys=True)
        return f"{told.key}-{hashlib.sha256(what.encode()).hexdigest()[:16]}"

    def clip(self, told: Told, n: int) -> Path | None:
        """One sentence's, once all of them are there."""
        folder = self.clips_of(told)
        return folder / f"{n}.wav" if folder and 0 <= n < len(told.sentences) else None

    def clips_of(self, told: Told) -> Path | None:
        if told.built_in or not told.on_wall or not self.on():
            return None
        folder = self.folder / "clips" / self._mark(told)
        ready = all((folder / f"{n}.wav").is_file() for n in range(len(told.sentences)))
        return folder if ready else None

    def reading(self, told: Told) -> Reading:
        if told.built_in or not told.on_wall or not self.on() or not self.there():
            return Reading("none")
        if self.clips_of(told):
            return Reading("ready")
        mark = self._mark(told)
        if mark in self.missing:
            return Reading("words", self.missing[mark])
        if mark == self.making:
            return Reading("making")
        return Reading("failed" if mark in self.later else "waiting")

    def state(self) -> VoiceState:
        if not self.on():
            return VoiceState(False)
        if not self.there():
            return VoiceState(True, "This install of Themi doesn't have the reading voice in it.")
        if self.has_voice():
            return VoiceState(True)
        if self.trouble:
            return VoiceState(True, f"{self.trouble} Themi will try again within the hour.")
        done = min(99, 100 * self.got // sum(f.size for f in self.files))
        return VoiceState(True, f"Downloading the voice: {done}%.")

    # ----- the work -----------------------------------------------------------------------

    def kick(self) -> None:
        """Something may need making, or throwing away. It's done off to the side, as it takes
        minutes."""
        if self.going is None or self.going.done():
            try:
                self.going = asyncio.get_running_loop().create_task(self._work())
            except RuntimeError:  # no loop yet, at the start: the next look finds it
                return

    async def look(self) -> None:
        """Every minute: after a restart, a switch, or an hour since something went wrong."""
        self.kick()

    async def close(self) -> None:
        if self.going is not None and not self.going.done():
            self.going.cancel()  # its process is killed with it
            with suppress(asyncio.CancelledError):
                await self.going

    async def _work(self) -> None:
        try:
            while await self._one():
                pass
        except OSError as exc:  # the disk: full, or not to be written to
            log.warning("The reading voice stopped (%s)", type(exc).__name__)

    async def _one(self) -> bool:
        """The next thing there is to do; False when there's nothing."""
        if not self.on():
            await asyncio.to_thread(shutil.rmtree, self.folder, True)
            self.got, self.trouble, self.later, self.missing = 0, "", {}, {}
            return False
        wanted = {self._mark(t): t for t in self.stories.every() if t.on_wall and not t.built_in}
        await asyncio.to_thread(self._tidy, set(wanted))
        if not self.there():
            return False
        if not self.has_voice():
            return self._may("voice") and await self._download()
        for mark, told in wanted.items():
            if mark not in self.missing and not self.clips_of(told) and self._may(mark):
                await self._read(mark, told)
                return True
        return False

    def _may(self, what: str) -> bool:
        if (at := self.later.get(what)) and clock.now() < at:
            return False
        self.later.pop(what, None)
        return True

    def _tidy(self, wanted: set[str]) -> None:
        """Clips of a story that's gone, off the wall, or has other words now."""
        clips = self.folder / "clips"
        for old in clips.iterdir() if clips.is_dir() else ():
            if old.name not in wanted:
                shutil.rmtree(old, ignore_errors=True)

    async def _read(self, mark: str, told: Told) -> None:
        out = self.folder / "clips" / mark
        before = _count(out)
        self.making = mark
        job = Job(str(self.voice), str(out), tuple(told.sentences), self.likes(told))
        try:
            if missing := await self.speak(job):
                self.missing[mark] = tuple(missing)
                return
        except (TimeoutError, RuntimeError) as exc:
            log.warning("A story wasn't read to its end this time (%s)", exc)
        finally:
            self.making = ""
        if _count(out) == before:  # it got nowhere; if it did, it goes on from there at once
            self.later[mark] = clock.now() + AGAIN

    async def _download(self) -> bool:
        self.trouble = ""
        try:
            await self._fetch_all()
        except (WontDownload, httpx.HTTPError, OSError) as exc:
            if not self.on():
                return True  # there's the rest of it to throw away
            log.warning("The reading voice wasn't downloaded (%s)", type(exc).__name__)
            words = str(exc) if isinstance(exc, WontDownload) else ""
            self.trouble = words or "The voice couldn't be downloaded."
            self.later["voice"] = clock.now() + AGAIN
            return False
        return True

    async def _fetch_all(self) -> None:
        self.voice.mkdir(parents=True, exist_ok=True)
        need = sum(f.size for f in self.files)
        if shutil.disk_usage(self.voice).free < need + SPARE:
            raise WontDownload("There isn't room on the disk for the voice.")
        timeout = httpx.Timeout(30, read=60)
        async with httpx.AsyncClient(
            transport=self.transport, timeout=timeout, follow_redirects=True
        ) as client:
            self.got = 0
            for file in self.files:
                await self._fetch(client, file)
                self.got += file.size

    async def _fetch(self, client: httpx.AsyncClient, file: File) -> None:
        """One file, going on from where a download broke off."""
        whole = self.voice / file.name
        if _size(whole) == file.size:
            return
        part, before = whole.with_suffix(".part"), self.got
        start = _size(part)
        if start >= file.size:
            part.unlink()
            start = 0
        asked = {"Range": f"bytes={start}-"} if start else {}
        async with client.stream("GET", FROM + file.name, headers=asked) as answer:
            answer.raise_for_status()
            if answer.status_code != 206:
                start = 0
            with part.open("ab" if start else "wb") as out:
                async for chunk in answer.aiter_bytes():
                    start += len(chunk)
                    if start > file.size:
                        break
                    out.write(chunk)
                    self.got = before + start
                    if not self.on():
                        raise WontDownload("It was turned off.")
        if start < file.size:
            raise httpx.ReadError("it broke off")  # the rest next time
        if start > file.size or await asyncio.to_thread(_sha256, part) != file.sha256:
            part.unlink()
            raise WontDownload("What came wasn't the voice Themi expects, so it was deleted.")
        part.replace(whole)
        self.got = before


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _count(folder: Path) -> int:
    return len(list(folder.glob("*.wav"))) if folder.is_dir() else 0


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _folder(db_path: str) -> Path:
    """Beside the database; for one in memory (the tests), a folder made only if it's used."""
    if db_path == ":memory:":
        return Path(tempfile.gettempdir()) / f"themi-{FOLDER}-{id(db_path):x}-{clock.now():%f}"
    return Path(db_path).parent / FOLDER


async def speak_apart(job: Job, *, seconds: float = LONGEST) -> Sequence[str]:
    """`story_speaker.speak` in a process of its own, killed when it takes too long or Themi
    stops."""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-P", "-m", "themi_home.story_speaker",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,  # it could quote the story
    )  # fmt: skip
    try:
        async with asyncio.timeout(seconds):
            said, _ = await process.communicate(json.dumps(asdict(job)).encode())
    except TimeoutError:
        raise TimeoutError("it took too long") from None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode != 0:
        raise RuntimeError(f"the reading voice ended with {process.returncode}")
    answer: Mapping[str, Sequence[str]] = json.loads(said)
    return answer["missing"]
