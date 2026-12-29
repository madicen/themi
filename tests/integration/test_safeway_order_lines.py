"""SG1: Safeway orders kept from their emails: one row per order number, the latest stage's
lines, read once, and the catch-up job for mail never read (history only)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.fakes.modules import bare_services
from tests.fixtures.family import SeededFamily
from themi import clock
from themi.accounts.store import SYSTEM
from themi.storage.migrations import apply_track
from themi.storage.secrets import Secret
from themi_google.triage import Verdict
from themi_home.safeway import SafewayModule
from themi_home.safeway_orders import Order, SafewayOrders

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"
SENDER = "safeway@p.safeway.com"
FULL = (FIXTURES / "safeway_receipt_full.txt").read_text()
PLACED = (FIXTURES / "safeway_placed.txt").read_text().replace("100000001", "100000003")


@pytest.fixture
def orders(family: SeededFamily) -> SafewayOrders:
    clock.freeze(datetime(2026, 12, 9, 4, 0, tzinfo=UTC))
    assert SafewayModule.migrations is not None
    apply_track(family.db, "safeway", SafewayModule.migrations)
    return SafewayOrders(bare_services(family.store))


def email(
    email_id: int, subject: str, body: str, at: str = "2026-12-09T03:12:49+00:00"
) -> dict[str, Any]:
    return {"id": email_id, "from_address": SENDER, "subject": subject, "body_text": body,
            "received_at": at, "initial": 0}  # fmt: skip


async def hear(orders: SafewayOrders, family: SeededFamily, row: dict[str, Any]) -> None:
    verdict = Verdict(row["id"], "receipt", None, False, "", "")
    await orders.on_verdict(family.erin, None, row, verdict)  # type: ignore[arg-type]


def kinds(orders: SafewayOrders, number: str = "100000003") -> list[tuple[str, str, int]]:
    order = orders.order(number)
    assert order is not None
    return [(line.kind, line.product_name, line.qty) for line in orders.lines(order)]


async def test_a_delivered_email_keeps_its_lines_substitutes_and_missing(
    orders: SafewayOrders, family: SeededFamily
) -> None:
    await hear(orders, family, email(1, "Your order has been delivered!", FULL))
    order = orders.order("100000003")
    assert order is not None and order.stage == "delivered" and not order.history_only
    assert order.member_id == family.erin.id
    lines = kinds(orders)
    assert ("bought", "O Organics Tofu Extra Firm - 14 Oz", 2) in lines
    assert ("substitute", "Azumaya Tofu Extra Firm - 14 Oz", 2) in lines
    assert ("missing", "Amy's Vegan Spinach Ravioli Bowl - 9 Oz", 1) in lines
    assert sum(q for k, _, q in lines if k != "missing") == 46
    sub = next(line for line in orders.lines(order) if line.kind == "substitute")
    assert sub.ordered_name == "O Organics Tofu Extra Firm - 14 Oz"


async def test_a_later_stage_replaces_and_an_earlier_one_changes_nothing(
    orders: SafewayOrders, family: SeededFamily
) -> None:
    await hear(orders, family, email(1, "Your delivery order has been placed.", PLACED,
                                     "2026-12-08T23:46:17+00:00"))  # fmt: skip
    assert len(kinds(orders)) == 2
    await hear(orders, family, email(2, "Your receipt", FULL, "2026-12-09T02:26:49+00:00"))
    assert len(kinds(orders)) == 25
    await hear(orders, family, email(3, "Your delivery order has been placed.", PLACED))
    assert len(kinds(orders)) == 25
    order = orders.order("100000003")
    assert order is not None and order.stage == "picked"
    assert orders.db.query("SELECT COUNT(*) n FROM safeway_orders")[0]["n"] == 1


async def test_placed_read_after_delivery_only_fills_in_when_it_was_placed(
    orders: SafewayOrders, family: SeededFamily
) -> None:
    await hear(orders, family, email(1, "Your order has been delivered!", FULL))
    await hear(orders, family, email(2, "Your delivery order has been placed.", PLACED,
                                     "2026-12-08T23:46:17+00:00"))  # fmt: skip
    order = orders.order("100000003")
    assert order is not None and order.stage == "delivered"
    assert order.placed_at == datetime(2026, 12, 8, 23, 46, 17, tzinfo=UTC)
    assert len(kinds(orders)) == 25


async def test_other_subjects_and_senders_make_nothing(
    orders: SafewayOrders, family: SeededFamily
) -> None:
    await hear(orders, family, email(1, "Your Safeway order is on its way", FULL))
    await hear(orders, family, email(2, "Your recent Safeway online order #100000003", FULL))
    other = email(3, "Your order has been delivered!", FULL) | {"from_address": "x@notsafeway.com"}
    await hear(orders, family, other)
    assert orders.orders() == []


async def test_each_email_is_read_once_and_listeners_hear_changes(
    orders: SafewayOrders, family: SeededFamily
) -> None:
    heard: list[Order] = []

    async def listener(order: Order, member: object) -> None:
        heard.append(order)

    orders.listeners.append(listener)
    row = email(1, "Your order has been delivered!", FULL)
    await hear(orders, family, row)
    await hear(orders, family, row)
    assert [o.stage for o in heard] == ["delivered"]


async def test_the_first_syncs_emails_are_history_only(
    orders: SafewayOrders, family: SeededFamily
) -> None:
    await hear(orders, family, email(1, "Your order has been delivered!", FULL) | {"initial": 1})
    order = orders.order("100000003")
    assert order is not None and order.history_only


async def test_catch_up_reads_stored_mail_never_read_as_history(
    orders: SafewayOrders, family: SeededFamily
) -> None:
    account = family.store.add_linked_account(
        SYSTEM, family.erin.id, "google", "erin@gmail.com", Secret("1//refresh")
    )
    for gmail_id, subject, body, at in (
        ("g1", "Your delivery order has been placed.", PLACED, "2026-12-08T23:46:17+00:00"),
        ("g2", "Your order has been delivered!", FULL, "2026-12-09T03:12:49+00:00"),
        ("g3", "One-time verification code", "123456", "2026-12-09T03:13:00+00:00"),
    ):
        family.db.execute(
            "INSERT INTO emails (account_id, service_id, thread_id, from_address, subject, "
            "body_text, received_at, created_at) VALUES (?, ?, 't', ?, ?, ?, ?, ?)",
            (account.id, gmail_id, SENDER, subject, body, at, at),
        )
    assert await orders.catch_up() == 2  # placed, then delivered
    order = orders.order("100000003")
    assert order is not None and order.stage == "delivered" and order.history_only
    assert await orders.catch_up() == 0
    assert orders.db.query("SELECT COUNT(*) n FROM safeway_order_emails")[0]["n"] == 3
