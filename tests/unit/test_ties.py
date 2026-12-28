"""HH3: partners are ties both have said yes to, any number each; who may be told is each
person's own list, and nothing is guessed from who lives here."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.fixtures.households import House
from themi.accounts import SYSTEM, InvalidValue, Role
from themi.accounts.ties import HEARS
from themi.storage import migrations
from themi.storage.db import Database

SCHEMA = Path(migrations.__file__).parent / "schema"


def names(people: list) -> list[str]:
    return [p.name for p in people]


def test_a_partner_is_one_both_have_said(lodgers: House) -> None:
    ties, dana, finn = lodgers.store.ties, lodgers.member("Dana"), lodgers.member("Finn")
    assert names(ties.partners(dana)) == ["Eli"]
    assert not ties.ask(finn, dana.id)  # one-sided: a tie to nobody yet
    assert not ties.ask(finn, dana.id)  # and asking twice isn't a yes
    assert ties.partners(finn) == [] and names(ties.partners(dana)) == ["Eli"]
    assert names(ties.asked_by(dana)) == ["Finn"] and names(ties.waiting_on(finn)) == ["Dana"]
    assert ties.ask(dana, finn.id)
    assert names(ties.partners(dana)) == ["Eli", "Finn"]
    assert ties.end(finn, dana.id) and not ties.end(finn, dana.id)
    assert names(ties.partners(dana)) == ["Eli"]


def test_the_list_is_in_their_order_and_their_own(triad: House) -> None:
    ties, ada, bea, cal = triad.store.ties, *(triad.member(n) for n in ("Ada", "Bea", "Cal"))
    assert names(ties.who_hears(ada, "medicine")) == ["Bea", "Cal"]
    ties.first(ada, cal.id)
    assert names(ties.who_hears(ada, "medicine")) == ["Cal", "Bea"]
    ties.tell(ada, cal.id, ["company"])
    assert names(ties.who_hears(ada, "medicine")) == ["Bea"]
    assert names(ties.who_hears(ada, "company")) == ["Cal", "Bea"]
    ties.tell(ada, cal.id, [])
    ties.tell(ada, bea.id, [])
    assert ties.told(ada) == []
    assert names(ties.who_hears(bea, "medicine")) == ["Ada", "Cal"]  # theirs is untouched


def test_only_grown_ups_who_live_here(solo: House) -> None:
    ash, robin = solo.member("Ash"), solo.child("Robin")
    for person in (robin.id, ash.id, 999):
        with pytest.raises(InvalidValue):
            solo.store.ties.ask(ash, person)
        with pytest.raises(InvalidValue):
            solo.store.ties.tell(ash, person, HEARS)


def test_they_go_when_someone_leaves(lodgers: House) -> None:
    eli = lodgers.member("Eli")
    lodgers.store.delete_member(SYSTEM, eli.id)
    dana = lodgers.member("Dana")
    assert lodgers.store.ties.partners(dana) == [] and lodgers.store.ties.told(dana) == []
    assert lodgers.store.db.scalar("SELECT COUNT(*) FROM partner_ties") == 0


@pytest.mark.parametrize("adults", [1, 2, 3])
def test_the_move_keeps_two_adults_as_they_were_and_guesses_for_nobody_else(adults: int) -> None:
    before = [m for m in migrations.discover(SCHEMA) if m.version < 227]
    db = Database(":memory:")
    migrations.apply(db, before)
    for n in range(adults):
        db.execute(
            "INSERT INTO members (name, role, created_at, updated_at) VALUES (?, 'member', '', '')",
            (f"Adult {n}",),
        )
    db.execute(
        "INSERT INTO members (name, role, kind, created_at, updated_at) "
        "VALUES ('Child', 'member', 'child', '', '')"
    )
    migrations.apply(db, migrations.discover(SCHEMA))
    assert db.scalar("SELECT COUNT(*) FROM partner_ties WHERE agreed_at IS NOT NULL") == (
        1 if adults == 2 else 0
    )
    told = db.query("SELECT member_id, person_id, medicine, tasks, company FROM people_to_tell")
    pairs = {(1, 2, 1, 1, 1), (2, 1, 1, 1, 1)} if adults == 2 else set()
    assert {tuple(r.values()) for r in told} == pairs
    noticed = db.query("SELECT member_id FROM change_notices WHERE notice = 'people_to_tell'")
    assert len(noticed) == (3 if adults == 3 else 0)


def test_a_new_household_starts_with_nobody(store) -> None:
    store.create_family("Home", "Europe/Paris")
    one = store.create_member(SYSTEM, "One", Role.ADMIN)
    store.create_member(SYSTEM, "Two", Role.MEMBER)
    assert store.ties.partners(one) == [] and store.ties.told(one) == []
