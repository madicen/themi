"""IN20a: the household's group is on one channel, whichever has groups. A message for it
goes there and nowhere else."""

from __future__ import annotations

from typing import Any

import pytest

from tests.fixtures.family import SeededFamily
from tests.unit.test_outbox import FakeSender, at
from themi import clock
from themi.channels.channel_set import ChannelSet
from themi.channels.family_group import FamilyGroup, group_replies
from themi.channels.outbox import Outbox, Priority
from themi.channels.pda import PdaShield

TELEGRAM_GROUP = -5001
OTHER_GROUP = 1_290_000_000_000_000_123  # a Discord channel's id: whole, and within 64 bits


class OnChannel(FakeSender):
    """One channel of a set: with groups when it has words for setting one up."""

    def __init__(self, group_setup: str | None = None) -> None:
        super().__init__()
        self.handler: Any = None
        self.last_poll_at = None
        if group_setup is not None:
            self.group_setup = group_setup


@pytest.fixture
def telegram() -> OnChannel:
    return OnChannel("make a Telegram group, add me, and")


@pytest.fixture
def other() -> OnChannel:
    return OnChannel("add me to a channel, and")


def outbox_with(family: SeededFamily, **channels: OnChannel) -> Outbox:
    channel_set = ChannelSet()
    for name, channel in channels.items():
        channel_set.add(name, channel)  # type: ignore[arg-type]
    outbox = Outbox(family.store, channel_set, PdaShield(None))
    channel_set.family_group = outbox.family_group
    return outbox


async def ask(outbox: Outbox, family: SeededFamily) -> str:
    result = await outbox.send(
        family.erin, "Feeders?", priority=Priority.NORMAL, kind="alignment", to_group=True
    )
    return result.status


async def test_a_group_message_goes_to_the_groups_own_channel(
    family: SeededFamily, telegram: OnChannel, other: OnChannel
) -> None:
    clock.freeze(at(21, 9))
    outbox = outbox_with(family, telegram=telegram, other=other)
    people = [family.husband.id]
    outbox.family_group.link(OTHER_GROUP, "home", family.erin, people, channel="other")
    assert await ask(outbox, family) == "sent"
    assert (telegram.chats, other.chats) == ([], [OTHER_GROUP])
    outbox.family_group.link(TELEGRAM_GROUP, "Family", family.erin, people)
    assert await ask(outbox, family) == "sent"
    assert (telegram.chats, other.chats) == ([TELEGRAM_GROUP], [OTHER_GROUP])


async def test_an_edit_goes_to_the_groups_own_channel(
    family: SeededFamily, telegram: OnChannel, other: OnChannel
) -> None:
    outbox = outbox_with(family, telegram=telegram, other=other)
    outbox.family_group.link(OTHER_GROUP, "home", family.erin, channel="other")
    assert await outbox.edit(family.erin, 77, "Settled.", in_group=True)
    assert telegram.edited == [] and other.edited == [(77, "Settled.", ())]


async def test_a_group_whose_channel_is_off_gets_nothing_and_nor_does_another_chat(
    family: SeededFamily, telegram: OnChannel
) -> None:
    clock.freeze(at(21, 9))
    outbox = outbox_with(family, telegram=telegram)
    outbox.family_group.link(OTHER_GROUP, "home", family.erin, [family.husband.id], channel="other")
    assert await ask(outbox, family) == "failed"
    assert outbox.group_people() == frozenset()  # so each is asked in their own chat
    assert not await outbox.edit(family.erin, 77, "Settled.", in_group=True)
    assert telegram.sent == [] and telegram.edited == []


async def test_a_question_waiting_for_an_old_group_never_goes_to_the_new_one(
    family: SeededFamily, telegram: OnChannel, other: OnChannel
) -> None:
    clock.freeze(at(21, 22))  # Erin's quiet hours: it waits
    outbox = outbox_with(family, telegram=telegram, other=other)
    outbox.family_group.link(TELEGRAM_GROUP, "Family", family.erin)
    assert await ask(outbox, family) == "queued"
    outbox.family_group.link(OTHER_GROUP, "home", family.erin, channel="other")
    clock.freeze(at(22, 9))
    await outbox.flush()
    assert telegram.sent == [] and other.sent == []


async def test_a_reply_to_someone_in_the_group_goes_back_to_it(
    family: SeededFamily, telegram: OnChannel, other: OnChannel
) -> None:
    clock.freeze(at(21, 9))
    outbox = outbox_with(family, telegram=telegram, other=other)
    outbox.family_group.link(OTHER_GROUP, "home", family.erin, channel="other")
    token = group_replies.set(family.erin.id)
    try:
        await outbox.send(family.erin, "Done.", priority=Priority.REPLY)
    finally:
        group_replies.reset(token)
    assert telegram.sent == [] and other.chats == [OTHER_GROUP]


def test_a_group_is_known_by_its_channel_and_its_number(family: SeededFamily) -> None:
    groups = FamilyGroup(family.db)
    groups.link(OTHER_GROUP, "home", family.erin, channel="other")
    assert groups.is_family(OTHER_GROUP, "other")
    assert not groups.is_family(OTHER_GROUP)  # the same number on Telegram is another chat
    assert not groups.moved(OTHER_GROUP, -1)  # only Telegram's groups change their number
    linked = groups.get()
    assert linked is not None and linked.channel == "other"


def test_which_channels_can_have_the_group(family: SeededFamily, telegram: OnChannel) -> None:
    channels = ChannelSet()
    channels.add("web_chat", OnChannel())  # type: ignore[arg-type]
    assert channels.group_setups() == []
    channels.add("telegram", telegram)  # type: ignore[arg-type]
    assert channels.group_setups() == ["make a Telegram group, add me, and"]
