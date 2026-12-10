"""SG4: the order of trust between what's known about an item's products."""

from __future__ import annotations

from datetime import UTC, datetime

from themi_home.safeway_orders import Known, best

DEC = datetime(2026, 12, 8, tzinfo=UTC)
NOV = datetime(2026, 11, 3, tzinfo=UTC)


def k(name: str, **extra: object) -> Known:
    return Known("soy milk", name, None, "", **extra)  # type: ignore[arg-type]


def test_said_beats_everything() -> None:
    assert best([k("bought", times_bought=5, last_bought=DEC), k("said", said=True)]) == k(
        "said", said=True
    )


def test_the_most_recently_bought_wins() -> None:
    old = k("old", times_bought=1, last_bought=NOV, bought_lately=1)
    new = k("new", times_bought=1, last_bought=DEC, bought_lately=1)
    assert best([old, new]) == new


def test_bought_twice_as_often_lately_beats_a_one_off() -> None:
    usual = k("usual", times_bought=4, last_bought=NOV, bought_lately=4)
    once = k("once", times_bought=1, last_bought=DEC, bought_lately=1)
    assert best([usual, once]) == usual
    nearly = k("nearly", times_bought=1, last_bought=NOV, bought_lately=1)
    assert best([nearly, once]) == once


def test_bought_beats_chosen_beats_guessed() -> None:
    chosen = k("chosen", chosen_at=DEC)
    guessed = k("guessed", guessed_at=DEC)
    bought = k("bought", times_bought=1, last_bought=NOV)
    assert best([guessed, chosen, bought]) == bought
    assert best([guessed, chosen]) == chosen
    assert best([guessed]) == guessed
    assert best([k("nothing")]) is None


def test_a_turned_down_product_is_never_the_choice() -> None:
    down = k("down", times_bought=9, last_bought=DEC, not_this=True, said=False)
    other = k("other", guessed_at=NOV)
    assert best([down, other]) == other
    assert best([down]) is None


def test_evidence_names_the_strongest() -> None:
    assert k("a", said=True, times_bought=1).evidence == "said"
    assert k("a", times_bought=1, chosen_at=DEC).evidence == "bought"
    assert k("a", guessed_at=DEC).evidence == "guessed"
