"""EM2a: states (burnout, a break, sick, away) shape capacity and stop learning."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.fixtures.family import SeededFamily
from tests.unit.test_outbox import FakeSender
from themi import clock
from themi.channels.outbox import Outbox, Priority
from themi.channels.pda import PdaShield
from themi.core.services import NoEnergyReadYet
from themi.energy.model import (
    STATE_CAPS,
    EnergyModel,
    State,
    apply_states,
    hour_of_week,
    prior,
)
from themi.energy.outcomes import OutcomeTracker
from themi.energy.remarks import energy_remark
from themi.energy.windows import Projection

TZ = "America/Los_Angeles"
PACIFIC = ZoneInfo(TZ)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC)


@pytest.fixture
def model(family: SeededFamily) -> EnergyModel:
    return EnergyModel(family.store)


def test_burnout_caps_capacity_and_ending_it_restores_the_read(
    model: EnergyModel, family: SeededFamily
) -> None:
    clock.freeze(at(21, 11))
    before = model.capacity(family.erin)
    assert before > STATE_CAPS["burnout"]
    model.state(family.erin, "burnout", True)
    assert model.capacity(family.erin) == STATE_CAPS["burnout"]
    assert model.label(family.erin).startswith("resting (burnout mode")
    assert model.resting() == {family.erin.id}
    clock.advance(timedelta(minutes=5))
    model.state(family.erin, "burnout", False)
    assert model.capacity(family.erin) == pytest.approx(prior(11))
    assert model.resting() == set()


def test_sick_caps_a_little_higher_and_ends_by_itself(
    model: EnergyModel, family: SeededFamily
) -> None:
    clock.freeze(at(21, 11))
    model.state(family.erin, "sick", True, until=clock.now() + timedelta(days=3))
    assert model.capacity(family.erin) == STATE_CAPS["sick"]
    assert model.label(family.erin).startswith("under the weather")
    clock.freeze(at(24, 11, 1))
    assert model.capacity(family.erin) == pytest.approx(prior(11))


def test_a_break_holds_the_read_from_when_it_began(
    model: EnergyModel, family: SeededFamily
) -> None:
    clock.freeze(at(21, 11))  # 65 at 11 am
    model.state(family.erin, "break", True, until=clock.now() + timedelta(hours=2))
    clock.freeze(at(21, 12, 30))  # the curve dips after noon, the held read doesn't
    assert model.capacity(family.erin) == pytest.approx(prior(11))
    assert model.label(family.erin) == "on a break"


def test_away_changes_nothing_here(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    model.state(family.erin, "away", True)
    assert model.capacity(family.erin) == pytest.approx(prior(11))


def test_states_follow_the_energy_notes_switch(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    model.state(family.erin, "burnout", True)
    erin = family.store.update_settings(family.erin, family.erin.id, tracking={"text_notes": False})
    assert model.capacity(erin) == pytest.approx(prior(11))
    assert not model.label(erin).startswith("resting")


def test_starting_a_state_twice_keeps_one(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 11))
    model.state(family.erin, "sick", True, until=clock.now() + timedelta(days=3))
    model.state(family.erin, "sick", True, until=clock.now() + timedelta(days=4))
    assert family.db.scalar("SELECT COUNT(*) FROM energy_states") == 1


def test_an_unknown_state_is_refused(model: EnergyModel, family: SeededFamily) -> None:
    with pytest.raises(ValueError):
        model.state(family.erin, "grumpy", True)


def test_projections_honour_states(model: EnergyModel, family: SeededFamily) -> None:
    clock.freeze(at(21, 9))
    model.state(family.erin, "burnout", True)
    projection = Projection(model, family.erin, clock.now())
    assert projection.at(at(21, 11)) == STATE_CAPS["burnout"]


async def test_an_outcome_in_a_state_teaches_nothing(
    model: EnergyModel, family: SeededFamily
) -> None:
    clock.freeze(at(21, 11))
    tracker = OutcomeTracker(family.store)
    outbox = Outbox(family.store, FakeSender(), PdaShield(None))
    outbox.sent_listeners.append(tracker.on_sent)
    model.state(family.erin, "burnout", True)
    await outbox.send(family.erin, "Bins?", priority=Priority.NORMAL, kind="task")
    clock.advance(timedelta(hours=9))
    assert tracker.expire() == 1
    hour = hour_of_week(at(21, 11), TZ)
    cell = family.db.one(
        "SELECT * FROM energy_baseline WHERE member_id = ? AND hour_of_week = ?",
        (family.erin.id, hour),
    )
    assert cell is None


def test_the_matcher_reads_burnout_from_the_state(model: EnergyModel, family: SeededFamily) -> None:
    from themi.energy.matching import Matcher

    clock.freeze(at(21, 11))
    model.state(family.erin, "burnout", True)
    assignment = Matcher(family.store, model).roomiest("physical", 1)
    assert assignment.assignee.id == family.husband.id


@given(
    value=st.floats(0, 100),
    kinds=st.lists(st.sampled_from(["burnout", "break", "sick", "away"]), max_size=4),
    held=st.one_of(st.none(), st.floats(0, 100)),
)
def test_states_keep_capacity_in_bounds(value: float, kinds: list[str], held: float | None) -> None:
    moment = at(21, 11)
    states = [State(k, moment - timedelta(hours=1), None) for k in kinds]
    assert 0 <= apply_states(value, states, moment, held) <= 100


@pytest.mark.parametrize(
    ("text", "source"),
    [
        ("I'm sick today", "sick"),
        ("ugh, I've got a cold", "sick"),
        ("I'm feeling under the weather", "sick"),
        ("I'm feeling much better", "better"),
    ],
)
def test_unwell_remarks(text: str, source: str) -> None:
    remark = energy_remark(text)
    assert remark is not None and remark.source == source


@pytest.mark.parametrize("text", ["the dog is sick", "I feel better about the plan", "sick of it"])
def test_not_unwell(text: str) -> None:
    remark = energy_remark(text)
    assert remark is None or remark.source not in ("sick", "better")


def test_without_the_model_a_state_does_nothing(family: SeededFamily) -> None:
    NoEnergyReadYet().state(family.erin, "burnout", True)  # a module works without the model


def test_how_they_might_feel_sometime_isnt_how_they_feel() -> None:
    """EV3: "keep the water check-in even when I'm burnt out" was kept as a hard day."""
    for text in (
        "Keep the water check-in even when I'm burnt out",
        "If I'm sick, hold the chores",
        "Whenever I'm exhausted, send less",
    ):
        assert energy_remark(text) is None, text
    both = energy_remark("When I'm exhausted send less. Today I'm drained")
    assert both is not None and both.words == "I'm drained"
