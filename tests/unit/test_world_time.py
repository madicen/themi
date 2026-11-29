"""F66c, Erin's bug #297: "What time is it in Colorado?" at 5:56 pm Pacific is 6:56 pm."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from themi import clock
from themi.core.world_time import Place, find_place, locate, map_note, time_words
from themi.standard.conversation_mode import is_request

HOME = "America/Los_Angeles"


@dataclass(frozen=True)
class Point:
    lat: float
    lon: float


MAP = {
    "london": Point(51.507, -0.128),
    "denver, co": Point(39.739, -104.990),
    "mumbai": Point(19.076, 72.878),
    "boise": Point(43.615, -116.202),
}
looked_up: list[str] = []


async def on_the_map(name: str) -> Point | None:
    """F66h: a stand-in for the travel module's geocoder."""
    looked_up.append(name)
    return MAP.get(name.lower())


async def found(said: str) -> Place:
    place = await locate(said, on_the_map)
    assert place is not None
    return place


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
async def test_london_is_already_sunday() -> None:
    place = await found("london?")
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
async def test_a_city_a_zone_and_an_unknown_place() -> None:
    denver = await found("Denver, CO")
    assert denver.zone == "America/Denver"
    assert find_place("Asia/Kolkata") is not None
    assert "30 minutes" in time_words(await found("Mumbai"), HOME)
    assert await locate("Narnia", on_the_map) is None


async def test_f66h_states_countries_and_zones_need_no_map() -> None:
    looked_up.clear()
    for said in ("Colorado", "Japan", "Asia/Kolkata", "Washington DC"):
        place = await locate(said, on_the_map)
        assert place is not None and not place.on_map
    assert looked_up == []


async def test_f66h_no_city_table_and_no_map_is_unknown() -> None:
    """The ~130-city table is gone: a city without the map is unknown, never guessed."""
    assert find_place("Denver") is None and find_place("London") is None
    assert await locate("Boise", None) is None


@pytest.mark.usefixtures("saturday_evening")
async def test_f66h_a_town_on_the_map_says_which_zone_it_found() -> None:
    boise = await found("Boise")
    assert boise.zone == "America/Boise" and boise.on_map
    assert time_words(boise, HOME).startswith("In Boise it's 6:56 pm, Saturday 28 November")
    assert map_note(boise) == (
        " (Found on the map, on Boise time. If they might mean another Boise, ask which.)"
    )
    assert map_note(Place("the middle of the Pacific", "Etc/GMT+10", on_map=True)) == (
        " (Found on the map.)"
    )


@pytest.mark.parametrize(
    "text",
    ["What time is it in Colorado?", "what's the time in London", "is it late in Tokyo?",
     "what's the time difference with Denver"],
)  # fmt: skip
def test_the_time_elsewhere_goes_to_the_tools(text: str) -> None:
    assert is_request(text)


def test_the_time_at_home_alone_stays_in_chat() -> None:
    assert not is_request("ugh, what time is it, I'm so tired")
