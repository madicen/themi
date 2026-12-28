"""KM1: a child is a household member the guardians run, kept out of everything that works
over "the members"."""

from datetime import UTC, date, datetime

import pytest

from tests.fixtures.family import SeededFamily, adults
from themi import clock
from themi.accounts import SYSTEM, InvalidValue, MemberKind, PermissionDenied

BORN = date(2026, 8, 14)


def add_allie(family: SeededFamily):
    return family.store.create_child(
        family.erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(family.store)
    )


def test_everyone_before_the_children_plan_is_an_adult(family: SeededFamily) -> None:
    assert [m.kind for m in family.store.list_members()] == [MemberKind.ADULT] * 2
    assert not family.erin.is_child


def test_a_child_stays_out_of_the_member_list(frozen_clock: datetime, family: SeededFamily) -> None:
    store = family.store
    allie = add_allie(family)
    assert [m.name for m in store.list_members()] == ["Erin", "Husband"]
    assert store.member_by_name("Alex") is None
    assert [(m.name, m.kind) for m in store.everyone()][-1] == ("Alex", MemberKind.CHILD)
    assert store.child_by_name("allie") == allie == store.child_by_name("Alex")
    member = store.get_member(allie.id)
    assert member.is_child and member.called == "Allie"
    assert not member.reachable and member.telegram_user_id is None
    assert not any(member.tracking.values())


def test_age_is_worked_out_from_the_clock(frozen_clock: datetime, family: SeededFamily) -> None:
    allie = add_allie(family)
    assert allie.age_words(date(2026, 12, 13)) == "3 months"
    assert allie.age_words(date(2026, 12, 14)) == "4 months"
    assert allie.age_words(date(2026, 9, 14)) == "1 month"
    assert allie.age_words(date(2028, 8, 13)) == "23 months"
    assert allie.age_words(date(2028, 8, 14)) == "2 years"
    assert allie.age_months(date(2026, 8, 20)) == 0


def test_the_birth_date_is_encrypted_and_kept_out_of_repr(
    frozen_clock: datetime, family: SeededFamily
) -> None:
    allie = add_allie(family)
    raw = family.db.scalar("SELECT birth_date FROM members WHERE id = ?", (allie.id,))
    assert b"2026-08-14" not in raw
    assert (
        "birth_date" not in repr(allie) and "8, 14" not in repr(allie) and allie.birth_date == BORN
    )


def test_only_an_admin_adds_a_child_and_the_values_are_checked(
    frozen_clock: datetime, family: SeededFamily
) -> None:
    store = family.store
    with pytest.raises(PermissionDenied):
        store.create_child(family.husband, "Alex", BORN, guardians=adults(store))
    with pytest.raises(InvalidValue, match="future"):
        store.create_child(family.erin, "Alex", date(2027, 1, 1), guardians=adults(store))
    with pytest.raises(InvalidValue, match="already someone called Erin"):
        store.create_child(family.erin, "Erin", BORN, guardians=adults(store))
    add_allie(family)
    with pytest.raises(InvalidValue, match=r"(?i)allie"):
        store.create_child(SYSTEM, "Sam", BORN, nickname="allie", guardians=adults(store))


def test_a_child_gets_no_login_chat_or_accounts(
    frozen_clock: datetime, family: SeededFamily
) -> None:
    store = family.store
    allie = add_allie(family)
    with pytest.raises(InvalidValue, match="invite"):
        store.create_invite(family.erin, allie.id)
    with pytest.raises(InvalidValue, match="sign-in"):
        store.set_email(family.erin, allie.id, "allie@example.com")
    with pytest.raises(InvalidValue, match="chat"):
        store.set_identity(allie.id, "telegram", "9999")


def test_age_words_on_the_frozen_day() -> None:
    clock.freeze(datetime(2026, 12, 13, 18, 0, tzinfo=UTC))
    from themi.accounts import Child

    child = Child(1, "Alex", "Allie", BORN, clock.now())
    assert child.age_words(clock.now().date()) == "3 months"
