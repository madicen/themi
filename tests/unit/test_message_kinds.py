"""AR5b: a kind of message is declared once, by the module that sends it, with the pauses
that hold it and whether quiet hours and the rest do."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.channels import kinds
from themi.channels.kinds import CORE, MessageKind
from themi.channels.pauses import EVERYTHING, TOPIC_WORDS, TOPICS, PauseBook
from themi.config import available_modules

NUDGES = {"task", "task_summary", "habit", "routine", "review"}
EXPENSES = {"expense", "expense_review"}
# What each pause held when the lists were one table in pauses.py (2026-12-15). Change one
# here only when a pause is meant to hold something else.
HELD = {
    "meals": {"meal"},
    "laundry": {"laundry"},
    "vacuum": {"vacuum"},
    "feeders": {"feeder"},
    "litter": {"litter_box"},
    "maintenance": {"maintenance"},
    "tasks": {"task", "task_summary"},
    "habits": {"habit", "routine", "review"},
    "approvals": {"approval", "rule"},
    "notes": {"relay", "alignment"},
    "break": NUDGES | EXPENSES,
    "cooking": NUDGES | EXPENSES,
    "body_double": NUDGES | EXPENSES,
    "burnout": NUDGES | EXPENSES | {
        "email", "focus", "summary", "approval", "rule", "email_audit", "laundry", "vacuum",
        "feeder", "litter_box", "maintenance", "takeout", "safeway", "alignment", "someday",
    },
    "trip": NUDGES | {
        "laundry", "vacuum", "feeder", "litter_box", "maintenance", "fridge_check", "meal",
        "food", "takeout", "safeway", "recipes", "someday",
    },
}  # fmt: skip


@pytest.mark.parametrize("topic", sorted(HELD))
def test_every_pause_holds_what_it_held(topic: str) -> None:
    assert kinds.held_by(topic) == HELD[topic]


def test_every_pause_has_its_list_and_its_words() -> None:
    assert set(TOPICS) == {*HELD, EVERYTHING}
    assert set(TOPIC_WORDS) | {"cooking"} == set(TOPICS)  # nobody names the cooking one


def test_what_goes_past_quiet_hours_and_isnt_counted() -> None:
    assert set(kinds.timed("answer")) == {"praise", "server", "body_double"}
    assert set(kinds.timed("at_once")) == {"travel", "reminder", "travel_map"}


def declarations() -> dict[str, dict[str, MessageKind]]:
    found: dict[str, dict[str, MessageKind]] = {k.name: {"core": k} for k in CORE}
    for module in available_modules().values():
        for kind in module.message_kinds:
            found.setdefault(kind.name, {})[module.name] = kind
    return found


def test_modules_that_send_the_same_kind_say_the_same_of_it() -> None:
    """Which of them is installed mustn't matter."""
    for name, by in declarations().items():
        assert len(set(by.values())) == 1, f"{name}: {by}"


def test_a_kind_is_only_held_by_pauses_there_are() -> None:
    for by in declarations().values():
        for module, kind in by.items():
            assert set(kind.held_by) <= set(TOPICS) - {EVERYTHING}, f"{module}: {kind}"


def test_everything_holds_a_kind_nobody_declared(
    family: SeededFamily, frozen_clock: object
) -> None:
    book = PauseBook(family.db)
    until = clock.now() + timedelta(hours=2)
    book.pause(family.erin, "tasks", until)
    assert book.held_until(family.erin, "task") == until
    assert book.held_until(family.erin, "brand_new") is None
    book.pause(family.erin, "everything", until)
    assert book.held_until(family.erin, "brand_new") == until
    assert kinds.timing("brand_new") == "held"
