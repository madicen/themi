"""NY2: the page's sums for the ball (`static/new-year.js`) against `new_year_drop.state`, run in
node; and what the sign says."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.unit.test_wall_look import contrast
from themi_home.new_year_drop import CHILDREN, Drop, state

NODE = shutil.which("node")
STATIC = Path(__file__).parents[2] / "src/themi_home/web/static"
in_node = pytest.mark.skipif(NODE is None, reason="node isn't installed")
SEVEN = datetime(2027, 1, 1, 3, tzinfo=UTC)
DROP = Drop(CHILDREN, 2026, SEVEN, timedelta(minutes=1), timedelta(minutes=5),
            ZoneInfo("America/Los_Angeles"))  # fmt: skip


def node(expression: str) -> Any:
    script = (STATIC / "new-year.js").read_text() + f"\nconsole.log(JSON.stringify({expression}));"
    done = subprocess.run(
        [str(NODE), "-e", script], capture_output=True, text=True, check=True, timeout=30
    )
    return json.loads(done.stdout)


def ms(left: timedelta) -> int:
    return round(left / timedelta(milliseconds=1))


def ball(drop: Drop, now: datetime) -> dict[str, Any]:
    here = state(drop, now)
    return {"phase": here.phase, "left": ms(here.left), "fall": ms(drop.fall),
            "show": ms(drop.show), "waits": drop.waits}  # fmt: skip


@in_node
@pytest.mark.parametrize("waits", [False, True])
@pytest.mark.parametrize("fall", [timedelta(seconds=10), timedelta(minutes=1)])
def test_the_page_counts_as_the_server_does(waits: bool, fall: timedelta) -> None:
    """From every moment it could be told at, to every moment after."""
    drop = replace(DROP, waits=waits, fall=fall)
    told = [SEVEN + timedelta(seconds=s) for s in (-20000, -61, -60, -59.5, -10, -3, 0, 120, 299)]
    if waits:
        told = [t for t in told if state(drop, t).phase in ("before", "waiting")]
    after = [timedelta(seconds=s) for s in (0, 0.25, 1, 9.5, 58, 60, 61, 300, 361, 19990, 20000)]
    said = node(
        f"{json.dumps([ball(drop, t) for t in told])}.map(function (b) {{"
        f" return {json.dumps([ms(a) for a in after])}.map(function (g) {{"
        " return themiBall.at(b, g); }); })"
    )
    for t, row in zip(told, said, strict=True):
        for gone, page in zip(after, row, strict=True):
            here = state(drop, t + gone)
            if t + gone >= SEVEN + timedelta(hours=1):
                continue
            assert page["phase"] == here.phase, (t, gone)
            assert page["left"] == pytest.approx(ms(here.left), abs=1), (t, gone)
            assert page["fallen"] == pytest.approx(here.fallen, abs=1e-6), (t, gone)


@in_node
def test_what_the_sign_says() -> None:
    def sign(left: float, phase: str = "before") -> list[str]:
        found = node(f"themiBall.sign({json.dumps({'phase': phase, 'left': left * 1000})})")
        return [found["size"], found["text"]]

    assert sign(5 * 3600 + 42 * 60 + 18) == ["long", "5:42:18"]
    assert sign(3600) == ["long", "1:00:00"]
    assert sign(42 * 60 + 18) == ["clock", "42:18"]
    assert sign(61) == ["clock", "1:01"]
    assert sign(60) == ["one", "60"]
    assert sign(59.2, "falling") == ["one", "60"]  # each number for the whole of its second
    assert sign(0.4, "falling") == ["one", "1"]
    assert sign(60, "waiting") == ["clock", "1:00"]


@in_node
def test_it_asks_often_only_near_the_drop() -> None:
    def every(left: float, phase: str = "before") -> int:
        here = {"phase": phase, "left": left * 1000}
        found: int = node(f'themiBall.every({{"fall": 60000}}, {json.dumps(here)})')
        return found

    assert every(3600) == 60000
    assert every(200) == 20000  # in time for the two minutes
    assert every(180) == every(90) == every(30, "falling") == every(60, "waiting") == 5000
    assert every(-20, "landed") == 60000


def tokens(night: bool) -> dict[str, str]:
    css = (STATIC / "new-year.css").read_text()
    day, dark = (re.search(rule + r" \{(.*?)\}", css, re.S)
                 for rule in (r"\.wall-ny, \.ny-view", r"\n\.ny-night"))  # fmt: skip
    assert day and dark
    found = dict(re.findall(r"(--[\w-]+): (#\w{6})", day[1]))
    return {**found, **dict(re.findall(r"(--[\w-]+): (#\w{6})", dark[1]))} if night else found


@pytest.mark.parametrize("night", [False, True])
def test_its_words_keep_their_contrast(night: bool) -> None:
    t = tokens(night)
    pairs = [("--on-ny-sky", "--ny-sky"), ("--ny-soft", "--ny-sky"),
             ("--on-ny-board", "--ny-board"), ("--on-ny-sky", "--ny-round"),
             ("--on-ny-coral", "--ny-coral")]  # fmt: skip
    assert [(a, b) for a, b in pairs if contrast(t[a], t[b]) < 4.5] == []


def test_colours_are_tokens() -> None:
    css = (STATIC / "new-year.css").read_text()
    rules = [r for r in re.findall(r"\{[^{}]*\}", css) if re.search(r"#[0-9a-f]{3,6}\b", r)]
    assert all(re.search(r"--[\w-]+: #", r) for r in rules) and len(rules) == 3


def test_the_mornings_words_keep_their_contrast() -> None:
    """NY6"""
    rule = re.search(r"\.ny-morning \{(.*?)\}", (STATIC / "new-year.css").read_text(), re.S)
    assert rule is not None
    t = dict(re.findall(r"(--[\w-]+): (#\w{6})", rule[1]))
    pairs = [("--on-ny-dawn", "--ny-dawn"), ("--on-ny-dawn", "--ny-am-roof"),
             ("--on-ny-coral", "--ny-coral"), ("--on-ny-close", "--ny-close")]  # fmt: skip
    assert [(a, b) for a, b in pairs if contrast(t[a], t[b]) < 4.5] == []
