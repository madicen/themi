"""SN1: Santa's route, worked out from the time alone (`themi_home.santa_route`)."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from themi_home.santa_route import (
    OURS,
    POLE,
    STOPS,
    Visit,
    Word,
    along,
    miles_apart,
    route,
    way,
    where,
)

PACIFIC = ZoneInfo("America/Los_Angeles")
COAST = (37.7, -122.4)
ARRIVAL = time(23, 45)


def night(at: time = ARRIVAL, home: tuple[float, float] | None = COAST) -> tuple[Visit, ...]:
    return route(2026, home, at, PACIFIC)


def local(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PACIFIC)


def words(now: datetime, word: Word | None = None, at: time = ARRIVAL) -> str:
    found = way(night(at), word or Word(), now)
    return where(found, now).words


def test_each_stop_is_at_its_own_midnight_as_the_25th_begins() -> None:
    zones = {s.name: ZoneInfo(s.zone) for s in STOPS}
    for visit in night():
        if visit.name in zones:
            there = visit.at.astimezone(zones[visit.name])
            assert (there.month, there.day, there.hour) == (12, 25, 0), visit.name
            assert there.minute in (0, 20, 40), visit.name


def test_stops_that_share_a_midnight_are_20_minutes_apart_east_to_west() -> None:
    at = {v.name: v.at for v in night()}
    assert at["Reykjavík"] - at["London"] == timedelta(minutes=20)


def test_he_never_goes_back_east() -> None:
    """Kiritimati is past the date line: its longitude is just east of Honolulu's."""
    found = night(home=None)
    around = [(180 - v.lon) % 360 for v in found if v.name not in (POLE, OURS, "Kiritimati")]
    assert around == sorted(around)
    assert found[1].name == "Kiritimati"
    assert found[-2].name == "Honolulu"


@pytest.mark.parametrize(
    ("zone", "home", "left_out"),
    [
        ("America/Los_Angeles", (37.7, -122.4), set()),
        ("America/New_York", (42.4, -71.1), {"New York"}),
        ("Europe/London", (53.5, -2.2), {"London", "Reykjavík"}),
        ("Australia/Sydney", (-37.8, 145.0), {"Sydney"}),
    ],
)
def test_home_goes_in_at_its_time_and_its_own_zones_stops_are_left_out(
    zone: str, home: tuple[float, float], left_out: set[str]
) -> None:
    tz = ZoneInfo(zone)
    found = route(2026, home, ARRIVAL, tz)
    assert [v.at for v in found] == sorted(v.at for v in found)
    ours = next(v for v in found if v.home)
    assert ours.at.astimezone(tz) == datetime(2026, 12, 24, 23, 45, tzinfo=tz)
    names = {v.name for v in found}
    assert not names & left_out
    # with a home on the hour, the next zone's stops are an hour off, so nothing else goes
    assert {s.name for s in STOPS} - names == left_out


def test_a_stop_within_half_an_hour_of_his_arrival_is_left_out() -> None:
    names = [v.name for v in night(time(20, 0))]
    assert "Halifax" not in names  # its midnight is 8 pm Pacific
    assert "St. John's" not in names  # 7:30
    assert names[names.index(OURS) + 1] == "New York"


def test_an_arrival_after_midnight_is_on_the_25th() -> None:
    ours = next(v for v in night(time(1, 30)) if v.home)
    assert ours.at == local(25, 1, 30)
    assert "Honolulu" not in [v.name for v in night(time(1, 30))]  # 2 am Pacific


def test_with_no_home_saved_there_is_a_time_and_no_distance() -> None:
    found = way(night(home=None), Word(), local(24, 18))
    here = where(found, local(24, 18))
    assert here.words == "In Nuuk"
    assert here.miles is None
    assert found.visits[found.home].at == local(24, 23, 45)


