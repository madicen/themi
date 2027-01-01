"""SY3: the reading voice itself: Kokoro (a small voice model, Apache 2.0), run by sherpa-onnx
(Apache 2.0) on this computer. Nothing is sent anywhere.

It's used in a process of its own, never in Themi's: `python -m themi_home.story_speaker` takes a
job on standard input and writes a WAV file a sentence (SY4). `tools/make_story_audio.py` runs it
for the stories that come with Themi.
"""

from __future__ import annotations

import array
import io
import json
import os
import sys
import tempfile
import wave
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from themi_home.story_sounds import read, worked_out

MODEL, VOICES = "model.int8.onnx", "voices.bin"
WORDS, TOKENS = "lexicon-us-en.txt", "tokens.txt"
WARM = 3  # which of the model's voices: af_heart, the one its makers rate best
SPEED = 0.9  # a little slower than it talks
MAX_MEMORY = 1500 * 1024**2
PEAK = 0.8  # every sentence as loud as the last, at its loudest


@dataclass(frozen=True)
class Job:
    voice: str  # the folder the model is in
    out: str  # where the clips go: 0.wav, 1.wav...
    sentences: tuple[str, ...]
    likes: Mapping[str, str]  # how a grown-up says a word, by the word
    speaker: int = WARM
    speed: float = SPEED
    threads: int = 2


class Speaker:
    def __init__(self, job: Job) -> None:
        import sherpa_onnx  # pyright: ignore[reportMissingImports]  # an optional extra (SY4)

        so: Any = sherpa_onnx
        folder = Path(job.voice)
        known = read(folder / WORDS)
        more, self.missing = worked_out(" ".join(job.sentences), known, job.likes)
        self.job = job
        with tempfile.TemporaryDirectory() as temp:
            lists = [str(folder / WORDS)]
            if more:
                extra = Path(temp) / "more.txt"
                extra.write_text("".join(f"{w} {s}\n" for w, s in more.items()), encoding="utf-8")
                lists.insert(0, str(extra))  # the first list with a word in it says how
            kokoro = so.OfflineTtsKokoroModelConfig(
                model=str(folder / MODEL), voices=str(folder / VOICES),
                tokens=str(folder / TOKENS), lexicon=",".join(lists), lang="en-us",
            )  # fmt: skip
            self.tts = so.OfflineTts(so.OfflineTtsConfig(
                model=so.OfflineTtsModelConfig(kokoro=kokoro, num_threads=job.threads)
            ))  # fmt: skip

    def wav(self, sentence: str) -> bytes:
        said = self.tts.generate(sentence, sid=self.job.speaker, speed=self.job.speed)
        return as_wav(said.samples, said.sample_rate)


def as_wav(samples: Sequence[float], rate: int) -> bytes:
    """16-bit mono, which every browser plays."""
    top = max((abs(s) for s in samples), default=0.0)
    if top < 0.01:
        raise ValueError("the voice said nothing")
    scale = PEAK * 32767 / top
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        pcm = array.array("h", (int(s * scale) for s in samples))
        if sys.byteorder == "big":
            pcm.byteswap()
        file.writeframes(pcm.tobytes())
    return out.getvalue()


def speak(job: Job) -> list[str]:
    """Every sentence that isn't there yet. The words the voice can't say, if any: then nothing is
    made, as they'd only be left out."""
    speaker = Speaker(job)
    if speaker.missing:
        return speaker.missing
    out = Path(job.out)
    out.mkdir(parents=True, exist_ok=True)
    parent = os.getppid()
    for n, sentence in enumerate(job.sentences):
        if os.getppid() != parent:  # Themi has gone, and nobody's waiting
            break
        clip = out / f"{n}.wav"
        if clip.exists():
            continue
        part = clip.with_suffix(".part")
        part.write_bytes(speaker.wav(sentence))
        part.replace(clip)  # whole, or not there
    return []


def _limit_memory() -> None:
    """It takes about 440 MB. Themi and the rest of a small computer need theirs."""
    try:
        import resource
    except ImportError:  # Windows
        return
    resource.setrlimit(resource.RLIMIT_DATA, (MAX_MEMORY, MAX_MEMORY))


def main() -> None:
    _limit_memory()
    if hasattr(os, "nice"):
        os.nice(15)  # the wall and the chat come first
    asked = json.load(sys.stdin)
    missing = speak(Job(**{**asked, "sentences": tuple(asked["sentences"])}))
    json.dump({"missing": missing}, sys.stdout)


if __name__ == "__main__":
    main()
