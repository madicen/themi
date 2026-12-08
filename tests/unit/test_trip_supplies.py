"""VA4: how fast a supply goes, and whether it lasts; VA1/VA3: days and the template."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from themi_home.supplies import Supply, daily_use
from themi_home.trip_template import DEFAULT_TEMPLATE, parse_item, parse_template
from themi_home.trips import parse_time, trip_day

WED = date(2026, 10, 21)


def days(*values: float, start: date = WED) -> list[tuple[date, float]]:
    return [(start + timedelta(days=i), v) for i, v in enumerate(values)]


def test_a_level_going_down_is_its_median_drop_and_refills_are_left_out() -> None:
    per_day, n = daily_use(days(90, 80, 70, 100, 90, 80), counts_up=False)
    assert (per_day, n) == (10, 4)


def test_a_running_count_is_its_median_climb_and_a_reset_is_left_out() -> None:
    per_day, n = daily_use(days(100, 103, 106, 2, 5, 9), counts_up=True)
    assert (per_day, n) == (3, 4)


def test_a_missed_day_spreads_its_use_over_the_gap() -> None:
    readings = [(WED, 100.0), (WED + timedelta(days=2), 106.0)]
    assert daily_use(readings, counts_up=True) == (3, 2)


def test_one_reading_says_nothing() -> None:
    assert daily_use(days(50), counts_up=False) == (None, 0)


def test_lasting_wants_the_days_with_a_fifth_to_spare() -> None:
    sani = Supply("the CatGenie", "sani-solution", 30, "cleans", 3, True)
    assert sani.lasts(WED, WED + timedelta(days=7)) is True  # 8 days: 24, 28.8 with spare
    assert sani.lasts(WED, WED + timedelta(days=8)) is False  # 9 days: 32.4
    assert Supply("a feeder", "food", None, "%", None, False, "running low").lasts(WED, WED) is None


def test_the_words_say_the_day_it_runs_out_and_a_guess_as_a_guess() -> None:
    sani = Supply("the CatGenie", "sani-solution", 9, "cleans", 3, False)
    assert sani.words(WED) == (
        "The CatGenie: about 9 cleans left at 3 a day (a guess), so it would run out Saturday."
    )
    food = Supply("the cat feeder", "food", 60, "%", 10, True)
    assert food.words(WED) == (
        "The cat feeder: about 60% left at 10% a day, so it would run out Tuesday."
    )


@pytest.mark.parametrize(
    ("said", "day"),
    [
        ("the 24th", date(2026, 10, 24)),
        ("24", date(2026, 10, 24)),
        ("the 2nd", date(2026, 11, 2)),  # gone this month: next month
        ("Dec 10", date(2026, 12, 10)),
        ("10 December", date(2026, 12, 10)),
        ("december 13th", date(2026, 12, 13)),
        ("on the 13th of December", date(2026, 12, 13)),
        ("Saturday", date(2026, 10, 24)),
        ("tomorrow", date(2026, 10, 22)),
        ("2026-12-10", date(2026, 12, 10)),
        ("Jan 3", date(2027, 1, 3)),
    ],
)
def test_trip_days_in_their_words(said: str, day: date) -> None:
    assert trip_day(said, WED) == day


def test_a_day_that_isnt_one_says_so() -> None:
    with pytest.raises(ValueError):
        trip_day("Feb 30", WED)
    with pytest.raises(ValueError):
        trip_day("whenever", WED)


def test_times_in_their_words() -> None:
    assert [parse_time(t) for t in ("9", "9am", "2 pm", "14:30", "noon", "12 am")] == [
        parse_time("09:00"), parse_time("9:00"), parse_time("14:00"), parse_time("14:30"),
        parse_time("12:00"), parse_time("0:00"),
    ]  # fmt: skip
    with pytest.raises(ValueError):
        parse_time("25:00")


def test_the_starting_template_reads_and_a_bad_line_says_why() -> None:
    items = parse_template(DEFAULT_TEMPLATE)
    assert [i.key for i in items][:2] == [
        "fill-all-the-feeders",
        "change-the-sani-solution-cartridge",
    ]
    oven = next(i for i in items if i.who == "themi")
    assert oven.checked_by == ("oven", "fridge door") and oven.days_before == 0
    assert parse_item("Water the plants | Erin | 3 days before").days_before == 3
    with pytest.raises(ValueError, match="when is"):
        parse_item("Water the plants | either | someday")
    with pytest.raises(ValueError, match="can't check"):
        parse_item("Water the plants | either | day before | | the plants")
    with pytest.raises(ValueError, match="twice"):
        parse_template(["Lock up | either | leaving day", "Lock up! | either | day before"])
