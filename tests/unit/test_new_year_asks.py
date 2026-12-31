"""NY7: the ways a child asks about the ball drop, and what's something else."""

from __future__ import annotations

import pytest

from themi_home.new_year_children import REALLY, TIME, WHEN


@pytest.mark.parametrize(
    "said",
    [
        "when does the ball drop",
        "when's the ball drop",
        "when will the ball come down",
        "when is the ball going to drop",
        "when are the fireworks",
        "when do the fireworks start",
        "how long until the ball drops",
        "how much longer till the ball drop",
        "how long is it until the ball drop",
        "how many minutes until the countdown",
        "what time does the ball drop",
        "what time is the ball drop",
        "is the ball dropping soon",
        "when does the ball fall",
    ],
)
def test_when(said: str) -> None:
    assert WHEN.search(said) and not REALLY.search(said) and not TIME.search(said)


@pytest.mark.parametrize(
    "said",
    [
        "is it really midnight",
        "is it midnight",
        "is it actually midnight now",
        "is it real midnight",
        "is this the real midnight",
        "is it the real new year",
        "is it new year yet",
        "is it new year's yet",
        "is it the new year",
        "is it 2027 yet",
        "is it already 2027",
        "it's not really midnight",
        "it isn't midnight",
        "that's not real midnight",
        "isn't it midnight",
        "was it really midnight",
        "was that the real midnight",
        "is midnight real",
        "is this midnight fake",
        "is this the real ball drop",
        "is this a fake midnight",
        "has new year started",
        "did we miss midnight",
        "when is it really midnight",
        "when's midnight",
        "how long until midnight",
        "how long till new year",
        "when is it new year",
        "is it midnight for real",
    ],
)
def test_really(said: str) -> None:
    assert REALLY.search(said) and not WHEN.search(said)


@pytest.mark.parametrize(
    "said",
    [
        "what time is it",
        "what's the time",
        "what is the real time",
        "do you know what time it is",
        "tell me the time",
    ],
)
def test_the_time(said: str) -> None:
    assert TIME.search(said)


@pytest.mark.parametrize(
    "said",
    [
        "when is new year's day",
        "how long until new year's day",
        "is it new year's eve",
        "is it new year's day tomorrow",
        "what's a new year's resolution",
        "happy new year",
        "what needs doing",
        "can i stay up till midnight",
        "is it really raining",
        "when is dinner",
        "what time is dinner",
        "where's my ball",
        "when is soccer ball practice",
        "can i drop the ball off",
        "when does the ball game start",
        "what happens at midnight",
        "is it time for bed",
    ],
)
def test_something_else(said: str) -> None:
    assert not [r.pattern for r in (WHEN, REALLY, TIME) if r.search(said)]
