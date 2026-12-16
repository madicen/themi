"""Outbox timing rules, with Erin's quiet hours 21:30-08:00 Pacific and a frozen clock."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts import SYSTEM, Member
from themi.channels.events import Button, MaybeSent
from themi.channels.outbox import Outbox, Priority
from themi.channels.pda import PdaShield

PACIFIC = ZoneInfo("America/Los_Angeles")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment in October 2026, given in Pacific time."""
    return datetime(2026, 10, day, hour, minute, tzinfo=PACIFIC)


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, tuple[Button, ...], str]] = []
        self.failures = 0
        self.refusals = 0  # F49b: the channel says no (not the network)
        self.maybe = 0  # F49a: sends that arrive but whose answer never comes back
        self.edited: list[tuple[int, str, tuple[Button, ...]]] = []
        self.previews: list[bool] = []
        self.chats: list[int | None] = []  # where each went: None for the member's own chat
        self._ids = iter(range(500, 10_000))

    async def send_text(
        self,
        member: Member,
        text: str,
        buttons: Sequence[Button] = (),
        *,
        kind: str = "chat",
        link_preview: bool = True,
        chat_id: int | None = None,
        anyone: bool = False,
    ) -> int:
        self.previews.append(link_preview)
        if self.refusals:
            self.refusals -= 1
            raise RuntimeError("Forbidden: bot was blocked by the user")
        if self.failures:
            self.failures -= 1
            raise ConnectionError("telegram unreachable")
        self.sent.append((member.name, text, tuple(buttons), kind))
        self.chats.append(chat_id)
        if self.maybe:
            self.maybe -= 1
            raise MaybeSent("TimedOut")
        return next(self._ids)

    def texts(self) -> list[str]:
        return [text for _, text, _, _ in self.sent]

    async def edit_text(
        self,
        member: Member,
        message_id: int,
        text: str,
        buttons: Sequence[Button] = (),
        *,
        chat_id: int | None = None,
        anyone: bool = False,
    ) -> None:
        if self.failures:
            self.failures -= 1
            raise ConnectionError("telegram unreachable")
        self.edited.append((message_id, text, tuple(buttons)))


class LaterBy:
    """A receptivity provider that always wants to wait `delay`."""

    def __init__(self, delay: timedelta) -> None:
        self.delay = delay

    def not_before(  # EM8a: the protocol takes the kind
        self, member: Member, priority: Priority, now: datetime, kind: str = "chat"
    ) -> datetime:
        return now + self.delay


@pytest.fixture
def sender() -> FakeSender:
    return FakeSender()


@pytest.fixture
def outbox(family: SeededFamily, sender: FakeSender) -> Outbox:
    return Outbox(family.store, sender, PdaShield(None))


async def test_replies_go_now_and_dont_count(family: SeededFamily, outbox: Outbox, sender) -> None:
    clock.freeze(at(21, 23))  # quiet hours
    result = await outbox.send(family.erin, "Noted.", priority=Priority.REPLY)
    assert result.status == "sent" and result.message_id == 500
    assert sender.texts() == ["Noted."]
    assert outbox.sent_today(family.erin.id) == 0


