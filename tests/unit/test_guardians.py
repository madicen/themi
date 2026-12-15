"""KM2: the adults who act for a child, and changes that wait for every guardian's yes."""

from datetime import date, datetime

import pytest

from tests.fixtures.family import SeededFamily
from themi.accounts import SYSTEM, InvalidValue, PermissionDenied, Role

BORN = date(2026, 8, 14)


def test_both_adults_are_guardians_by_default(frozen_clock: datetime, family: SeededFamily) -> None:
    store = family.store
    allie = store.create_child(family.erin, "Alex", BORN, nickname="Allie", pronouns="she")
    assert [g.name for g in store.guardians(allie.id)] == ["Erin", "Husband"]
    assert store.children_of(family.husband.id) == [allie]
    assert store.can_act_for(family.husband.id, allie.id)
    grandma = store.create_member(family.erin, "Grandma", Role.MEMBER)
    assert not store.can_act_for(grandma.id, allie.id)
    store.add_guardian(family.erin, allie.id, grandma.id)
    assert store.can_act_for(grandma.id, allie.id)
    with pytest.raises(PermissionDenied):
        store.add_guardian(family.husband, allie.id, grandma.id)


def test_removing_a_child_waits_for_every_guardian(
    frozen_clock: datetime, family: SeededFamily
) -> None:
    store = family.store
    allie = store.create_child(family.erin, "Alex", BORN, nickname="Allie", pronouns="she")
    with pytest.raises(InvalidValue, match="every guardian"):
        store.delete_member(family.erin, allie.id)
    waiting = store.ask_child_change(family.erin, allie.id, "remove_child")
    assert waiting is not None and waiting.said_yes == (family.erin.id,)
    assert store.list_children() == [allie]
    assert store.say_yes(family.husband, waiting.id) is None
    assert store.list_children() == []


def test_only_a_guardian_asks_and_no_can_end_it(
    frozen_clock: datetime, family: SeededFamily
) -> None:
    store = family.store
    allie = store.create_child(family.erin, "Alex", BORN)
    grandma = store.create_member(SYSTEM, "Grandma", Role.MEMBER)
    with pytest.raises(PermissionDenied):
        store.ask_child_change(grandma, allie.id, "remove_child")
    waiting = store.ask_child_change(family.erin, allie.id, "remove_child")
    assert waiting is not None
    store.cancel_child_change(family.husband, waiting.id)
    assert store.child_changes(allie.id) == [] and store.list_children() == [allie]


def test_a_child_always_keeps_a_guardian(frozen_clock: datetime, family: SeededFamily) -> None:
    store = family.store
    allie = store.create_child(family.erin, "Alex", BORN, nickname="Allie", pronouns="she")
    waiting = store.ask_child_change(family.erin, allie.id, "remove_guardian", family.husband.id)
    assert waiting is not None
    assert store.say_yes(family.husband, waiting.id) is None
    assert [g.name for g in store.guardians(allie.id)] == ["Erin"]
    with pytest.raises(InvalidValue, match="at least one guardian"):
        store.ask_child_change(family.erin, allie.id, "remove_guardian", family.erin.id)
    store.set_role(family.erin, family.husband.id, Role.ADMIN)
    with pytest.raises(InvalidValue, match="Allie's only guardian"):
        store.delete_member(store.get_member(family.husband.id), family.erin.id)
