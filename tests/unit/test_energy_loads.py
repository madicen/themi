"""EM5: load sources modules register, under a switch, capped together."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts import Member
from themi.energy.model import LOAD_SOURCES_CAP, EnergyModel, Load, prior
from themi.energy.windows import Projection

PACIFIC = ZoneInfo("America/Los_Angeles")


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 21, hour, minute, tzinfo=PACIFIC)


@pytest.fixture
def model(family: SeededFamily) -> EnergyModel:
    return EnergyModel(family.store)


def drive(member: Member, start: datetime, end: datetime) -> list[Load]:
    return [Load(at(14, 25), at(15), 6.0, "driving there")]


def test_a_load_takes_points_off_while_it_lasts(model: EnergyModel, family: SeededFamily) -> None:
    model.add_load_source("travel", drive, "calendar")
    clock.freeze(at(14, 30))
    assert model.capacity(family.erin) == pytest.approx(prior(14) - 6)
    clock.freeze(at(15, 5))
    assert model.capacity(family.erin) == pytest.approx(prior(15))
    projection = Projection(model, family.erin, at(14))
    assert projection.at(at(14, 30)) == pytest.approx(prior(14) - 6)


def test_loads_are_capped_together(model: EnergyModel, family: SeededFamily) -> None:
    def lots(member: Member, start: datetime, end: datetime) -> list[Load]:
        return [Load(at(9), at(18), 12.0), Load(at(9), at(18), 12.0)]

    model.add_load_source("lots", lots, "calendar")
    clock.freeze(at(11))
    assert model.capacity(family.erin) == pytest.approx(prior(11) - LOAD_SOURCES_CAP)


def test_the_switch_governs_it(model: EnergyModel, family: SeededFamily) -> None:
    model.add_load_source("travel", drive, "calendar")
    erin = family.store.update_settings(family.erin, family.erin.id, tracking={"calendar": False})
    clock.freeze(at(14, 30))
    assert model.capacity(erin) == pytest.approx(prior(14))


def test_an_input_nobody_declared_counts_as_off(model: EnergyModel, family: SeededFamily) -> None:
    model.add_load_source("meetings", drive, "work")  # no module declared "work"
    clock.freeze(at(14, 30))
    assert model.capacity(family.erin) == pytest.approx(prior(14))
    model.declare_input("work", "How full your work day is", "work")
    assert model.capacity(family.erin) == pytest.approx(prior(14) - 6)


def test_a_failing_source_is_left_out(model: EnergyModel, family: SeededFamily) -> None:
    def broken(member: Member, start: datetime, end: datetime) -> list[Load]:
        raise RuntimeError("no")

    model.add_load_source("broken", broken, "calendar")
    clock.freeze(at(14, 30))
    assert model.capacity(family.erin) == pytest.approx(prior(14))


def test_load_covers(model: EnergyModel) -> None:
    load = Load(at(14), at(15), 6.0)
    assert load.covers(at(14)) and not load.covers(at(15))
    assert not load.covers(at(14) - timedelta(seconds=1))
