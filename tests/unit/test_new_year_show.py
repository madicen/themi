"""NY3: the fireworks (`static/new-year-show.js`), run in node with a random and a time of their
own: from a dark sky, one rocket and then more, and never too many at once."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

NODE = shutil.which("node")
STATIC = Path(__file__).parents[2] / "src/themi_home/web/static"
pytestmark = pytest.mark.skipif(NODE is None, reason="node isn't installed")

RUN = """
function seeded(n) { return function () { n = (n * 16807) % 2147483647; return n / 2147483647; }; }
// a show of `seconds`, sixty frames a second: what each frame had, and when each burst began
function run(look, seconds, each) {
  var bursts = [], frames = [];
  var show = new ThemiShow(look, seeded(7), function () { bursts.push(show.t); });
  for (var i = 0; i < seconds * 60; i++) {
    if (each) each(show, i / 60);
    show.step(1 / 60);
    frames.push([show.t, show.rockets.length, show.sparks.length]);
  }
  return { bursts: bursts, frames: frames, over: show.over(), limit: show.limit };
}
"""


def node(expression: str) -> Any:
    script = (STATIC / "new-year-show.js").read_text() + RUN
    done = subprocess.run(
        [str(NODE), "-e", f"{script}\nconsole.log(JSON.stringify({expression}));"],
        capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    return json.loads(done.stdout)


def most_in_a_second(bursts: list[float]) -> int:
    return max(sum(1 for b in bursts if a <= b < a + 1) for a in bursts)


@pytest.mark.parametrize("look", ["bright", "soft"])
def test_a_dark_sky_then_one_rocket_then_more(look: str) -> None:
    assert node("(function (s) { return [s.rockets, s.sparks]; })(new ThemiShow('bright'))") == [
        [], []]  # fmt: skip
    show = node(f"run('{look}', 40)")
    first = next(t for t, rockets, _ in show["frames"] if rockets)
    lit = next(t for t, _, sparks in show["frames"] if sparks)
    assert 0.2 < first < 0.5
    assert first + 1 < lit == show["bursts"][0]  # nothing's lit until it has climbed
    assert all(rockets <= 1 for t, rockets, _ in show["frames"] if t < 2)
    gaps = [b - a for a, b in zip(show["bursts"], show["bursts"][1:], strict=False)]
    early = [g for g, b in zip(gaps, show["bursts"], strict=False) if b < 10]
    late = [g for g, b in zip(gaps, show["bursts"], strict=False) if b >= 14]
    assert min(early[:2]) > max(late)  # closer together over the first ten seconds
    assert max(late) < (1.5 if look == "bright" else 2.4)


def test_never_more_than_three_begin_in_a_second() -> None:
    show = node(
        "run('bright', 25, function (s, t) { if (t === 3) for (var i = 0; i < 50; i++) s.send(); })"
    )
    assert most_in_a_second(show["bursts"]) == 3  # fifty taps at once, and they take their turn
    assert len([b for b in show["bursts"] if 4 < b < 17]) >= 36
    assert max(sparks for _, _, sparks in show["frames"]) <= 900


def test_slow_frames_get_fewer_sparks() -> None:
    slow = node("run('bright', 40, function (s) { s.took(0.08); s.send(); })")
    assert slow["limit"] == 260
    assert max(sparks for t, _, sparks in slow["frames"] if t > 5) <= 260
    assert node("run('bright', 5, function (s) { s.took(5); })")["limit"] == 900  # it was hidden


def test_a_tap_sends_one_there() -> None:
    spot = node(
        "(function (s) { s.send(300, 400); s.step(0.01); return s.rockets[0]; })"
        "(new ThemiShow('bright', seeded(7)))"
    )
    assert (spot["x"], spot["to"], round(spot["y"])) == (300, 400, 1240)  # up from the rooftops
    low = node(
        "(function (s) { s.send(-900, 1800); s.step(0.01); return s.rockets[0]; })"
        "(new ThemiShow('bright', seeded(7)))"
    )
    assert (low["x"], low["to"]) == (0, 1000)


def test_a_page_that_was_hidden_carries_on() -> None:
    said = node(
        "(function (s) { for (var i = 0; i < 60; i++) s.step(1 / 60); s.step(600);"
        " return [s.t, s.rockets.length + (s.sparks.length ? 1 : 0)]; })"
        "(new ThemiShow('bright', seeded(7)))"
    )
    assert said[0] == pytest.approx(1.1) and said[1] <= 1


def test_at_the_end_the_last_ones_finish() -> None:
    show = node("run('bright', 26, function (s, t) { if (t === 20) s.stop(); s.send(); })")
    assert show["over"]
    assert max(show["bursts"]) < 21.3
    assert [n for t, _, n in show["frames"] if 20.5 < t < 21]  # not put out all at once
    assert show["frames"][-1][1:] == [0, 0]


def test_a_still_for_reduced_motion() -> None:
    first, asked = node(
        "(function (s) { s.still(); var a = s.sparks.length; s.still(540, 500);"
        " return [a, s.sparks.some(function (p) {"
        " return Math.hypot(p.x - 540, p.y - 500) < 400; })];"
        " })(new ThemiShow('soft', seeded(7)))"
    )
    assert 100 < first <= 5 * 130 and asked is True
