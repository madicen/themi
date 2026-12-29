"""IN14: which account took over from which, and what a move may be."""

from __future__ import annotations

import pytest

from tests.fixtures.family import SeededFamily
from themi.accounts import InvalidValue, LinkedAccount
from themi.accounts.moving import AccountMoves, UrgentSenders
from themi.storage.secrets import Secret


def account(family: SeededFamily, address: str, *uses: str) -> LinkedAccount:
    store = family.store
    made = store.add_linked_account(
        family.erin, family.erin.id, "google", address, Secret("t"), uses=uses
    )
    return store.get_linked_account(made.id)


@pytest.fixture
def moves(family: SeededFamily) -> AccountMoves:
    moves = AccountMoves(family.store)
    moves.can_move("mail", UrgentSenders(family.store))
    return moves


def test_a_line_of_moves_and_back_again(family: SeededFamily, moves: AccountMoves) -> None:
    a, b, c = (account(family, f"{x}@mail.example", "mail") for x in "abc")

    def go(old: LinkedAccount, new: LinkedAccount) -> None:
        store = family.store
        store.switch_account_use(family.erin, new.id, "mail", False)
        moves.start(
            family.erin, store.get_linked_account(old.id), store.get_linked_account(new.id),
            ["mail"],
        )  # fmt: skip

    assert moves.together(a.id) == [a.id]
    go(a, b)
    assert moves.together(a.id) == moves.together(b.id) == [b.id, a.id]
    moves.back(family.erin, a)
    assert moves.together(b.id) == [b.id]
    go(a, b)
    moves.finish(family.erin, a)
    go(b, c)
    moves.finish(family.erin, b)
    assert moves.together(a.id) == [c.id, b.id, a.id]
    with pytest.raises(InvalidValue):  # retired: it has to be linked again first
        go(c, a)


def test_what_cant_be_moved(family: SeededFamily, moves: AccountMoves) -> None:
    mail, calendar = (
        account(family, "a@m.example", "mail"),
        account(family, "b@m.example", "calendar"),
    )
    other = account(family, "c@m.example", "mail")
    assert set(moves.targets(mail)) == {other.id}  # its sign-in doesn't open mail
    for to, uses in ((calendar, ["mail"]), (mail, ["mail"]), (other, []), (other, ["calendar"])):
        with pytest.raises(InvalidValue):
            moves.start(family.erin, mail, to, uses)
    moves.start(family.erin, mail, other, ["mail"])
    assert moves.movable(mail) == [] and moves.targets(other) == {}  # one at a time
    with pytest.raises(InvalidValue):
        moves.back(family.husband, mail)


def test_urgent_senders_it_had_already_stay(family: SeededFamily, moves: AccountMoves) -> None:
    a, b = account(family, "a@m.example", "mail"), account(family, "b@m.example", "mail")
    a = family.store.update_linked_account(
        family.erin, a.id, urgent_senders=["@x.example", "@y.example"]
    )
    b = family.store.update_linked_account(family.erin, b.id, urgent_senders=["@x.example"])
    moves.start(family.erin, a, b, ["mail"])
    assert family.store.get_linked_account(b.id).urgent_senders == ("@x.example", "@y.example")
    moves.back(family.erin, a)
    b = family.store.get_linked_account(b.id)
    assert b.urgent_senders == ("@x.example",) and b.watched  # it was in use before
