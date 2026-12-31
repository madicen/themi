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
MEDICINE = {"medicine"}  # BO1: burnout mode's own medicine nudge, which its pause doesn't hold
# BO5: what the partner carries, and the last call. BO6a: a chore the plan leaves with them.
# BO7: a day's one or two on the way back.
SLIP = {"burnout_partner", "burnout_slip", "burnout_kept", "burnout_easing"}
EXPENSES = {"expense", "expense_review"}
# AR9a: questions and offers of Themi's own, with no hurry.
ASKS = {
    "bundle_offer", "calendar_twin", "expense_gsheet", "gram_weight", "parking_question",
    "calendar_link",  # IN10a: a link that has stopped answering
    "people",  # HH3: asked to be someone's partner here
    "child.cue", "child.job_slip", "child.jobs_season", "child.milestone_ask",
}  # fmt: skip
# What each pause holds. Change one here only when a pause is meant to hold something else.
# HH18: days and times the other home suggests
HOMES = {"two_homes_days", "two_homes_schedule"}
COMPANY = NUDGES | EXPENSES | ASKS | MEDICINE | SLIP | HOMES | {"burnout_plan", "burnout_hello"}
HELD = {
    "meals": {"meal"},
    "laundry": {"laundry"},
    "vacuum": {"vacuum"},
    "feeders": {"feeder"},
    "litter": {"litter_box"},
    "maintenance": {"maintenance"},
    "tasks": {"task", "task_summary"} | MEDICINE | SLIP,
    "habits": {"habit", "routine", "review"},
    "approvals": {"approval", "rule"},
    "notes": {"relay", "alignment", "talk_shared"},
    "break": COMPANY,
    "cooking": COMPANY,
    "body_double": COMPANY,
    "burnout": NUDGES | EXPENSES | ASKS | {
        "burnout_partner", "burnout_plan", "burnout_easing",
        "email", "focus", "summary", "approval", "rule", "email_audit", "laundry", "vacuum",
        "feeder", "litter_box", "maintenance", "takeout", "safeway", "alignment", "someday",
        "santa_side",  # SN3: his jobs, on Christmas Eve
    } | HOMES,
    "trip": NUDGES | MEDICINE | {
        "burnout_partner", "burnout_plan", "burnout_kept", "burnout_easing",
        "laundry", "vacuum", "feeder", "litter_box", "maintenance", "fridge_check", "meal",
        "food", "takeout", "safeway", "recipes", "someday",
        "child.cue", "child.job_slip", "child.jobs_season",
    },
}  # fmt: skip


@pytest.mark.parametrize("topic", sorted(HELD))
def test_every_pause_holds_what_it_held(topic: str) -> None:
    assert kinds.held_by(topic) == HELD[topic]


@pytest.mark.parametrize(
    "kind",
    ["selfcare", "task_taken", "trip_ready", "travel", "reminder", "oven", "fridge_door",
     "baby_dose", "baby_handoff", "child.daycare_bag", "child.sick_day", "child.school_bag",
     "child.activity_gear", "child.trip_late"],
)  # fmt: skip
def test_what_cant_wait_is_held_only_by_pausing_everything(kind: str) -> None:
    assert kinds.declared()[kind].held_by == ()


def test_every_pause_has_its_list_and_its_words() -> None:
    assert set(TOPICS) == {*HELD, EVERYTHING}
    assert set(TOPIC_WORDS) | {"cooking"} == set(TOPICS)  # nobody names the cooking one


def test_what_goes_past_quiet_hours_and_isnt_counted() -> None:
    assert set(kinds.timed("answer")) == {"praise", "server", "body_double", "wall_visit"}
    assert set(kinds.timed("at_once")) == {
        "travel", "reminder", "travel_map", "company",
        "flight_moved", "flight_cancelled", "flight_landed",  # FL2, FL3: a pickup can't wait
        "flight_changed",  # FL6: a gate change or a posted delay, before boarding
        "two_homes_handover",  # HH20: an hour before a child changes home
        "santa_word",  # SN3: whether he should come, at his time
        "new_year_word",  # NY4: the ball's waiting at the top, and a child is watching it
    }  # fmt: skip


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
