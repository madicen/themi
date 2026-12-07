"""FR1: the fridge list's places and days, worked out without the model."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from themi.config import available_modules
from themi.modules.groups import guests, members
from themi_home.groups import FRIDGE
from themi_home.leftovers import (
    DEFAULT_PLACES,
    LeftoversSettings,
    WhichPlace,
    day_from,
    match_place,
    parse_places,
)

PLACES = parse_places(DEFAULT_PLACES)
WED = date(2026, 10, 21)


def where(said: str) -> str:
    return match_place(PLACES, said).name


def test_the_six_starting_places_the_first_the_default() -> None:
    assert [(p.name, p.kind) for p in PLACES] == [
        ("Kitchen fridge", "fridge"),
        ("Kitchen freezer", "freezer"),
        ("Flex drawer", "fridge"),
        ("Garage fridge", "fridge"),
        ("Garage freezer", "freezer"),
        ("Cheese fridge", "aging"),
    ]


@pytest.mark.parametrize(
    ("said", "place"),
    [
        ("", "Kitchen fridge"),
        ("fridge", "Kitchen fridge"),
        ("the Refrigerator", "Kitchen fridge"),
        ("icebox", "Kitchen fridge"),
        ("freezer", "Kitchen freezer"),
        ("deep freeze", "Kitchen freezer"),
        ("the flex drawer", "Flex drawer"),
        ("garage fridge", "Garage fridge"),
        ("the fridge in the garage", "Garage fridge"),
        ("garage freezer", "Garage freezer"),
        ("the freezer in the garage", "Garage freezer"),
        ("cheese fridge", "Cheese fridge"),
        ("cheese", "Cheese fridge"),
        ("pantry shelf", "Kitchen fridge"),  # nothing named: the default
    ],
)
def test_their_words_pick_the_place(said: str, place: str) -> None:
    assert where(said) == place


def test_the_garage_alone_asks_which() -> None:
    with pytest.raises(WhichPlace) as asked:
        where("the garage")
    assert [p.name for p in asked.value.places] == ["Garage fridge", "Garage freezer"]


def test_a_place_needs_a_kind_a_name_of_its_own_and_a_word_themi_notices() -> None:
    with pytest.raises(ValidationError, match="fridge, freezer or aging"):
        LeftoversSettings(places=("Shed (cupboard): shed",))
    with pytest.raises(ValidationError, match="two places called"):
        LeftoversSettings(places=("Fridge (fridge): fridge", "fridge (freezer): freezer"))
    with pytest.raises(ValidationError, match="may not notice 'Shed'"):
        LeftoversSettings(places=("Fridge (fridge): fridge", "Shed (fridge): shed"))
    with pytest.raises(ValidationError, match="at least one place"):
        LeftoversSettings(places=())
    tidy = LeftoversSettings(places=("  Wine  cooler (fridge):  wine cooler ", ""))
    assert tidy.places == ("Wine cooler (fridge): wine cooler",)


@pytest.mark.parametrize(
    ("said", "day"),
    [
        ("", None),
        ("today", WED),
        ("tonight", WED),
        ("tomorrow", date(2026, 10, 22)),
        ("in the next 2 days", date(2026, 10, 23)),
        ("the next two days", date(2026, 10, 23)),
        ("in a couple of days", date(2026, 10, 23)),
        ("Thursday", date(2026, 10, 22)),
        ("by Friday", date(2026, 10, 23)),
        ("Wednesday", WED),
        ("next Wednesday", date(2026, 10, 28)),
        ("a week", date(2026, 10, 28)),
        ("3 weeks", date(2026, 11, 11)),
        ("2026-12-10", date(2026, 12, 10)),
    ],
)
def test_days_from_their_words(said: str, day: date | None) -> None:
    assert day_from(said, WED) == day


def test_a_day_it_cant_work_out_is_refused() -> None:
    with pytest.raises(ValueError, match="isn't a day"):
        day_from("whenever", WED)


def test_the_fridge_group_has_leftovers_and_meal_ideas_as_a_guest() -> None:
    known = available_modules()
    assert members(FRIDGE, known) == ["leftovers", "lg_fridge"]  # FX1: the fridge itself
    assert guests(FRIDGE, known) == ["meals"]
