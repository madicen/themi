"""Make the fireworks' quiet pops (NY3) with ffmpeg alone: original sounds, synthesised from
code, so they're ours to give away (CC0, see static/audio/LICENCES.md).

    python3 tools/make_pops.py   # writes src/themi_home/web/static/audio/pops/*.m4a

Each is a soft, low thump and a little crackle after it, the way one sounds from streets away:
no crack at the start, and under a second and a half. The noise is seeded: the same file each time.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

OUT = Path(__file__).parents[1] / "src" / "themi_home" / "web" / "static" / "audio" / "pops"
RATE = 48000
SECONDS = 1.3
# the thump's pitch, how fast it fades, and how much crackle follows
POPS = {"pop-1": (78, 9.0, 0.10), "pop-2": (64, 7.0, 0.07), "pop-3": (92, 11.0, 0.13)}


def filters(pitch: int, fades: float, crackle: float) -> str:
    rise = "min(t/0.012,1)"
    thump = f"0.55*{rise}*exp(-{fades}*t)*sin(2*PI*({pitch}*t+{pitch / 40:.3f}*(1-exp(-14*t))))"
    return (
        f"aevalsrc='{thump}':s={RATE}:d={SECONDS}[thump];"
        f"anoisesrc=color=brown:seed=7:r={RATE}:d={SECONDS}:a=0.9,lowpass=f=420,"
        f"volume='{rise}*exp(-6*t)*0.8':eval=frame[rumble];"
        f"anoisesrc=color=white:seed={pitch}:r={RATE}:d={SECONDS}:a=0.9,"
        f"highpass=f=1800,lowpass=f=6500,"
        f"volume='{crackle}*between(t,0.12,1.2)*exp(-3.2*(t-0.12))"
        f"*gt(sin(t*{pitch * 3})*sin(t*{pitch * 7}),0.55)':eval=frame[crackle];"
        "[thump][rumble][crackle]amix=inputs=3:normalize=0,"
        f"afade=t=out:st={SECONDS - 0.25}:d=0.25,volume=0.4[out]"
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, made in POPS.items():
        target = OUT / f"{name}.m4a"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-filter_complex", filters(*made),
             "-map", "[out]", "-ac", "1", "-ar", str(RATE), "-c:a", "aac", "-b:a", "64k",
             "-movflags", "+faststart", str(target)],
            check=True,
        )  # fmt: skip
        print(f"{target.name}: {target.stat().st_size} bytes")


if __name__ == "__main__":
    main()
