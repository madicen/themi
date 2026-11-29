"""F66c, Erin's bug #297: "What time is it in Colorado?" at 5:56 pm Pacific is 6:56 pm."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from themi import clock
from themi.core.world_time import find_place, time_words
from themi.standard.conversation_mode import is_request

HOME = "America/Los_Angeles"


@pytest.fixture
def saturday_evening() -> None:
    clock.freeze(datetime(2026, 11, 29, 1, 56, tzinfo=UTC))  # Sat 28 Nov, 5:56 pm Pacific


@pytest.mark.usefixtures("saturday_evening")
def test_bug_297_colorado_is_an_hour_ahead() -> None:
    place = find_place("Colorado")
    assert place is not None and place.zone == "America/Denver"
    assert time_words(place, HOME) == (
        "In Colorado it's 6:56 pm, Saturday 28 November (an hour ahead of home)."
    )


@pytest.mark.usefixtures("saturday_evening")
def test_london_is_already_sunday() -> None:
    place = find_place("london?")
    assert place is not None
    assert time_words(place, HOME).startswith("In london it's 1:56 am, Sunday 29 November")
    assert "8 hours ahead of home" in time_words(place, HOME)


def test_arizona_in_summer_is_pacific_time() -> None:
    clock.freeze(datetime(2026, 7, 1, 19, tzinfo=UTC))  # noon Pacific daylight time
    place = find_place("Arizona")
    assert place is not None
    words = time_words(place, HOME)
    assert "12:00 pm" in words and "the same time as home" in words
    assert "Navajo Nation" in words  # a state on two zones says so


@pytest.mark.usefixtures("saturday_evening")
def test_a_city_a_zone_and_an_unknown_place() -> None:
    denver = find_place("Denver, CO")
    assert denver is not None and denver.zone == "America/Denver"
    assert find_place("Asia/Kolkata") is not None
    assert "30 minutes" in time_words(find_place("Mumbai"), HOME)  # type: ignore[arg-type]
    assert find_place("Narnia") is None


@pytest.mark.parametrize(
    "text",
    ["What time is it in Colorado?", "what's the time in London", "is it late in Tokyo?",
     "what's the time difference with Denver"],
)  # fmt: skip
def test_the_time_elsewhere_goes_to_the_tools(text: str) -> None:
    assert is_request(text)


def test_the_time_at_home_alone_stays_in_chat() -> None:
    assert not is_request("ugh, what time is it, I'm so tired")
