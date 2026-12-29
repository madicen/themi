"""IN3b: one message that reaches two of a person's inboxes is one message to Themi."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import ERIN, inbox, link, verdict
from themi_google import keys

__all__ = ["inbox"]  # the fixture, shared with the triage scenarios

RENTALS = "erin.rentals@gmail.com"
LEAK: dict[str, Any] = {
    "sender": "PM <pm@rentals.example>",
    "subject": "Leak in unit 2",
    "text": "Call me.",
}
SALE: dict[str, Any] = {
    "sender": "Shop <deals@shop.example>",
    "subject": "20% off",
    "text": "This weekend",
}
SAME = "<1@mail.example>"


@pytest.fixture
async def two(
    scenario: Scenario, inbox: FakeGmail, fake_google: FakeGoogle, site: httpx.AsyncClient
) -> FakeGmail:
    await link(scenario, site, fake_google, "Erin", RENTALS)
    await scenario.run_periodic("gmail.poll")
    return inbox


async def poll(scenario: Scenario) -> list[dict[str, Any]]:
    await scenario.advance(minutes=3)
    await scenario.run_periodic("gmail.poll")
    return scenario.app.db.query(
        "SELECT e.id, a.address, e.copy_of, e.triage_status FROM emails e "
        "JOIN linked_accounts a ON a.id = e.account_id ORDER BY e.id"
    )


async def test_it_is_sorted_and_told_once(scenario: Scenario, two: FakeGmail) -> None:
    for address in (ERIN, RENTALS):
        two.deliver(address, message_id=SAME, **LEAK)
    first, second = await poll(scenario)
    assert first["copy_of"] is None and second["copy_of"] == first["id"]
    scenario.primary.queue_structured(
        {"results": [verdict(first["id"], "urgent", "A leak in unit 2", urgent_kind="property")]}
    )
    await scenario.run_periodic("email.triage")
    await scenario.advance(hours=6)
    await scenario.run_periodic("email.triage")
    told = [t for t in scenario.inbox("Erin") if "A leak in unit 2" in t]
    assert len(told) == 1
    asked = [r for r in scenario.primary.requests if "Leak in unit 2" in r.prompt]
    assert len(asked) == 1 and asked[0].prompt.count("Leak in unit 2") == 1


async def test_archiving_covers_both_and_so_does_undo(scenario: Scenario, two: FakeGmail) -> None:
    ids = [two.deliver(address, message_id=SAME, **SALE) for address in (ERIN, RENTALS)]
    first, _ = await poll(scenario)
    mail = scenario.app.services.get(keys.mail)

    def inboxes() -> list[bool]:
        boxes = (ERIN, RENTALS)
        return [
            "INBOX" in two.mailbox(b).messages[i].labels for b, i in zip(boxes, ids, strict=True)
        ]

    await mail.archive(first["id"])
    assert inboxes() == [False, False]
    await mail.put_back(first["id"])
    assert inboxes() == [True, True]
    await mail.mark_read(first["id"])
    unread = scenario.app.db.query("SELECT in_inbox, unread FROM emails ORDER BY id")
    assert [tuple(r.values()) for r in unread] == [(1, 0), (1, 0)]

    two.fail("modify", 500)  # the first one asked for: nothing is said to be done
    with pytest.raises(Exception, match="500"):
        await mail.archive(first["id"])
    assert inboxes() == [True, True]


async def test_a_copy_dealt_with_by_hand_settles_the_message(
    scenario: Scenario, two: FakeGmail
) -> None:
    two.deliver(ERIN, message_id=SAME, **SALE)
    copy = two.deliver(RENTALS, message_id=SAME, **SALE)
    first, _ = await poll(scenario)
    scenario.primary.queue_structured({"results": [verdict(first["id"], "noise", "A sale")]})
    await scenario.run_periodic("email.triage")
    waiting = "SELECT COUNT(*) FROM pending_actions WHERE status IN ('pending', 'snoozed')"
    assert scenario.app.db.scalar(waiting) == 1
    two.by_hand(RENTALS, copy, remove=["INBOX"])
    await poll(scenario)
    assert scenario.app.db.scalar(waiting) == 0


@pytest.mark.parametrize(
    "other",
    [
        {**LEAK, "sender": "Someone <else@other.example>"},  # an old id to hide behind
        {**LEAK, "subject": "Your password"},
    ],
)
async def test_a_copied_message_id_hides_nothing(
    scenario: Scenario, two: FakeGmail, other: dict[str, Any]
) -> None:
    two.deliver(ERIN, message_id=SAME, **LEAK)
    two.deliver(RENTALS, message_id=SAME, **other)
    rows = await poll(scenario)
    assert [(r["copy_of"], r["triage_status"]) for r in rows] == [(None, "pending")] * 2


async def test_two_peoples_copies_are_never_joined(
    scenario: Scenario, inbox: FakeGmail, fake_google: FakeGoogle, site: httpx.AsyncClient
) -> None:
    await link(scenario, site, fake_google, "Husband", "him@gmail.com")
    await scenario.run_periodic("gmail.poll")
    for address in (ERIN, "him@gmail.com"):
        inbox.deliver(address, message_id=SAME, **LEAK)
    assert [r["copy_of"] for r in await poll(scenario)] == [None, None]


async def test_a_bill_expected_in_the_second_inbox_isnt_called_late(
    scenario: Scenario, two: FakeGmail
) -> None:
    account = scenario.app.store.linked_account_by_address("google", RENTALS)
    assert account is not None
    expected = scenario.app.services.get(keys.expected)
    expected.add(scenario.member("Erin"), account.id, name="the water bill", sender="water.example")
    bill: dict[str, Any] = {
        "sender": "Water <bills@water.example>",
        "subject": "Your bill",
        "text": "$40",
    }
    await scenario.advance(hours=20 * 24)
    for address in (ERIN, RENTALS):
        two.deliver(address, message_id=SAME, **bill)
    await poll(scenario)
    await scenario.advance(hours=14 * 24)  # past a month from the start, not from the bill
    assert await expected.check_overdue() == 0
    await scenario.advance(hours=25 * 24)
    assert await expected.check_overdue() == 1
