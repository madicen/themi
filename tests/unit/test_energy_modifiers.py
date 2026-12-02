"""EM6: learned modifiers, from a person's own residuals, only once they've earned a say."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts import Member
from themi.energy.model import EnergyModel, band_for, prior
from themi.energy.modifiers import CAP, MIN_DAYS, TOTAL_CAP

PACIFIC = ZoneInfo("America/Los_Angeles")


def at(day: int, hour: int = 18) -> datetime:
    return datetime(2026, 10, day, hour, tzinfo=PACIFIC)


@pytest.fixture
def model(family: SeededFamily) -> EnergyModel:
    return EnergyModel(family.store)


def always(member: Member, day: date) -> bool:
    return True


def teach(model: EnergyModel, member: Member, days: int, residual: float) -> None:
    for n in range(days):
        model.modifiers.observe(member.id, at(1 + n), residual)


def test_nothing_until_it_has_ten_days(model: EnergyModel, family: SeededFamily) -> None:
    model.add_condition("gray_stretch", always, None)
    teach(model, family.erin, MIN_DAYS - 1, -20)
    clock.freeze(at(21, 11))
    assert model.capacity(family.erin) == pytest.approx(prior(11))
    teach(model, family.erin, 1, -20)  # the tenth day
    assert model.capacity(family.erin) == pytest.approx(prior(11) - CAP)  # capped


def test_a_small_mean_says_nothing(model: EnergyModel, family: SeededFamily) -> None:
    model.add_condition("hot_day", always, None)
    teach(model, family.erin, 12, -3)
    clock.freeze(at(21, 11))
    assert model.capacity(family.erin) == pytest.approx(prior(11))


def test_together_they_are_capped(model: EnergyModel, family: SeededFamily) -> None:
    for name in ("gray_stretch", "hot_day", "early_dark"):
        model.add_condition(name, always, None)
    teach(model, family.erin, 12, -20)
    clock.freeze(at(21, 11))
    assert model.capacity(family.erin) == pytest.approx(prior(11) - TOTAL_CAP)


def test_only_on_days_the_condition_holds(model: EnergyModel, family: SeededFamily) -> None:
    model.add_condition("hot_day", lambda m, d: d.day % 2 == 0, None)
    teach(model, family.erin, 30, -20)  # learned on the even days
    clock.freeze(at(21, 11))  # an odd day
    assert model.capacity(family.erin) == pytest.approx(prior(11))
    clock.freeze(at(22, 11))
    assert model.capacity(family.erin) == pytest.approx(prior(11) - CAP)


def test_a_switched_condition(model: EnergyModel, family: SeededFamily) -> None:
    model.declare_input("rest_hints", "times", "rest hints")
    model.add_condition("late_night", always, "rest_hints")
    teach(model, family.erin, 12, -20)
    erin = family.store.update_settings(family.erin, family.erin.id, tracking={"rest_hints": False})
    clock.freeze(at(21, 11))
    assert model.capacity(erin) == pytest.approx(prior(11))


def test_a_failing_condition_is_left_out(model: EnergyModel, family: SeededFamily) -> None:
    def broken(member: Member, day: date) -> bool:
        raise RuntimeError("no forecast")

    model.add_condition("gray_stretch", broken, None)
    assert model.modifiers.active(family.erin, date(2026, 10, 21)) == []


def test_bands() -> None:
    assert [band_for(c) for c in (10, 40, 55, 70, 90)] == ["low", "low", "steady", "some", "good"]


def test_late_night(family: SeededFamily) -> None:
    from themi.energy.conditions import late_night

    held = late_night(family.store, "America/Los_Angeles")
    day = date(2026, 10, 22)
    for stamp in (datetime(2026, 10, 22, 1, 10, tzinfo=PACIFIC),
                  datetime(2026, 10, 22, 6, 45, tzinfo=PACIFIC)):  # fmt: skip
        family.db.execute(
            "INSERT INTO message_log (member_id, direction, text, created_at) "
            "VALUES (?, 'in', 'hi', ?)",
            (family.erin.id, (stamp).astimezone(ZoneInfo("UTC")).isoformat()),
        )
    assert held(family.erin, day)
    assert not held(family.erin, day + timedelta(days=1))
    assert not held(family.husband, day)
