"""KM3: the Children group, a child's stage (a guardian's choice, never a birthday) and what
she may do on her own."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from tests.fixtures.family import adults
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import InvalidValue, PermissionDenied, Role
from themi.config import available_modules
from themi.core import keys
from themi.modules.groups import members
from themi_home.children import Children, ChildrenSettings
from themi_home.groups import CHILDREN

BORN = date(2026, 8, 14)


def everything_loaded(scenario: Scenario) -> Children:
    """The service as it will be once the stage modules exist (KB1 adds the Baby one)."""
    return Children(scenario.app.services, lambda name: True)


def add_allie(scenario: Scenario):
    erin = scenario.member("Erin")
    return scenario.app.store.create_child(
        erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(scenario.app.store)
    )


def test_the_children_group_and_module() -> None:
    assert "children" in members(CHILDREN, available_modules())


async def test_the_module_is_loaded_with_its_service(scenario: Scenario) -> None:
    assert scenario.app.services.maybe(keys.children) is not None
    assert scenario.app.store.household(ChildrenSettings).sibling_sees_column


async def test_a_stage_is_offered_and_a_guardian_turns_it_on(scenario: Scenario) -> None:
    clock.freeze(datetime(2026, 12, 13, 18, 0, tzinfo=UTC))
    children = everything_loaded(scenario)
    allie = add_allie(scenario)
    erin = scenario.member("Erin")
    assert children.stage(allie.id) is None
    baby, little = (
        children.offered(allie, date(2026, 12, 13)),
        children.offered(allie, date(2027, 8, 14)),
    )
    assert baby is not None and baby.id == "baby"
    assert little is not None and little.id == "little"
    grandma = scenario.app.store.create_member(erin, "Grandma", Role.MEMBER)
    with pytest.raises(PermissionDenied):
        children.turn_on(grandma, allie.id, "baby")
    children.turn_on(erin, allie.id, "baby")
    assert children.in_stage(allie.id, "baby") and children.in_stage_now("baby") == [allie]
    assert children.offered(allie, date(2026, 12, 13)) is None
    clock.freeze(datetime(2027, 8, 20, 18, 0, tzinfo=UTC))
    children.turn_on(erin, allie.id, "little")  # one stage at a time: Baby ends
    history = children.stage_history(allie.id)
    assert [(h.stage.id, h.turned_off_at is None) for h in history] == [
        ("baby", False),
        ("little", True),
    ]


async def test_a_stage_whose_module_is_off_is_neither_offered_nor_turned_on(
    scenario: Scenario,
) -> None:
    children = Children(scenario.app.services, lambda name: name != "children_baby")
    allie = add_allie(scenario)
    assert children.offered(allie, date(2026, 12, 13)) is None
    with pytest.raises(InvalidValue, match="Baby module isn't turned on"):
        children.turn_on(scenario.member("Erin"), allie.id, "baby")


async def test_grants_are_given_listed_and_taken_back(scenario: Scenario) -> None:
    children = everything_loaded(scenario)
    allie = add_allie(scenario)
    erin = scenario.member("Erin")
    assert children.grants(allie.id) == []
    grant = children.give(erin, allie.id, "wall_column")
    assert (grant.given_by, grant.words) == (erin.id, "See her own column on the wall")
    assert children.has_grant(allie.id, "wall_column")
    with pytest.raises(InvalidValue):
        children.give(erin, allie.id, "points")
    children.take_back(erin, allie.id, "wall_column")
    assert children.grants(allie.id) == []
    (old,) = children.grant_history(allie.id)
    assert old.taken_back_by == erin.id and not old.live
