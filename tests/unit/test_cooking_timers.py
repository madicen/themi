"""RC3c: the times a step names."""

from __future__ import annotations

import pytest

from tests.fixtures.chocolate_cake import CHOCOLATE
from tests.fixtures.cookbook import document
from themi_home import cookbook as book
from themi_home.cooking_timers import ASKS_LEFT, LEFT, Found, durations, unchecked


def test_a_plain_time() -> None:
    assert durations("Cook for 10 minutes, stirring often") == [Found(10, "10 min")]


def test_a_range_offers_its_low_end() -> None:
    assert durations("Cook for 1-2 minutes, or until dry.") == [Found(1, "1 min (1-2)")]
    assert durations("about 2 to 3 minutes") == [Found(2, "2 min (2-3)")]


def test_two_times_in_one_step() -> None:
    step = (
        "Cook on the first side until bubbles form, about 2 to 3 minutes. Flip and cook "
        "until browned, about 1 to 2 minutes more."
    )
    assert durations(step) == [Found(2, "2 min (2-3)"), Found(1, "1 min (1-2)")]


def test_hours_and_long_waits() -> None:
    assert durations("Roast for 1 hour.") == [Found(60, "1 hr")]
    assert durations("Freeze for 24 hours.") == [Found(1440, "24 hrs", reminder=True)]
    assert durations("Soak overnight.") == [Found(0, "overnight", reminder=True)]
    assert durations("Bake for at least four hours.") == []  # words, not digits: no timer


def test_every_fixture_step() -> None:
    found = {
        step.text[:30]: durations(step.text)
        for recipe in book.parse(document()).recipes
        for step in recipe.steps
        if durations(step.text)
    }
    assert found["Transfer the sauce to a medium"] == [Found(10, "10 min")]
    assert found["Secure the lid, close the pres"] == [Found(35, "35 min")]
    assert found["Freeze for 24"[:0] or "Process until smooth and freez"] == [
        Found(1440, "24 hrs", reminder=True)
    ]
    assert all(len(v) <= 2 for v in found.values())


# ----- F101h: the Pi's Chocolate Cake, step 4 ----------------------------------------------


def test_bug_348_when_to_start_checking_goes_with_the_baking() -> None:
    assert durations(CHOCOLATE[1][3][0]) == [
        Found(33, "33 min (33-37, check at 30)"),
        Found(15, "15 min"),
    ]


@pytest.mark.parametrize(
    ("step", "said"),
    [
        ("Simmer 10 minutes, check after 5", ["10 min (check at 5)"]),
        ("Bake 35 minutes. Start checking at 30 minutes.", ["35 min (check at 30)"]),
        ("Roast for 1 hour, checking after 50 minutes.", ["1 hr (check at 50 min)"]),
        ("Bake for 30 minutes, and check at 35 minutes.", ["30 min"]),  # no sooner: nothing new
        ("Bake 20 minutes and check that it is at 165 degrees.", ["20 min"]),
        ("Simmer 40 minutes, and check every 10 minutes.", ["40 min", "10 min"]),
        ("Check after 10 minutes.", ["10 min"]),  # no cooking time before it: one of its own
        ("Rest 5 minutes. Stir well and cover it, then check after 3 minutes.", ["5 min", "3 min"]),
        ("Boil 5 minutes, rest 10 minutes, fry 3 minutes.", ["5 min", "10 min", "3 min"]),
    ],
)
def test_the_times_of_a_step(step: str, said: list[str]) -> None:
    assert [f.said for f in durations(step)] == said


def test_a_button_without_when_to_check_is_as_it_was() -> None:
    for said in ("33 min (33-37, check at 30)", "33 min (33-37)"):
        assert unchecked(said) == "33 min (33-37)"
    assert unchecked("10 min (check at 5)") == "10 min"
    assert unchecked("1 hr (check at 50 min)") == "1 hr"


@pytest.mark.parametrize(
    ("said", "about"),
    [
        ("how much longer on the timer", "the timer"),  # bug #352
        ("how much longer", None),
        ("how long left", None),
        ("how long is left on the timer", "the timer"),
        ("how long left on the cake", "the cake"),
        ("how much time is left on it", "it"),
        ("how much time left", None),
        ("time left", None),
        ("how long to go", None),
        ("how much longer until the cake is done", "the cake"),
        ("when does the timer go off", "the timer"),
        ("when will the cake be done", "the cake"),
    ],
)
def test_the_everyday_ways_to_ask_what_is_left(said: str, about: str | None) -> None:
    match = LEFT.match(said)
    assert match is not None and ASKS_LEFT.search(said)
    assert (match.group("on") or match.group("when")) == about


@pytest.mark.parametrize(
    "said", ["how long do i roast carrots for", "how long is the drive", "time for bed", "when"]
)
def test_other_questions_arent_about_a_timer(said: str) -> None:
    match = LEFT.match(said)
    assert match is None or not ASKS_LEFT.search(said) or match.group("on")
