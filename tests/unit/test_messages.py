"""AR6a: what other features ask the outbox (what's gone, what still waits, which message was
it), instead of reading its table."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.fixtures.family import SeededFamily
from tests.unit.test_outbox import FakeSender, at
from themi import clock
from themi.accounts import Member
from themi.channels.events import Button
from themi.channels.outbox import Outbox, Priority
from themi.channels.pda import PdaShield

DONE = Button("Done", "task", {"task": 1, "action": "done"})


@pytest.fixture
def sender() -> FakeSender:
    return FakeSender()


@pytest.fixture
def outbox(family: SeededFamily, sender: FakeSender) -> Outbox:
    clock.freeze(at(21, 10))
    return Outbox(family.store, sender, PdaShield(None))


async def say(
    outbox: Outbox, member: Member, text: str, key: str, *, kind: str = "task",
    later: timedelta | None = None, priority: Priority = Priority.NORMAL,
) -> int:  # fmt: skip
    result = await outbox.send(
        member, text, priority=priority, kind=kind, buttons=[DONE], dedupe_key=key,
        not_before=clock.now() + later if later else None,
        deadline=clock.now() + (later or timedelta()),
    )  # fmt: skip
    assert result.outbox_id is not None
    return result.outbox_id


HOUR = timedelta(hours=1)


async def test_what_waits_is_found_by_what_its_about(family: SeededFamily, outbox: Outbox) -> None:
    mine = await say(outbox, family.husband, "Bins?", "task-1-aa", later=HOUR)
    hers = await say(outbox, family.erin, "Bins?", "task-1-bb", later=HOUR)
    await say(outbox, family.husband, "Cat?", "task-12-cc", later=HOUR)
    await say(outbox, family.husband, "Plants?", "task-1-dd")  # this one's gone
    assert [r["id"] for r in outbox.waiting("task-1-")] == [mine, hers]
    assert [r["id"] for r in outbox.waiting("task-1-", family.erin)] == [hers]


async def test_what_its_about_is_taken_as_written(family: SeededFamily, outbox: Outbox) -> None:
    """A `_` or `%` in a key is itself, not any character."""
    await say(outbox, family.husband, "One", "dryerXdone", later=HOUR)
    two = await say(outbox, family.husband, "Two", "dryer_done", later=HOUR)
    assert [r["id"] for r in outbox.waiting("dryer_")] == [two]
    assert outbox.waiting("%") == []


async def test_withdrawing_says_if_there_was_one(family: SeededFamily, outbox: Outbox) -> None:
    hers = await say(outbox, family.erin, "Bins?", "task-1-aa", later=HOUR)
    mine = await say(outbox, family.husband, "Bins?", "task-1-bb", later=HOUR)
    gone = await say(outbox, family.husband, "Bins!", "task-1-cc")
    assert outbox.withdraw("task-1-", family.husband)
    assert [outbox.status(i) for i in (hers, mine, gone)] == ["queued", None, "sent"]
    assert outbox.withdraw("task-1-")
    assert not outbox.withdraw("task-1-")


async def test_when_it_first_went(family: SeededFamily, outbox: Outbox) -> None:
    assert outbox.asked_at("task-1-") is None
    waits = await say(outbox, family.husband, "Bins?", "task-1-aa", later=HOUR)
    assert outbox.asked_at("task-1-") is None and outbox.sent_at(waits) is None
    first = await say(outbox, family.husband, "Bins?", "task-1-bb")
    clock.advance(HOUR / 2)
    await say(outbox, family.erin, "Bins?", "task-1-cc")
    assert outbox.asked_at("task-1-") == at(21, 10) == outbox.sent_at(first)


async def test_the_last_one_like_it(family: SeededFamily, outbox: Outbox) -> None:
    await say(outbox, family.husband, "First", "email-urgent:1", kind="email")
    clock.advance(HOUR)
    await say(outbox, family.husband, "Second", "email-urgent:2", kind="email")
    await say(outbox, family.husband, "Not mail", "task-1-aa")
    last = outbox.last(member_id=family.husband.id, about="email-urgent:")
    assert last is not None and last["text"] == "Second"
    assert outbox.last(member_id=family.erin.id, about="email-urgent:") is None
    assert outbox.count(kind="email") == 2
    assert outbox.count(kind="email", sent_since=at(21, 10, 30)) == 1


async def test_a_message_is_known_by_the_channels_number(
    family: SeededFamily, outbox: Outbox
) -> None:
    sent = await say(outbox, family.husband, "Bins?", "task-1-aa")
    waits = await say(outbox, family.husband, "Cat?", "task-2-aa", later=HOUR)
    (number,) = outbox.shown_as([waits, None, sent])
    row = outbox.last(member_id=family.husband.id, message_id=number)
    assert row is not None and row["id"] == sent


async def test_only_a_waiting_message_is_reworded(family: SeededFamily, outbox: Outbox) -> None:
    sent = await say(outbox, family.husband, "Bins?", "task-1-aa")
    waits = await say(outbox, family.husband, "Bins?", "task-1-bb", later=HOUR)
    for one in (sent, waits):
        outbox.reword(one, "Recycling?")
    assert [r["text"] for r in outbox.find(about="task-1-")] == ["Bins?", "Recycling?"]


async def test_a_cards_first_outcome_is_kept_unless_its_said_again(
    family: SeededFamily, outbox: Outbox
) -> None:
    card = await say(outbox, family.husband, "Shall I?", "card-1", kind="approval")

    def outcome() -> str:
        (row,) = outbox.find(key="card-1")
        return row["card_outcome"]

    outbox.ended(card, "done", again=False)
    outbox.ended(card, "expired", again=False)
    assert outcome() == "done"
    outbox.ended(card, "declined")
    assert outcome() == "declined"


async def test_whats_sent_stops_asking(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    await say(outbox, family.husband, "Bins?", "task-1-aa")
    clock.advance(2 * HOUR)
    mine = await say(outbox, family.husband, "Bins?", "task-1-bb")
    hers = await say(outbox, family.erin, "Bins?", "task-1-cc")
    tapped = outbox.message_id(mine)
    await outbox.settle("task-1-", "Marked done.", since=clock.now() - HOUR, but=tapped)
    (number,) = outbox.shown_as([hers])
    assert sender.edited == [(number, "Marked done.", ())]  # not the old one, nor the tapped


async def test_the_last_message_themi_started(family: SeededFamily, outbox: Outbox) -> None:
    assert outbox.last_started(family.husband.id, clock.now()) is None
    nudge = await say(outbox, family.husband, "Bins?", "task-1-aa")
    mark = outbox.newest()
    await outbox.send(family.husband, "Sure.", priority=Priority.REPLY)
    await say(outbox, family.husband, "Alarm", "oven-1", priority=Priority.URGENT)
    row = outbox.last_started(family.husband.id, clock.now())
    assert row is not None and row["id"] == nudge and mark == nudge
    assert outbox.replied_since(family.husband.id, mark, besides="slow_notice")
    assert not outbox.replied_since(family.husband.id, mark, besides="chat")


def test_a_message_that_never_was(outbox: Outbox) -> None:
    assert outbox.status(None) is None and outbox.status(99) is None
    assert not outbox.is_waiting(99) and outbox.sent_at(None) is None
