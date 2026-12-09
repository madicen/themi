"""FD5: a Safeway order from its four emails (placed, ready, on its way, delivered) is one
food order, tied together by its order number. Erin's order of Tuesday 3 November 2026 in
Los Angeles, 9:00 to 10:00, delivered at 9:44."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from tests.fakes.modules import bare_services
from tests.fixtures.family import SeededFamily
from themi import clock
from themi_google.deliveries import Deliveries, Fact
from themi_google.triage import Verdict

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"
DAY = date(2026, 11, 3)
SENDER = "safeway@p.safeway.com"
PLACED = ("Your delivery order has been placed.", "safeway_placed.txt", "2026-11-03T06:04:52+00:00")
READY = ("Your delivery order is ready!", "safeway_ready.txt", "2026-11-03T15:44:28+00:00")
ON_ITS_WAY = (
    "Your Safeway order is on its way", "safeway_on_its_way.txt", "2026-11-03T17:12:54+00:00",
)  # fmt: skip
DELIVERED = ("Your order has been delivered!", "safeway_delivered.txt", "2026-11-03T17:44:23+00:00")
AT_944 = datetime(2026, 11, 3, 17, 44, tzinfo=UTC)  # 9:44 am in Los Angeles


@pytest.fixture
def parcels(family: SeededFamily) -> Deliveries:
    clock.freeze(datetime(2026, 11, 3, 18, 0, tzinfo=UTC))
    return Deliveries(bare_services(family.store))


def email(
    which: tuple[str, str, str], number: str = "100000001", received: str | None = None
) -> dict:
    subject, fixture, at = which
    return {
        "id": 1,
        "tracking": "[]",
        "from_address": SENDER,
        "subject": subject,
        "body_text": (FIXTURES / fixture).read_text().replace("100000001", number),
        "received_at": received or at,
    }


def verdict(*parcels: dict) -> Verdict:
    return Verdict(1, "receipt", None, False, "", "", parcels=parcels)


def model_parcel(food: bool) -> dict[str, str]:
    return {"shop": "Safeway", "tracking": "", "date": "", "status": "delivered",
            "problem": "", "food": "1" if food else ""}  # fmt: skip


async def read(parcels: Deliveries, family: SeededFamily, *emails: dict) -> None:
    for e in emails:
        await parcels.on_verdict(family.erin, None, e, verdict())  # type: ignore[arg-type]


async def test_the_four_emails_are_one_order(parcels: Deliveries, family: SeededFamily) -> None:
    await read(parcels, family, email(PLACED))
    [order] = parcels.parcels(kind="food")
    assert (order.shop, order.service, order.status, order.expected_day) == (
        "Safeway", "Safeway", "on_the_way", DAY,
    )  # fmt: skip
    assert (order.window_start, order.window_end, order.order_number) == (
        "09:00", "10:00", "100000001",
    )  # fmt: skip
    assert order.number == ""  # never a tracking number for PT5 or PD3 to look up
    await read(parcels, family, email(READY))
    assert parcels.get(order.id).status == "on_the_way"  # type: ignore[union-attr]
    await read(parcels, family, email(ON_ITS_WAY))
    assert parcels.get(order.id).status == "out_for_delivery"  # type: ignore[union-attr]
    await read(parcels, family, email(DELIVERED))
    [same] = parcels.parcels(kind="food")
    assert same.id == order.id and same.status == "delivered" and same.delivered_at == AT_944
    assert same.member_id == family.erin.id


async def test_read_out_of_order_still_one_delivered_order(
    parcels: Deliveries, family: SeededFamily
) -> None:
    await read(parcels, family, email(DELIVERED), email(PLACED), email(ON_ITS_WAY), email(READY))
    [order] = parcels.parcels(kind="food")
    assert order.status == "delivered" and order.delivered_at == AT_944
    assert order.expected_day == DAY


async def test_a_later_ready_doesnt_undo_on_its_way(
    parcels: Deliveries, family: SeededFamily
) -> None:
    await read(parcels, family, email(PLACED), email(ON_ITS_WAY), email(READY))
    [order] = parcels.parcels(kind="food")
    assert order.status == "out_for_delivery"


async def test_two_orders_on_one_day_are_two(parcels: Deliveries, family: SeededFamily) -> None:
    await read(parcels, family, email(PLACED), email(PLACED, number="100000002"))
    await read(parcels, family, email(DELIVERED, number="100000002"))
    orders = sorted((p.order_number, p.status) for p in parcels.parcels(kind="food"))
    assert orders == [("100000001", "on_the_way"), ("100000002", "delivered")]


async def test_safeway_and_doordash_on_one_day_are_two(
    parcels: Deliveries, family: SeededFamily
) -> None:
    await read(parcels, family, email(PLACED))
    parcels.record(
        family.erin.id,
        Fact(shop="Safeway", status="delivered", at=AT_944, kind="food", service="DoorDash"),
    )  # a DoorDash order from a shop of the same name
    await read(parcels, family, email(DELIVERED))
    orders = sorted((p.service, p.status) for p in parcels.parcels(kind="food"))
    assert orders == [("DoorDash", "delivered"), ("Safeway", "delivered")]


async def test_the_models_parcels_from_safeway_are_dropped(
    parcels: Deliveries, family: SeededFamily
) -> None:
    rating = {**email(DELIVERED), "subject": "Your recent Safeway online order #100000001"}
    for said in (verdict(model_parcel(food=True)), verdict(model_parcel(food=False))):
        await parcels.on_verdict(family.erin, None, rating, said)  # type: ignore[arg-type]
    assert parcels.parcels(kind=None) == []
    # and for an order email, the rule's one row, not the model's as well
    said = verdict(model_parcel(food=True), model_parcel(food=False))
    await parcels.on_verdict(family.erin, None, email(DELIVERED), said)  # type: ignore[arg-type]
    assert [(p.kind, p.service) for p in parcels.parcels(kind=None)] == [("food", "Safeway")]


async def test_an_order_placed_days_ahead_is_kept_until_the_day_after(
    parcels: Deliveries, family: SeededFamily
) -> None:
    clock.freeze(datetime(2026, 10, 28, 18, 0, tzinfo=UTC))
    await read(parcels, family, email(PLACED, received="2026-10-28T18:00:00+00:00"))
    clock.freeze(datetime(2026, 11, 4, 19, 0, tzinfo=UTC))  # the day after, at 11 am
    parcels.record(family.erin.id, Fact(shop="Chewy", status="on_the_way", at=clock.now(),
                                        day=DAY + timedelta(days=3)))  # fmt: skip
    assert len(parcels.parcels(kind="food")) == 1
    clock.freeze(datetime(2026, 11, 5, 19, 0, tzinfo=UTC))
    parcels.record(family.erin.id, Fact(shop="Chewy", status="on_the_way", at=clock.now(),
                                        day=DAY + timedelta(days=3)))  # fmt: skip
    assert parcels.parcels(kind="food") == []


async def test_on_its_way_only_on_its_day(parcels: Deliveries, family: SeededFamily) -> None:
    await read(parcels, family, email(PLACED))
    evening_before = datetime(2026, 11, 3, 6, 10, tzinfo=UTC)  # 10:10 pm on the 2nd
    assert parcels.food_on_the_way(evening_before) == []
    morning = datetime(2026, 11, 3, 15, 0, tzinfo=UTC)  # 7 am
    assert [p.shop for p in parcels.food_on_the_way(morning)] == ["Safeway"]
    await read(parcels, family, email(ON_ITS_WAY))
    [order] = parcels.food_on_the_way(datetime(2026, 11, 3, 17, 15, tzinfo=UTC))
    assert order.status == "out_for_delivery"
    await read(parcels, family, email(DELIVERED))
    assert parcels.food_on_the_way(datetime(2026, 11, 3, 17, 50, tzinfo=UTC)) == []


async def test_the_order_never_reaches_the_parcels_readers(
    parcels: Deliveries, family: SeededFamily
) -> None:
    await read(parcels, family, email(PLACED), email(DELIVERED))
    assert parcels.parcels() == [] and parcels.news(DAY) == [] and parcels.on(DAY) == []
    assert parcels.morning_line(family.erin.id, DAY) is None
