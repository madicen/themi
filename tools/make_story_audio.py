"""Record the stories that come with Themi (SY3): a clip a sentence, in the reading voice.

    .venv/bin/python tools/make_story_audio.py                # writes static/audio/stories/
    .venv/bin/python tools/make_story_audio.py fox bear       # only these
    .venv/bin/python tools/make_story_audio.py --try DIR fox  # in three voices, to choose by ear

Run by a developer after a built-in story's words change, never by a test. It needs the
`story_voice` extra and ffmpeg. The voice's files (`story_speaker`) are read from
~/.cache/themi/story-voice, or $THEMI_STORY_VOICE, and never committed: see
`themi_home.story_voice.FILES` for where they come from and their fingerprints.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).parents[1] / "src"
sys.path.insert(0, str(SRC))
from themi_home.story_book import BUILT_IN, BY_KEY, sentences  # noqa: E402
from themi_home.story_speaker import VOICE as SPEAKER  # noqa: E402
from themi_home.story_speaker import Job, speak  # noqa: E402

OUT = SRC / "themi_home/web/static/audio/stories"
VOICE = Path(os.environ.get("THEMI_STORY_VOICE", Path.home() / ".cache/themi/story-voice"))
TRY = {"heart": 3, "bella": 2, "emma": 21}  # two American voices and a British one
KBPS = 48


def record(key: str, speaker: int, out: Path) -> None:
    said = sentences(BY_KEY[key].words)
    with tempfile.TemporaryDirectory() as temp:
        missing = speak(Job(str(VOICE), temp, tuple(said), {}, speaker, threads=4))
        if missing:
            sys.exit(f"{key}: the voice can't say {', '.join(missing)}")
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob(f"{key}-*.m4a"):
            old.unlink()
        for n in range(len(said)):
            # mono AAC, which every browser plays, without the clip's own silence at each end
            quiet = "silenceremove=start_periods=1:start_silence=0.05:start_threshold=-50dB"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", f"{temp}/{n}.wav",
                 "-af", f"{quiet},areverse,{quiet},areverse", "-c:a", "aac", "-b:a", f"{KBPS}k",
                 "-movflags", "+faststart", str(out / f"{key}-{n}.m4a")],
                check=True,
            )  # fmt: skip


def main() -> None:
    asked = argparse.ArgumentParser(description=__doc__)
    asked.add_argument("keys", nargs="*", choices=[*BY_KEY, []], default=[])
    asked.add_argument("--try", dest="into", type=Path)
    args = asked.parse_args()
    for key in args.keys or [s.key for s in BUILT_IN]:
        if args.into:
            for name, speaker in TRY.items():
                record(key, speaker, args.into / name)
        else:
            record(key, SPEAKER, OUT)
        print(key)


if __name__ == "__main__":
    main()