def test_where_he_is_through_the_night() -> None:
    assert words(local(24, 0, 30)) == f"At {POLE}"
    assert words(local(24, 1, 30)) == f"Between {POLE} and Kiritimati"
    assert words(local(24, 18, 5)) == "In Nuuk"
    assert words(local(24, 19)) == "Between Nuuk and St. John's"
    assert words(local(24, 23, 50)) == f"At {OURS}"
    assert words(local(25, 1)) == f"Between {OURS} and Honolulu"
    assert words(local(25, 9)) == f"At {POLE}"


def test_the_distance_is_from_home_to_the_nearest_50_miles() -> None:
    now = local(24, 21, 5)  # New York
    here = where(way(night(), Word(), now), now)
    assert here.miles is not None and here.miles % 50 == 0
    assert 2500 <= here.miles <= 2600
    assert miles_apart((0, 0), (0, 0)) == 0


def test_halfway_is_on_the_great_circle() -> None:
    lat, lon = along((40.7, -74.0), (51.5, -0.1), 0.5)
    assert 52 < lat < 53  # north of both
    assert -42 < lon < -40


# ----- the grown-ups' word (SN3) ----------------------------------------------------------


def test_waiting_he_circles_from_his_arrival_until_he_is_sent_on() -> None:
    waits = Word(waits=True)
    assert words(local(24, 23, 30), waits) == f"Between Denver and {OURS}"
    assert words(local(24, 23, 45), waits) == "Circling Denver"
    assert words(local(25, 6), waits) == "Circling Denver"
    sent = Word(waits=True, sent_at=local(25, 0, 10))
    assert words(local(25, 0, 20), sent) == f"Between Denver and {OURS}"
    assert words(local(25, 0, 30), sent) == f"At {OURS}"
    # until someone says he's been, he's here
    assert words(local(25, 3), sent) == f"At {OURS}"


def test_sent_on_late_the_later_stops_move_by_as_much() -> None:
    word = Word(waits=True, sent_at=local(25, 0, 25), been_at=local(25, 1))
    found = way(night(), word, local(25, 1, 5))
    assert found.been == local(25, 0, 45)
    assert found.waited
    at = {v.name: v.at for v in found.visits}
    assert at["Honolulu"] == local(25, 3)


def test_held_before_he_is_due_he_circles_from_then() -> None:
    held = Word(held_at=local(24, 22, 30))
    assert words(local(24, 22, 40), held) == "Between Chicago and Denver"
    assert words(local(24, 23, 30), held) == "Circling Denver"
    # sent on in good time, he comes when he was due
    sent = Word(held_at=local(24, 22, 30), sent_at=local(24, 23, 5))
    found = way(night(), sent, local(24, 23, 50))
    assert found.been == local(24, 23, 45)


def test_told_yes_early_he_still_comes_at_his_time() -> None:
    word = Word(waits=True, sent_at=local(24, 21))
    assert words(local(24, 22, 5), word) == "In Chicago"
    assert words(local(24, 23, 46), word) == f"At {OURS}"
    assert not way(night(), word, local(24, 23, 46)).waited


@pytest.mark.parametrize("been", [local(24, 21, 30), local(24, 23, 50), local(25, 6, 40)])
def test_been_without_being_sent_on_is_when_they_said(been: datetime) -> None:
    found = way(night(), Word(waits=True, been_at=been), been + timedelta(minutes=1))
    assert found.been == been
    assert [v.at for v in found.visits] == sorted(v.at for v in found.visits)


def test_not_waiting_he_has_been_by_the_clock() -> None:
    assert way(night(), Word(), local(24, 23, 44)).been is None
    assert way(night(), Word(), local(24, 23, 45)).been == local(24, 23, 45)


def test_the_times_are_right_across_a_whole_night_for_every_minute() -> None:
    """He's always somewhere, and never jumps far in a minute when nobody has said anything."""
    found = way(night(), Word(), local(24, 0))
    now = datetime(2026, 12, 24, 8, tzinfo=UTC)
    last = where(found, now)
    while now < datetime(2026, 12, 25, 14, tzinfo=UTC):
        now += timedelta(minutes=1)
        here = where(found, now)
        assert miles_apart((last.lat, last.lon), (here.lat, here.lon)) <= 250
        last = here
