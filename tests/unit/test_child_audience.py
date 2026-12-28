"""KM4: the child audience in the outbox. Nothing reaches a child by accident, and what's
about her goes to her guardians."""

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from tests.fixtures.family import SeededFamily, adults
from tests.unit.test_outbox import FakeSender
from themi import clock
from themi.channels.outbox import Outbox, Priority
from themi.channels.pda import PdaShield

PACIFIC = ZoneInfo("America/Los_Angeles")
BORN = date(2026, 8, 14)


@pytest.fixture
def sender() -> FakeSender:
    return FakeSender()


@pytest.fixture
def outbox(family: SeededFamily, sender: FakeSender) -> Outbox:
    return Outbox(family.store, sender, PdaShield(None))


async def test_a_kind_that_isnt_child_safe_is_refused_and_logged_without_its_text(
    frozen_clock: datetime,
    family: SeededFamily,
    outbox: Outbox,
    sender: FakeSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    allie = family.store.create_child(
        family.erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(family.store)
    )
    child = family.store.get_member(allie.id)
    assert child.is_child
    with caplog.at_level(logging.INFO, logger="themi.channels.outbox"):
        result = await outbox.send(child, "secret words", priority=Priority.URGENT, kind="chat")
    assert result.status == "refused" and result.outbox_id is None
    assert "not a child-safe kind" in caplog.text
    assert "secret words" not in caplog.text
    assert sender.sent == []
    assert family.store.db.query("SELECT id FROM outbox") == []
    assert await outbox.send_photo(child, b"png", "a caption") is None


async def test_a_child_safe_kind_is_still_refused_while_she_has_no_channel(
    frozen_clock: datetime,
    family: SeededFamily,
    outbox: Outbox,
    sender: FakeSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    outbox.child_safe.add("chore_tick")
    allie = family.store.create_child(
        family.erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(family.store)
    )
    child = family.store.get_member(allie.id)
    with caplog.at_level(logging.INFO, logger="themi.channels.outbox"):
        result = await outbox.send(child, "well done", priority=Priority.URGENT, kind="chore_tick")
    assert result.status == "refused"
    assert "no channel" in caplog.text
    assert sender.sent == []


async def test_send_about_reaches_both_guardians_through_quiet_hours(
    family: SeededFamily, outbox: Outbox, sender: FakeSender
) -> None:
    clock.freeze(datetime(2026, 10, 21, 23, 0, tzinfo=PACIFIC))  # Erin and him both quiet
    allie = family.store.create_child(
        family.erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(family.store)
    )
    results = await outbox.send_about(
        allie.id, "Allie's 2-month checkup is tomorrow.", priority=Priority.NORMAL, kind="child"
    )
    assert [r.status for r in results] == ["queued", "queued"]
    assert all(r.send_after is not None and r.send_after > clock.now() for r in results)
    assert sender.sent == []
    clock.freeze(datetime(2026, 10, 22, 9, 30, tzinfo=PACIFIC))
    await outbox.flush()
    assert sorted(name for name, *_ in sender.sent) == ["Erin", "Husband"]
