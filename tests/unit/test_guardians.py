"""KM2: the adults who act for a child, and changes that wait for every guardian's yes."""

import re
from datetime import date, datetime, timedelta

import pytest

from tests.fixtures.family import SeededFamily, adults
from tests.fixtures.households import House
from themi import clock
from themi.accounts import SYSTEM, InvalidValue, PermissionDenied, Role

BORN = date(2026, 8, 14)


def test_the_adults_chosen_are_guardians(frozen_clock: datetime, family: SeededFamily) -> None:
    store = family.store
    allie = store.create_child(
        family.erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(store)
    )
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
    allie = store.create_child(
        family.erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(store)
    )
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
    allie = store.create_child(family.erin, "Alex", BORN, guardians=adults(store))
    grandma = store.create_member(SYSTEM, "Grandma", Role.MEMBER)
    with pytest.raises(PermissionDenied):
        store.ask_child_change(grandma, allie.id, "remove_child")
    waiting = store.ask_child_change(family.erin, allie.id, "remove_child")
    assert waiting is not None
    store.cancel_child_change(family.husband, waiting.id)
    assert store.child_changes(allie.id) == [] and store.list_children() == [allie]


def test_a_child_always_keeps_a_guardian(frozen_clock: datetime, family: SeededFamily) -> None:
    store = family.store
    allie = store.create_child(
        family.erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(store)
    )
    clock.advance(timedelta(days=2))  # HH5: in the first day it needs only the asker's yes
    waiting = store.ask_child_change(family.erin, allie.id, "remove_guardian", family.husband.id)
    assert waiting is not None
    assert store.say_yes(family.husband, waiting.id) is None
    assert [g.name for g in store.guardians(allie.id)] == ["Erin"]
    with pytest.raises(InvalidValue, match="at least one guardian"):
        store.ask_child_change(family.erin, allie.id, "remove_guardian", family.erin.id)
    store.set_role(family.erin, family.husband.id, Role.ADMIN)
    with pytest.raises(InvalidValue, match="Allie's only guardian"):
        store.delete_member(store.get_member(family.husband.id), family.erin.id)


# ----- HH5: guardians are chosen --------------------------------------------------------------


def test_a_lodger_is_no_guardian(lodgers: House) -> None:
    store, dana, eli = lodgers.store, lodgers.member("Dana"), lodgers.member("Eli")
    kit = store.create_child(dana, "Kit", BORN)
    assert store.guardians(kit.id) == [dana]  # who adds the child, and nobody they didn't say
    lou = store.create_child(dana, "Lou", BORN, guardians=[dana.id, eli.id])
    assert store.guardians(lou.id) == [dana, eli]
    for wrong in ([], [999], [kit.id]):
        with pytest.raises(InvalidValue):
            store.create_child(dana, "Max", BORN, guardians=wrong)
    with pytest.raises(InvalidValue, match="who the child's guardians are"):
        store.create_child(SYSTEM, "Max", BORN)  # from the command line, with three adults


def test_four_guardians_who_live_apart_or_together(triad: House) -> None:
    store, ada = triad.store, triad.member("Ada")
    store.create_member(ada, "Dov", Role.MEMBER)
    child = store.create_child(ada, "Noa", BORN, guardians=adults(store))
    assert [g.name for g in store.guardians(child.id)] == ["Ada", "Bea", "Cal", "Dov"]


def test_a_mistake_is_taken_back_in_the_first_day(lodgers: House) -> None:
    store, dana, finn = lodgers.store, lodgers.member("Dana"), lodgers.member("Finn")
    child = store.create_child(dana, "Kit", BORN, guardians=[dana.id, finn.id])
    clock.advance(timedelta(hours=23))
    # The one who chose them isn't a mistake, so that waits for a yes as ever
    assert store.ask_child_change(finn, child.id, "remove_guardian", dana.id) is not None
    assert store.ask_child_change(dana, child.id, "remove_guardian", finn.id) is None
    assert store.guardians(child.id) == [dana]
    store.add_guardian(dana, child.id, finn.id)
    clock.advance(timedelta(hours=25))
    waiting = store.ask_child_change(dana, child.id, "remove_guardian", finn.id)
    assert waiting is not None and store.guardians(child.id) == [dana, finn]


async def test_the_family_page_ticks_only_who_adds_the_child(lodgers: House) -> None:
    dana, eli = lodgers.member("Dana"), lodgers.member("Eli")
    page = await lodgers.page("Dana", "/family")
    ticked = re.findall(r'name="guardian_(\d+)" checked', page)
    assert ticked == [str(dana.id)] and f'name="guardian_{eli.id}"' in page
    form = {"name": "Kit", "birth_date": "2026-05-02", f"guardian_{eli.id}": "on"}
    await lodgers.post("Dana", "/family/children", **form)
    assert lodgers.store.guardians(lodgers.child("Kit").id) == [eli]
