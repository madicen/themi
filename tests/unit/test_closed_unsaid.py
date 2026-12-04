"""F76c (bug #319): a task a tool closed this turn is said, even when the model's reply
("Saved both.") leaves it out; and "the related tasks" is asked about the ones just closed."""

from __future__ import annotations

from typing import Any

from themi.core.agent import _closed_unsaid
from themi.standard.tasks import RELATED


class _Ctx:
    def __init__(self, closed: dict[int, tuple[str, str]]) -> None:
        self.closed = closed


def ctx(*titles: str) -> Any:
    return _Ctx({n: (t, f"Saved. And '{t}' is done.") for n, t in enumerate(titles, start=1)})


def test_reply_693_saved_both_gets_the_done_lines() -> None:
    reply = _closed_unsaid("Saved both.", ctx("Weigh one licorice tea bag",
                                               "Weigh one echinacea tea bag"))  # fmt: skip
    assert reply == (
        "Saved both.\nMarked done: Weigh one licorice tea bag.\n"
        "Marked done: Weigh one echinacea tea bag."
    )


def test_a_reply_that_says_it_is_done_is_left_alone() -> None:
    said = "Saved, and weighing the licorice tea bag is done."
    assert _closed_unsaid(said, ctx("Weigh one licorice tea bag")) == said


def test_naming_it_without_saying_done_isnt_enough() -> None:
    said = "Saved the licorice tea bag."
    assert _closed_unsaid(said, ctx("Weigh one licorice tea bag")).endswith(
        "\nMarked done: Weigh one licorice tea bag."
    )


def test_nothing_closed_changes_nothing() -> None:
    assert _closed_unsaid("Saved both.", ctx()) == "Saved both."


def test_related_takes_plurals() -> None:
    for said in ("Did you mark the related tasks as done?", "Check off those tasks",
                 "Check off the related task."):  # fmt: skip
        assert RELATED.search(said), said
    assert not RELATED.search("I cleaned the bird cage")
