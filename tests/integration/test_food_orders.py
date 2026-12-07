"""FD1: a food order (DoorDash and the like) is a parcel of its own kind, from the drop-off
email, and nothing shows it yet (FD2 gives the wall its card)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from tests.fakes.modules import bare_services
from tests.fixtures.family import SeededFamily
from themi import clock
from themi_google.deliveries import Deliveries, Fact
from themi_google.triage import Verdict

NOW = datetime(2026, 12, 6, 2, 18, tzinfo=UTC)  # 6:18 pm in Los Angeles, Saturday 5 December
TODAY = date(2026, 12, 5)
DROP_OFF = "Details of your no-contact delivery from Chipotle Mexican Grill"


@pytest.fixture
def parcels(family: SeededFamily) -> Deliveries:
    clock.freeze(NOW)
    return Deliveries(bare_services(family.store))


def email(sender: str, subject: str, hours: float = 0) -> dict:
    return {
        "id": 1,
        "tracking": "[]",
        "from_address": sender,
        "subject": subject,
        "received_at": (NOW + timedelta(hours=hours)).isoformat(),
    }


def verdict(*parcels: dict) -> Verdict:
    return Verdict(1, "receipt", None, False, "", "", parcels=parcels)


def parcel(shop: str, status: str = "delivered", food: bool = True) -> dict[str, str]:
    return {
        "shop": shop,
        "tracking": "",
        "date": "",
        "status": status,
        "problem": "",
        "food": "1" if food else "",
    }


async def test_doordashs_drop_off_is_a_delivered_food_order(
    parcels: Deliveries, family: SeededFamily
) -> None:
    await parcels.on_verdict(family.erin, None, email("no-reply@doordash.com", DROP_OFF), verdict())  # type: ignore[arg-type]
    [order] = parcels.parcels(kind="food")
    assert (order.shop, order.status, order.kind, order.service) == (
        "Chipotle Mexican Grill",
        "delivered",
        "food",
        "DoorDash",
    )
    assert order.delivered_at == NOW and order.expected_day == TODAY
    assert order.member_id == family.erin.id and order.number == ""


async def test_the_models_parcel_for_the_drop_off_isnt_a_second(
    parcels: Deliveries, family: SeededFamily
) -> None:
    said = verdict(parcel("Chipotle", food=True), parcel("Chipotle Mexican Grill", food=False))
    await parcels.on_verdict(family.erin, None, email("no-reply@doordash.com", DROP_OFF), said)  # type: ignore[arg-type]
    assert [p.shop for p in parcels.parcels(kind=None)] == ["Chipotle Mexican Grill"]


async def test_another_service_counts_by_the_models_word(
    parcels: Deliveries, family: SeededFamily
) -> None:
    uber = email("noreply@uber.com", "Your Uber Eats order has been delivered")
    await parcels.on_verdict(family.erin, None, uber, verdict(parcel("Thai Place")))  # type: ignore[arg-type]
    [order] = parcels.parcels(kind="food")
    assert (order.shop, order.status, order.service) == ("Thai Place", "delivered", "Uber Eats")


async def test_food_from_anyone_else_or_not_yet_delivered_is_nothing(
    parcels: Deliveries, family: SeededFamily
) -> None:
    shop = email("orders@thaiplace.example", "Your order has been delivered")
    await parcels.on_verdict(family.erin, None, shop, verdict(parcel("Thai Place")))  # type: ignore[arg-type]
    uber = email("noreply@uber.com", "Your order is on its way")
    await parcels.on_verdict(family.erin, None, uber, verdict(parcel("Thai Place", "on_the_way")))  # type: ignore[arg-type]
    assert parcels.parcels(kind=None) == []


def test_food_and_parcels_never_join(parcels: Deliveries, family: SeededFamily) -> None:
    erin = family.erin.id
    parcels.record(
        erin, Fact(shop="Chipotle Mexican Grill", status="delivered", at=NOW, kind="food")
    )
    parcels.record(  # a carrier's parcel takes in the day's only numberless parcel, not food
        erin,
        Fact(shop="UPS", status="delivered", at=NOW, number="1Z5R89390357567127",
             carriers=("ups",), day=TODAY),
    )  # fmt: skip
    kinds = sorted((p.kind, p.shop) for p in parcels.parcels(kind=None))
    assert kinds == [("food", "Chipotle Mexican Grill"), ("parcel", "UPS")]
    # and a shop's numberless parcel never joins a food order of the same name
    parcels.record(erin, Fact(shop="Chipotle Mexican Grill", status="delivered", at=NOW))
    assert len(parcels.parcels(kind=None)) == 3


async def test_nothing_shows_a_food_order_yet(parcels: Deliveries, family: SeededFamily) -> None:
    await parcels.on_verdict(family.erin, None, email("no-reply@doordash.com", DROP_OFF), verdict())  # type: ignore[arg-type]
    assert parcels.parcels() == []  # every reader's list: the chat answer, the wall's
    assert parcels.news(TODAY) == [] and parcels.on(TODAY) == []
    assert parcels.morning_line(family.erin.id, TODAY) is None
    assert parcels.at_the_door(NOW - timedelta(hours=1), NOW + timedelta(minutes=1)) == []


async def test_an_old_drop_off_read_again_is_never_kept(
    parcels: Deliveries, family: SeededFamily
) -> None:
    old = email("no-reply@doordash.com", DROP_OFF, hours=-24 * 20)  # PD1's month read again
    await parcels.on_verdict(family.erin, None, old, verdict())  # type: ignore[arg-type]
    assert parcels.parcels(kind=None) == []


async def test_a_food_order_goes_the_day_after(parcels: Deliveries, family: SeededFamily) -> None:
    await parcels.on_verdict(family.erin, None, email("no-reply@doordash.com", DROP_OFF), verdict())  # type: ignore[arg-type]
    clock.advance(timedelta(days=1, minutes=1))
    friday = TODAY + timedelta(days=3)
    parcels.record(
        family.erin.id, Fact(shop="Chewy", status="on_the_way", at=clock.now(), day=friday)
    )
    assert [p.shop for p in parcels.parcels(kind=None)] == ["Chewy"]
