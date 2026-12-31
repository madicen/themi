"""NY1: whose midnight a moment is, the evening's drops, and where the ball is."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from themi_home.new_year_drop import (
    CHILDREN,
    CITIES,
    MIDNIGHT,
    Drop,
    Plan,
    Word,
    drops,
    midnight,
    midnights,
    night_line,
    state,
    whose,
)

PACIFIC = ZoneInfo("America/Los_Angeles")
EASTERN = ZoneInfo("America/New_York")
LONDON = ZoneInfo("Europe/London")
SYDNEY = ZoneInfo("Australia/Sydney")
MINUTE = timedelta(minutes=1)


def on_eve(hour: int, minute: int = 0, second: int = 0, tz: ZoneInfo = PACIFIC) -> datetime:
    return datetime(2026, 12, 31, hour, minute, second, tzinfo=tz)


def children(plan: Plan, tz: ZoneInfo = PACIFIC, word: Word | None = None) -> Drop:
    [drop] = [d for d in drops(2026, plan, tz, word) if d.kind == CHILDREN]
    return drop


@pytest.mark.parametrize("city", CITIES, ids=lambda c: c.name)
def test_each_citys_midnight(city: object) -> None:
    zone = ZoneInfo(getattr(city, "zone"))  # noqa: B009
    there = midnight(2026, zone).astimezone(zone)
    assert (there.date(), there.time()) == (date(2027, 1, 1), time(0))


def test_the_cities_go_round_the_world_and_a_shared_midnight_has_one_name() -> None:
    found = midnights(2026)
    assert found[0][1].name == "Kiritimati" and found[-1][1].name == "Honolulu"
    assert len({at for at, _ in found}) == len(found)
    names = {c.name for _, c in found}
    assert "Rio de Janeiro" in names and "Buenos Aires" not in names


@pytest.mark.parametrize(
    ("tz", "at", "city"),
    [
        (PACIFIC, (18, 0), "Nuuk"),
        (PACIFIC, (19, 0), "Rio de Janeiro"),
        (PACIFIC, (19, 30), "St. John's"),
        (PACIFIC, (20, 0), "San Juan"),
        (PACIFIC, (21, 0), "New York"),
        (PACIFIC, (19, 15), None),
        (EASTERN, (19, 0), "London"),
        (EASTERN, (22, 0), "Rio de Janeiro"),
        (LONDON, (20, 0), "Dubai"),
        (LONDON, (23, 0), "Paris"),
        (SYDNEY, (22, 0), "Auckland"),
        (SYDNEY, (21, 0), "Kiritimati"),
    ],
)
def test_whose_midnight(tz: ZoneInfo, at: tuple[int, int], city: str | None) -> None:
    found = whose(on_eve(*at, tz=tz), 2026, tz)
    assert (found.name if found else None) == city
    within = whose(on_eve(*at, 59, tz=tz), 2026, tz)  # that minute, and not the next
    assert within == found
    if found:
        assert whose(on_eve(*at, tz=tz) + MINUTE, 2026, tz) is None


def test_a_city_that_has_our_midnight_is_never_named() -> None:
    assert whose(datetime(2027, 1, 1, 0, 0, tzinfo=PACIFIC), 2026, PACIFIC) is None
    tijuana = ZoneInfo("America/Tijuana")
    assert whose(datetime(2027, 1, 1, 0, 0, tzinfo=tijuana), 2026, tijuana) is None


def test_the_evenings_drops() -> None:
    both = drops(2026, Plan(), PACIFIC)
    assert [d.kind for d in both] == [CHILDREN, MIDNIGHT]
    assert both[0].at == on_eve(19) and both[1].at == datetime(2027, 1, 1, tzinfo=PACIFIC)
    assert both[0].show == 5 * MINUTE and both[1].show == 2 * MINUTE
    assert [d.kind for d in drops(2026, Plan(midnight=False), PACIFIC)] == [CHILDREN]
    assert [d.kind for d in drops(2026, Plan(early=False), PACIFIC)] == [MIDNIGHT]
    assert drops(2026, Plan(early=False, midnight=False), PACIFIC) == ()


def test_at_either_end_of_the_day() -> None:
    small_hours = children(Plan(at=time(0, 5)))
    assert small_hours.at == on_eve(0, 5) and small_hours.city(on_eve(0)) is None
    # Midnight's isn't dropped on top of one that's still being celebrated
    late = drops(2026, Plan(at=time(23, 59)), PACIFIC)
    assert [(d.kind, d.at) for d in late] == [(CHILDREN, on_eve(23, 59))]
    assert len(drops(2026, Plan(at=time(23, 50)), PACIFIC)) == 2


def test_where_the_ball_is_on_each_side_of_every_edge() -> None:
    drop = children(Plan(fall=2 * MINUTE))
    second = timedelta(seconds=1)
    for moment, phase, fallen in [
        (on_eve(0), "before", 0),
        (on_eve(18, 58) - second, "before", 0),
        (on_eve(18, 58), "falling", 0),
        (on_eve(18, 59), "falling", 0.5),
        (on_eve(19) - second, "falling", 119 / 120),
        (on_eve(19), "landed", 1),
        (on_eve(19, 5) - second, "landed", 1),
        (on_eve(19, 5), "over", 1),
    ]:
        here = state(drop, moment)
        assert (here.phase, here.fallen) == (phase, pytest.approx(fallen)), moment
        assert here.left == drop.at - moment


def test_waiting_for_a_word() -> None:
    waits = Plan(waits=True)
    drop = children(waits)
    assert state(drop, on_eve(18, 58, 59)).phase == "before"
    here = state(drop, on_eve(18, 59, 30))
    assert (here.phase, here.left, here.fallen) == ("waiting", MINUTE, 0)
    assert drop.city(on_eve(18, 59, 30)) is not None  # sent now, it lands in Rio's minute
    assert drop.city(on_eve(19, 0, 5)) is None
    assert state(drop, on_eve(19, 58, 59)).phase == "waiting"
    assert state(drop, on_eve(19, 59)).phase == "gone"

    sent = children(waits, word=Word(lands=on_eve(19, 20, 7)))
    assert sent.sent and state(sent, on_eve(19, 19, 37)).fallen == pytest.approx(0.5)
    held = children(waits, word=Word(held=on_eve(19, 10)))
    assert held.at == on_eve(19, 10) and held.waits
    assert [d.kind for d in drops(2026, waits, PACIFIC, Word(off=True))] == [MIDNIGHT]


def test_one_nobody_sends_makes_way_for_midnights() -> None:
    late = Plan(at=time(23, 30), waits=True)
    drop = children(late)
    assert drop.lets_go == on_eve(23, 58)
    assert len(drops(2026, late, PACIFIC)) == 2
    assert [d.kind for d in drops(2026, Plan(at=time(23, 59), waits=True), PACIFIC)] == [MIDNIGHT]
    alone = children(Plan(at=time(23, 30), waits=True, midnight=False))
    assert alone.lets_go == on_eve(23, 59)  # sent any later, it would land tomorrow


def test_the_clocks_changing_makes_no_difference() -> None:
    lord_howe = ZoneInfo("Australia/Lord_Howe")
    drop = children(Plan(), lord_howe)
    assert drop.at.astimezone(UTC) == on_eve(19, tz=lord_howe).astimezone(UTC)


# ----- NY6: the night screen's line -----------------------------------------------------


@pytest.mark.parametrize(
    ("zone", "at", "says"),
    [
        ("America/Los_Angeles", (31, 23, 10), "It's 2027 in Denver. We're next."),
        ("America/Los_Angeles", (31, 21, 30), "It's 2027 in New York. Chicago's next."),
        ("America/New_York", (31, 23, 30), "We're next."),
        ("Europe/London", (31, 23, 30), "We're next."),
        ("Australia/Sydney", (31, 23, 30), "We're next."),
        ("Pacific/Honolulu", (31, 23, 30), "We're next."),
    ],
)
def test_the_nights_line(zone: str, at: tuple[int, int, int], says: str) -> None:
    home = ZoneInfo(zone)
    line = night_line(2026, home, datetime(2026, 12, *at, tzinfo=home))
    assert line.says.endswith(says)
    names = [stop.name for stop in line.stops]
    assert names.count("Us") == 1 and len(set(names)) == len(names)
    assert [stop.at for stop in line.stops] == sorted(stop.at for stop in line.stops)
    assert line.stops[0].at == 0 and line.stops[-1].at == 100 and 0 <= line.dot <= 100
    # the dot's past the last that's there and before the next
    gone = [stop.at for stop in line.stops if stop.gone]
    ahead = [stop.at for stop in line.stops if not stop.gone]
    assert max(gone, default=0) <= line.dot <= min(ahead)


@pytest.mark.parametrize("zone", ["America/Los_Angeles", "Europe/London", "Pacific/Honolulu"])
def test_the_line_once_its_here(zone: str) -> None:
    home = ZoneInfo(zone)
    line = night_line(2026, home, datetime(2027, 1, 1, 0, 30, tzinfo=home))
    assert line.says == "It's 2027 here."
    assert next(stop for stop in line.stops if stop.name == "Us").gone
