"""SN2: the page's sums for where Santa is (`static/santa-globe.js`) against `santa_route`'s,
run in node, and the land dots it draws."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from themi_home.santa_route import POLE, Way, Word, route, way, where

NODE = shutil.which("node")
STATIC = Path(__file__).parents[2] / "src/themi_home/web/static"
PACIFIC = ZoneInfo("America/Los_Angeles")
pytestmark = pytest.mark.skipif(NODE is None, reason="node isn't installed")


def local(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PACIFIC)


def ms(moment: datetime) -> int:
    return round(moment.timestamp() * 1000)


def for_page(night: Way) -> dict[str, Any]:
    return {
        "visits": [
            {"name": v.name, "lat": v.lat, "lon": v.lon, "at": ms(v.at), "leaves": ms(v.leaves),
             "home": v.home, "pole": v.name == POLE}
            for v in night.visits
        ],
        "stays": night.stays,
        "since": ms(night.since) if night.since else None,
        "known": night.visits[night.home].known,
    }  # fmt: skip


def node(expression: str) -> Any:
    script = (
        STATIC / "santa-globe.js"
    ).read_text() + f"\nconsole.log(JSON.stringify({expression}));"
    done = subprocess.run(
        [str(NODE), "-e", script], capture_output=True, text=True, check=True, timeout=30
    )
    return json.loads(done.stdout)


@pytest.mark.parametrize(
    ("word", "home"),
    [
        (Word(), (37.7, -122.4)),
        (Word(), None),
        (Word(waits=True), (37.7, -122.4)),
        (Word(held_at=local(24, 22, 30)), (37.7, -122.4)),
        (Word(waits=True, sent_at=local(25, 0, 25)), (37.7, -122.4)),
        (Word(waits=True, sent_at=local(25, 0, 25), been_at=local(25, 1)), (37.7, -122.4)),
    ],
)
def test_the_page_says_what_the_server_does(word: Word, home: tuple[float, float] | None) -> None:
    visits = route(2026, home, time(23, 45), PACIFIC)
    night = way(visits, word, local(25, 1, 5))
    times = [local(24, 0) + timedelta(minutes=17 * n) for n in range(110)]
    said = node(
        f"(function (way, times) {{ return times.map(function (t) {{"
        " var w = themiSanta.where(way, t);"
        " return [themiSanta.words(way, w), w.miles, w.here[0], w.here[1]]; }); })"
        f"({json.dumps(for_page(night))}, {json.dumps([ms(t) for t in times])})"
    )
    for t, (words, miles, lat, lon) in zip(times, said, strict=True):
        here = where(night, t)
        assert (words, miles) == (here.words, here.miles), t
        assert (lat, lon) == pytest.approx((here.lat, here.lon), abs=1e-6)


def test_the_globe_is_lit_behind_him_and_dim_ahead() -> None:
    night = way(route(2026, (37.7, -122.4), time(23, 45), PACIFIC), Word(), local(24, 21, 5))
    land = (STATIC / "santa-land.json").read_text()

    def drawn(moment: datetime) -> dict[str, Any]:
        found = node(
            f"(themiSanta.use(themiSanta.unpack({land})),"
            f" themiSanta.globe({json.dumps(for_page(night))}, {ms(moment)}, 490))"
        )
        assert isinstance(found, dict)
        return found

    assert drawn(local(24, 0, 30))["lit"] == ""  # not set off yet
    new_york = drawn(local(24, 21, 5))
    assert new_york["lit"].count("M") > 100
    assert new_york["dim"].count("M") > 100
    assert new_york["ahead"] and new_york["been"] and new_york["home"]
    done = drawn(local(25, 9))
    assert done["dim"] == ""
    assert done["ahead"] == ""


def test_the_land_is_a_small_file() -> None:
    assert (STATIC / "santa-land.json").stat().st_size < 4000