async def test_normal_messages_go_now_outside_quiet_hours(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    clock.freeze(at(21, 9))
    result = await outbox.send(family.erin, "The washer finished.", priority=Priority.NORMAL)
    assert result.status == "sent"
    assert outbox.sent_today(family.erin.id) == 1


async def test_quiet_hours_hold_messages_until_morning(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    clock.freeze(at(21, 22))
    result = await outbox.send(family.erin, "The feeders are low.", priority=Priority.NORMAL)
    assert result.status == "queued"
    assert result.send_after == at(22, 8)
    clock.freeze(at(22, 7, 59))
    assert await outbox.flush() == 0
    clock.freeze(at(22, 8))
    assert await outbox.flush() == 1
    assert sender.texts() == ["The feeders are low."]


async def test_urgent_messages_ignore_quiet_hours(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    clock.freeze(at(21, 23, 30))
    result = await outbox.send(family.erin, "The tenant reports a leak.", priority=Priority.URGENT)
    assert result.status == "sent"


async def test_quiet_hours_are_per_member(family: SeededFamily, outbox: Outbox, sender) -> None:
    clock.freeze(at(21, 22, 30))  # Erin is quiet from 21:30, her husband from 23:00
    assert (await outbox.send(family.erin, "hi", priority=Priority.NORMAL)).status == "queued"
    assert (await outbox.send(family.husband, "hi", priority=Priority.NORMAL)).status == "sent"


async def test_the_daily_limit_holds_extra_messages_until_tomorrow(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    erin = family.store.update_settings(SYSTEM, family.erin.id, daily_limit=2)
    clock.freeze(at(21, 10))
    for text in ("one", "two"):
        assert (await outbox.send(erin, text, priority=Priority.NORMAL)).status == "sent"
    third = await outbox.send(erin, "three", priority=Priority.LOW)
    assert third.status == "queued" and third.send_after == at(22, 8)
    assert (await outbox.send(erin, "urgent one", priority=Priority.URGENT)).status == "sent"
    clock.freeze(at(21, 18))
    assert await outbox.flush() == 0
    clock.freeze(at(22, 8, 5))
    assert await outbox.flush() == 1
    assert sender.texts() == ["one", "two", "urgent one", "three"]


async def test_a_warm_word_goes_in_quiet_hours_and_over_the_limit(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    """Michael, 2026-10-30: "I marked 3 things off so far tonight and received no messages of
    praise. Praise doesn't have to follow the rules of quiet time or message restrictions." """
    erin = family.store.update_settings(SYSTEM, family.erin.id, daily_limit=1)
    clock.freeze(at(21, 10))
    assert (await outbox.send(erin, "one", priority=Priority.NORMAL)).status == "sent"
    clock.freeze(at(21, 23))  # quiet hours, and the day's one message has gone
    praise = await outbox.send(
        erin,
        "Ticked off on the wall: Take meds. Nice work.",
        priority=Priority.NORMAL,
        kind="praise",
        not_before=at(21, 23, 1),
    )
    assert praise.status == "queued" and praise.send_after == at(21, 23, 1)
    clock.freeze(at(21, 23, 1))
    assert await outbox.flush() == 1
    assert sender.texts() == ["one", "Ticked off on the wall: Take meds. Nice work."]


async def test_the_daily_count_resets_at_local_midnight(
    family: SeededFamily, outbox: Outbox
) -> None:
    clock.freeze(at(21, 20))
    await outbox.send(family.husband, "evening note", priority=Priority.NORMAL)
    assert outbox.sent_today(family.husband.id) == 1
    clock.freeze(at(22, 0, 1))
    assert outbox.sent_today(family.husband.id) == 0


async def test_receptivity_can_ask_to_wait(family: SeededFamily, sender: FakeSender) -> None:
    outbox = Outbox(family.store, sender, PdaShield(None), LaterBy(timedelta(hours=2)))
    clock.freeze(at(21, 10))
    result = await outbox.send(family.erin, "maintenance idea", priority=Priority.LOW)
    assert result.status == "queued" and result.send_after == at(21, 12)


async def test_receptivity_never_lands_inside_quiet_hours(
    family: SeededFamily, sender: FakeSender
) -> None:
    outbox = Outbox(family.store, sender, PdaShield(None), LaterBy(timedelta(hours=2)))
    clock.freeze(at(21, 20, 30))
    result = await outbox.send(family.erin, "idea", priority=Priority.NORMAL)
    assert result.send_after == at(22, 8)  # 22:30 would be quiet, so 08:00


async def test_a_deadline_overrides_receptivity_and_the_limit_but_not_quiet_hours(
    family: SeededFamily, sender: FakeSender
) -> None:
    outbox = Outbox(family.store, sender, PdaShield(None), LaterBy(timedelta(hours=6)))
    erin = family.store.update_settings(SYSTEM, family.erin.id, daily_limit=0)
    clock.freeze(at(21, 12))
    result = await outbox.send(
        erin, "relay from him", priority=Priority.NORMAL, deadline=at(21, 17)
    )
    assert result.send_after == at(21, 17)
    clock.freeze(at(21, 17))
    assert await outbox.flush() == 1

    clock.freeze(at(21, 21))
    late = await outbox.send(erin, "late relay", priority=Priority.NORMAL, deadline=at(21, 22))
    assert late.status == "sent"  # its deadline is in quiet hours: it goes before them (F20c)

    clock.freeze(at(21, 22))
    later = await outbox.send(erin, "too late", priority=Priority.NORMAL, deadline=at(21, 23))
    assert await outbox.flush() == 0  # in quiet hours already: morning, as before
    assert outbox.queued(erin.id)[0]["id"] == later.outbox_id


async def test_a_deadline_in_quiet_hours_goes_before_they_start(
    family: SeededFamily, sender: FakeSender
) -> None:
    """F20c: "Michael still needs to put the sheets back on the bed tonight" was due at 11 pm,
    in his quiet hours, with his daily limit used up, so it waited for 8 am and read "Was due
    yesterday". It goes half an hour before quiet hours start instead."""
    outbox = Outbox(family.store, sender, PdaShield(None), LaterBy(timedelta(hours=0)))
    erin = family.store.update_settings(SYSTEM, family.erin.id, daily_limit=0)
    clock.freeze(at(21, 18, 45))
    result = await outbox.send(erin, "sheets", priority=Priority.NORMAL, deadline=at(21, 23))
    assert result.send_after == at(21, 21)
    clock.freeze(at(21, 21, 1))
    assert await outbox.flush() == 1


async def test_dedupe_keys_suppress_repeats(family: SeededFamily, outbox: Outbox, sender) -> None:
    clock.freeze(at(21, 10))
    first = await outbox.send(
        family.erin, "Washer done", priority=Priority.NORMAL, dedupe_key="laundry:12"
    )
    again = await outbox.send(
        family.erin, "Washer done", priority=Priority.NORMAL, dedupe_key="laundry:12"
    )
    assert (first.status, again.status) == ("sent", "duplicate")
    other = await outbox.send(
        family.husband, "Washer done", priority=Priority.NORMAL, dedupe_key="laundry:12"
    )
    assert other.status == "sent"  # dedupe is per member
    clock.advance(timedelta(hours=25))
    assert (
        await outbox.send(
            family.erin, "Washer done", priority=Priority.NORMAL, dedupe_key="laundry:12"
        )
    ).status == "sent"


async def test_failed_sends_are_retried_with_backoff(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 10))
    sender.failures = 1
    result = await outbox.send(family.erin, "Thanks!", priority=Priority.NORMAL)
    assert result.status == "queued"
    assert result.send_after == at(21, 10, 1)
    assert await outbox.flush() == 0
    clock.advance(timedelta(minutes=1))
    assert await outbox.flush() == 1
    assert sender.texts() == ["Thanks!"]


async def test_a_send_that_went_but_timed_out_isnt_sent_again(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    """F49a (bugs #229, #230): during a flaky network the evening routine went four times:
    each send arrived, but its answer didn't come back, and it was tried again."""
    clock.freeze(at(21, 20, 45))
    sender.maybe = 1
    result = await outbox.send(
        family.erin, "Evening routine, still open:\n- Take Meds", priority=Priority.NORMAL
    )
    assert result.status == "sent" and result.message_id is None
    for _ in range(5):
        clock.advance(timedelta(minutes=15))
        await outbox.flush()
    assert sender.texts() == ["Evening routine, still open:\n- Take Meds"]
    row = family.db.one("SELECT * FROM outbox WHERE id = ?", (result.outbox_id,))
    assert row is not None
    assert (row["status"], row["telegram_message_id"], row["last_error"]) == (
        "sent",
        None,
        "TimedOut (maybe sent)",
    )
    assert outbox.sent_today(family.erin.id) == 1


async def test_a_maybe_sent_message_reaches_the_sent_listeners(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 10))
    heard: list[tuple[int, int | None]] = []
    outbox.sent_listeners.append(lambda row, message_id: heard.append((row["id"], message_id)))
    sender.maybe = 1
    result = await outbox.send(family.erin, "Washer done", priority=Priority.NORMAL)
    assert heard == [(result.outbox_id, None)]


async def test_a_failed_reply_is_retried_within_minutes(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    """Someone is waiting on a reply: an hour's backoff left one 90 minutes late."""
    clock.freeze(at(21, 10))
    sender.failures = 4
    result = await outbox.send(family.erin, "Added it.", priority=Priority.REPLY)
    for _ in range(10):
        clock.advance(timedelta(minutes=1))
        await outbox.flush()
    assert sender.texts() == ["Added it."]
    row = family.db.one("SELECT sent_at FROM outbox WHERE id = ?", (result.outbox_id,))
    assert row is not None and datetime.fromisoformat(row["sent_at"]) <= at(21, 10) + timedelta(
        minutes=5
    )


async def test_a_reply_keeps_trying_through_a_longer_outage(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 10))
    sender.failures = 6
    await outbox.send(family.erin, "Added it.", priority=Priority.REPLY)
    for _ in range(12):
        clock.advance(timedelta(minutes=15))
        await outbox.flush()
    assert sender.texts() == ["Added it."]


async def test_a_message_being_sent_isnt_sent_again_by_a_flush(
    family: SeededFamily, sender: FakeSender
) -> None:
    """Idea #8's "saved" reply went out twice: the scheduler's flush ran while the
    reply was still on its way and sent the same row again."""

    class SlowShield(PdaShield):
        def __init__(self) -> None:
            super().__init__(None)
            self.gate = asyncio.Event()

        async def apply(self, text, member, **kwargs):  # type: ignore[no-untyped-def]
            await self.gate.wait()
            return await super().apply(text, member, **kwargs)

    shield = SlowShield()
    outbox = Outbox(family.store, sender, shield)
    clock.freeze(at(21, 10))
    sending = asyncio.create_task(outbox.send(family.erin, "Saved.", priority=Priority.REPLY))
    await asyncio.sleep(0)  # the reply is now waiting on the shield
    flushing = asyncio.create_task(outbox.flush())
    await asyncio.sleep(0)
    shield.gate.set()
    await sending
    assert await flushing == 0
    assert sender.texts() == ["Saved."]


async def test_a_gated_kind_waits_for_one_still_on_its_way(
    family: SeededFamily, sender: FakeSender
) -> None:
    """AR3: a job can be sending while the flush runs, and a gate only sees what was sent:
    two task nudges would have gone one right after the other."""

    class SlowShield(PdaShield):
        def __init__(self) -> None:
            super().__init__(None)
            self.gate = asyncio.Event()

        async def apply(self, text, member, **kwargs):  # type: ignore[no-untyped-def]
            await self.gate.wait()
            return await super().apply(text, member, **kwargs)

    shield = SlowShield()
    outbox = Outbox(family.store, sender, shield)
    outbox.gates["task"] = lambda member, when: None  # nothing it can see
    clock.freeze(at(21, 10))
    first = asyncio.create_task(
        outbox.send(family.erin, "The bins?", priority=Priority.NORMAL, kind="task")
    )
    await asyncio.sleep(0)
    second = await outbox.send(family.erin, "The vet?", priority=Priority.NORMAL, kind="task")
    assert second.status == "queued"
    assert await outbox.flush() == 0
    shield.gate.set()
    assert (await first).status == "sent" and sender.texts() == ["The bins?"]
    assert await outbox.flush() == 1  # its turn


async def test_sending_gives_up_after_five_attempts(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    """F49b: refusals from the channel are given up on; network failures aren't (below)."""
    clock.freeze(at(21, 10))
    sender.refusals = 10
    result = await outbox.send(family.erin, "hello", priority=Priority.NORMAL)
    for _ in range(4):
        clock.advance(timedelta(hours=2))
        await outbox.flush()
    row = family.db.one(
        "SELECT status, attempts, last_error FROM outbox WHERE id = ?", (result.outbox_id,)
    )
    assert row == {"status": "failed", "attempts": 5, "last_error": "RuntimeError"}


async def test_a_network_failure_waits_for_the_network_and_isnt_given_up(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    """F49b (bugs #227, #228): four messages were given up on during a four-hour outage."""
    clock.freeze(at(21, 10))
    sender.failures = 12
    result = await outbox.send(family.erin, "hello", priority=Priority.NORMAL)
    waits = []
    for _ in range(12):
        row = family.db.one("SELECT * FROM outbox WHERE id = ?", (result.outbox_id,))
        assert row is not None and row["status"] == "queued"
        assert row["last_error"] == "ConnectionError (unreachable)"
        waits.append(datetime.fromisoformat(row["send_after"]) - clock.now())
        clock.advance(waits[-1])
        await outbox.flush()
    assert max(waits) == timedelta(minutes=15)
    assert sender.texts() == ["hello"]


async def test_a_message_that_expires_retries_every_two_minutes_at_most(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 17))
    sender.failures = 6
    result = await outbox.send(
        family.erin, "Leave around 5:52 pm.", priority=Priority.NORMAL, kind="travel",
        expires=at(21, 18, 30),
    )  # fmt: skip
    for _ in range(6):
        row = family.db.one("SELECT send_after FROM outbox WHERE id = ?", (result.outbox_id,))
        assert row is not None
        wait = datetime.fromisoformat(row["send_after"]) - clock.now()
        assert wait <= timedelta(minutes=2)
        clock.advance(wait)
        await outbox.flush()
    assert sender.texts() == ["Leave around 5:52 pm."]


async def test_when_a_send_gets_through_whats_waiting_on_the_network_goes_too(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 17))
    sender.failures = 8
    for text in ("one", "two", "three", "four"):
        await outbox.send(family.erin, text, priority=Priority.NORMAL)
    clock.advance(timedelta(minutes=1))
    await outbox.flush()  # all four failed again: next tries 5 minutes off
    reply = await outbox.send(family.erin, "Noted, thanks.", priority=Priority.REPLY)
    assert reply.status == "sent"
    clock.advance(timedelta(seconds=30))
    await outbox.flush()
    assert sender.texts() == ["Noted, thanks.", "one", "two", "three", "four"]


async def test_a_poll_after_the_failure_brings_waiting_messages_forward(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 17))
    sender.last_poll_at = None  # type: ignore[attr-defined]
    sender.failures = 1
    await outbox.send(family.erin, "Leave around 5:52 pm.", priority=Priority.NORMAL)
    clock.advance(timedelta(seconds=30))
    sender.last_poll_at = clock.now() - timedelta(minutes=5)  # type: ignore[attr-defined]
    assert await outbox.flush() == 0  # polled before it failed: not back yet
    sender.last_poll_at = clock.now()  # type: ignore[attr-defined]
    assert await outbox.flush() == 1


async def test_shielding_happens_at_send_time(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 22))
    queued = await outbox.send(
        family.erin,
        "Move the laundry to the dryer.",
        priority=Priority.NORMAL,
        buttons=[Button("Done", "laundry", {"cycle": 3})],
        kind="laundry",
    )
    clock.freeze(at(22, 8))
    await outbox.flush()
    ((_name, text, buttons, kind),) = sender.sent
    assert text == "Up next: move the laundry to the dryer."
    assert buttons == (Button("Done", "laundry", {"cycle": 3}),) and kind == "laundry"
    row = family.db.one("SELECT text, sent_text FROM outbox WHERE id = ?", (queued.outbox_id,))
    assert row == {"text": "Move the laundry to the dryer.", "sent_text": text}


async def test_flush_sends_higher_priorities_first(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 23))
    await outbox.send(family.erin, "low one", priority=Priority.LOW)
    await outbox.send(family.erin, "normal one", priority=Priority.NORMAL)
    clock.freeze(at(22, 8))
    await outbox.flush()
    assert sender.texts() == ["normal one", "low one"]


def test_stored_times_are_utc(family: SeededFamily, outbox: Outbox) -> None:
    clock.freeze(at(21, 22))
    import asyncio

    asyncio.run(outbox.send(family.erin, "x", priority=Priority.NORMAL))
    row = family.db.one("SELECT send_after, created_at FROM outbox")
    assert row is not None
    assert datetime.fromisoformat(row["send_after"]).utcoffset() == timedelta(0)
    assert datetime.fromisoformat(row["send_after"]) == at(22, 8).astimezone(UTC)


async def test_edits_are_shielded_and_failures_are_harmless(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 10))
    assert await outbox.edit(family.erin, 501, "Don't forget the vet.")
    assert sender.edited == [(501, "In case it's handy, there's the vet.", ())]
    sender.failures = 1
    assert not await outbox.edit(family.erin, 501, "anything")


async def test_cancel_withdraws_only_unsent_messages(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(at(21, 23))
    queued = await outbox.send(family.erin, "later", priority=Priority.NORMAL)
    assert queued.outbox_id is not None and outbox.message_id(queued.outbox_id) is None
    assert outbox.cancel(queued.outbox_id)
    clock.freeze(at(22, 9))
    assert await outbox.flush() == 0
    sent = await outbox.send(family.erin, "now", priority=Priority.NORMAL)
    assert sent.outbox_id is not None
    assert not outbox.cancel(sent.outbox_id)
    assert outbox.message_id(sent.outbox_id) == sent.message_id


async def test_busy_times_hold_messages_until_they_end(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    from datetime import time

    from themi.accounts import SYSTEM, BusyTime

    erin = family.store.update_settings(
        SYSTEM, family.erin.id, busy_times=[BusyTime((0, 1, 2, 3, 4), time(9), time(17))]
    )
    clock.freeze(at(21, 10))  # Wednesday morning, at work
    held = await outbox.send(erin, "The washer finished.", priority=Priority.NORMAL)
    assert (held.status, held.send_after) == ("queued", at(21, 17))
    assert (await outbox.send(erin, "Sure, done.", priority=Priority.REPLY)).status == "sent"
    assert (await outbox.send(erin, "Leak!", priority=Priority.URGENT)).status == "sent"
    clock.freeze(at(21, 17))
    assert await outbox.flush() == 1
    assert sender.texts()[-1] == "The washer finished."


async def test_not_before_holds_a_message_until_then(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    from datetime import timedelta

    clock.freeze(at(21, 10))
    later = at(21, 14)
    held = await outbox.send(
        family.erin, "On the list for you.", priority=Priority.NORMAL, not_before=later
    )
    assert (held.status, held.send_after) == ("queued", later)
    reply = await outbox.send(family.erin, "Sure.", priority=Priority.REPLY, not_before=later)
    assert reply.status == "sent"  # replies never wait
    clock.advance(timedelta(hours=4))
    assert await outbox.flush() == 1


async def test_a_refresher_rewrites_or_drops_a_held_message_as_it_goes(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    """F19a (bug #99): a list written in the evening went out after it had gone stale."""
    left = ["the laundry", "the dentist"]
    outbox.refreshers["task_summary"] = lambda member, row: (
        f"Still open: {' and '.join(left)}." if left else None
    )
    clock.freeze(at(21, 22))  # quiet hours: both wait for the morning
    await outbox.send(family.erin, "Still open: x.", priority=Priority.NORMAL, kind="task_summary")
    await outbox.send(family.erin, "The feeders are low.", priority=Priority.NORMAL)
    left.remove("the laundry")
    clock.freeze(at(22, 8))
    assert await outbox.flush() == 2
    assert sender.texts() == ["Still open: the dentist.", "The feeders are low."]
    left.clear()
    clock.freeze(at(22, 22))
    await outbox.send(family.erin, "Still open: x.", priority=Priority.NORMAL, kind="task_summary")
    clock.freeze(at(23, 8))
    assert await outbox.flush() == 0
    assert outbox.queued(family.erin.id) == []


async def test_a_warm_word_for_a_tick_doesnt_count_toward_the_day(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    """F19b: an answer to what they did on the wall, not one of Themi's own messages."""
    clock.freeze(at(21, 9))
    await outbox.send(
        family.erin, "Ticked off on the wall: x.", priority=Priority.NORMAL, kind="praise"
    )
    assert outbox.sent_today(family.erin.id) == 0


async def test_a_reaction_needs_a_sender_that_can_react(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    """CM1b's ✍: a sender without reactions (or one that fails) is said as False."""
    assert not await outbox.react(family.erin, 5, "✍")
    reacted: list[tuple[int, str]] = []

    async def react(member: Member, message_id: int, emoji: str) -> None:
        reacted.append((message_id, emoji))

    sender.react = react  # type: ignore[attr-defined]
    assert await outbox.react(family.erin, 5, "✍") and reacted == [(5, "✍")]

    async def broken(member: Member, message_id: int, emoji: str) -> None:
        raise RuntimeError("telegram said no")

    sender.react = broken  # type: ignore[attr-defined]
    assert not await outbox.react(family.erin, 5, "✍")


class TrayAll:
    """MM2: a tray hook that holds every proactive message, in a tray named by its kind."""

    def __init__(self) -> None:
        self.on = True

    def tray_for(self, member: Member, row: dict, now: datetime) -> str | None:
        return row["kind"] if self.on else None

    def morning_on(self, member: Member) -> bool:
        return self.on


async def test_the_morning_tray_holds_proactive_messages_until_a_tap_releases_them(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    clock.freeze(at(21, 9))
    outbox.tray = TrayAll()
    held = await outbox.send(family.erin, "A dinner idea.", priority=Priority.NORMAL, kind="meal")
    assert held.status == "queued"
    assert (await outbox.send(family.erin, "Leak!", priority=Priority.URGENT)).status == "sent"
    assert (await outbox.send(family.erin, "Sure.", priority=Priority.REPLY)).status == "sent"
    assert await outbox.flush() == 0  # out of the flush while it waits
    assert [r["tray"] for r in outbox.trayed(family.erin.id)] == ["meal"]
    assert outbox.sent_today(family.erin.id) == 1  # the urgent one
    assert await outbox.release(family.erin, "meal") == 1
    assert sender.texts()[-1] == "A dinner idea."
    assert outbox.sent_today(family.erin.id) == 1  # asked for: a reply, not counted
    assert outbox.trayed(family.erin.id) == []


async def test_the_tray_takes_messages_as_they_come_due_and_untray_puts_them_back(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    clock.freeze(at(21, 22))  # quiet hours: it waits for 8 am
    tray = TrayAll()
    outbox.tray = tray
    assert (await outbox.send(family.erin, "Feeders low.", priority=Priority.LOW)).status == (
        "queued"
    )
    assert outbox.trayed(family.erin.id) == []
    clock.freeze(at(22, 8))
    assert await outbox.flush() == 0
    assert len(outbox.trayed(family.erin.id)) == 1
    tray.on = False
    assert outbox.untray(family.erin.id) == 1
    assert await outbox.flush() == 1
    assert sender.texts() == ["Feeders low."]
    assert outbox.sent_today(family.erin.id) == 1  # back in the usual flow: counted


async def test_a_held_message_past_its_expiry_is_dropped(
    family: SeededFamily, outbox: Outbox, sender
) -> None:
    clock.freeze(at(21, 9))
    outbox.tray = TrayAll()
    await outbox.send(
        family.erin, "Today only.", priority=Priority.NORMAL, kind="deal", expires=at(21, 10)
    )
    clock.freeze(at(21, 11))
    assert outbox.trayed(family.erin.id) == []
    assert await outbox.release(family.erin, "deal") == 0
