"""FD5, FD6: a Safeway order on the wall (the Food deliveries prompts): the note's line on its
delivery day, and (FD6) the groceries card when it's delivered.

Saturday 28 November 2026 in Los Angeles; the wall's bedtime is 11 pm.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from html import unescape
from pathlib import Path

from tests.fixtures.web import web_client
from tests.integration.test_wall_doorstep import (  # noqa: F401  (the fixture)
    LA,
    doorstep,
    local,
    parcels,
    part,
    tap,
    wall,
)
from tests.integration.test_wall_food import food, the_note
from tests.integration.test_wall_screen import frame, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi_google.deliveries import Fact, Parcel
from themi_google.triage import Verdict
from themi_home.wall_alerts import (
    FOOD,
    GROCERIES,
    PARCELS,
    RANK_FOOD,
    RANK_GROCERIES,
    RANK_PARCEL,
    RANK_RUNNING,
    WallAlert,
    food_alerts,
    ranked,
)
from themi_home.wall_view import WallView

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"


def safeway(
    s: Scenario, status: str, at: datetime | None = None, day: int = 28, number: str = "100000001",
) -> Parcel:  # fmt: skip
    found = parcels(s).record(
        s.member("Erin").id,
        Fact(
            shop="Safeway", status=status, at=at or clock.now(), day=local(0, day=day).date(),
            window_start="" if status == "delivered" else "09:00",
            window_end="" if status == "delivered" else "10:00",
            delivered_at=(at or clock.now()) if status == "delivered" else None,
            kind="food", service="Safeway", order_number=number,
        ),
    )  # fmt: skip
    assert found is not None
    return found


# ----- FD5: the note ---------------------------------------------------------------------------


async def test_nothing_the_evening_before(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(22, 4, day=27))
    safeway(wall, "on_the_way")
    assert "Safeway" not in await the_note(wall)


async def test_comes_today_then_on_its_way_then_gone(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(22, 4, day=27))
    safeway(wall, "on_the_way")
    clock.freeze(local(7, 44))
    assert "The Safeway order comes today, 9:00 to 10:00." in await the_note(wall)
    found = WallView(wall.app.services).note()
    assert found is not None and found.why == "Safeway's email says so."
    clock.freeze(local(9, 12))
    safeway(wall, "out_for_delivery")
    assert "The Safeway order is on its way, 9:00 to 10:00." in await the_note(wall)
    clock.freeze(local(9, 45))
    safeway(wall, "delivered", at=local(9, 44))
    assert "Safeway order" not in await the_note(wall)


# ----- FD6: the groceries card -------------------------------------------------------------------


def cards(s: Scenario) -> dict[str, WallAlert]:
    return {a.key: a for a in doorstep(s)}


async def test_one_grocery_order(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(9, 45))
    order = safeway(wall, "delivered", at=local(9, 44))
    (card,) = doorstep(wall)
    assert (card.key, card.label, card.numerals, card.title, card.sub) == (
        GROCERIES, "At the front door", "Groceries are here!", "From Safeway", "Delivered at 9:44.",
    )  # fmt: skip
    assert card.sound == "parcel" and card.sound_key == f"groceries-{order.id}"
    assert card.rank == RANK_GROCERIES and card.scene == "doorstep"
    assert [b.label for b in card.buttons] == ["Got it", "Not there"]
    async with web_client(wall) as client:
        await frame(wall, client)
        html = unescape(words(await part(wall, client)))
        assert "Groceries are here!" in html and "From Safeway" in html
        assert "Delivered at 9:44." in html and "Breakfast" not in html


async def test_two_grocery_orders_are_rows(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(10, 30))
    safeway(wall, "delivered", at=local(9, 44))
    safeway(wall, "delivered", at=local(10, 26), number="100000002")
    (card,) = doorstep(wall)
    assert card.key == GROCERIES and [(r.name, r.line) for r in card.rows] == [
        ("From Safeway", "Delivered at 9:44."),
        ("From Safeway", "Delivered at 10:26."),
    ]
    assert [b.label for b in card.buttons] == ["Got them both"]


async def test_groceries_and_dinner_are_two_cards(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(18, 20))
    groceries = safeway(wall, "delivered", at=local(18, 12))
    dinner = food(wall, at=local(18, 18))
    assert list(cards(wall)) == [FOOD, GROCERIES]  # dinner first
    async with web_client(wall) as client:
        await frame(wall, client)
        await tap(wall, client, GROCERIES, "got_it")
    assert list(cards(wall)) == [FOOD]
    got = parcels(wall).get(groceries.id)
    assert got is not None and got.collected_at is not None
    kept = parcels(wall).get(dinner.id)
    assert kept is not None and kept.collected_at is None


async def test_it_goes_after_two_hours(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(9, 45))
    safeway(wall, "delivered", at=local(9, 44))
    clock.freeze(local(11, 43))
    assert list(cards(wall)) == [GROCERIES]
    clock.freeze(local(11, 45))
    assert doorstep(wall) == []


async def test_a_delivery_while_the_wall_sleeps_never_shows(wall: Scenario) -> None:  # noqa: F811
    safeway(wall, "delivered", at=local(23, 30, day=27))
    clock.freeze(local(23, 45, day=27))
    assert doorstep(wall) == []


async def test_each_delivery_chirps(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(9, 45))
    first = safeway(wall, "delivered", at=local(9, 44))
    (one,) = doorstep(wall)
    clock.freeze(local(10, 1))
    second = safeway(wall, "delivered", at=local(10, 0), number="100000002")
    (two,) = doorstep(wall)
    assert (one.sound_key, two.sound_key) == (f"groceries-{first.id}", f"groceries-{second.id}")


def test_it_ranks_after_food_and_above_a_running_timer() -> None:
    now = local(18, 20)

    def card(key: str, kind: str, rank: int) -> WallAlert:
        return WallAlert(
            key=key, kind=kind, state="x", label="", title="", numerals="", sub="",  # type: ignore[arg-type]
            detail="", ends_at=now + timedelta(minutes=5), rank=rank,
        )  # fmt: skip

    def order(service: str) -> Parcel:
        return Parcel(
            1 if service == "Safeway" else 2, 1, "", "", "Safeway", "delivered", None, "", "",
            "", now, "", "email", now, kind="food", service=service,
        )  # fmt: skip

    meal, bags = food_alerts([order("DoorDash"), order("Safeway")], [], now, LA, told={})
    assert (meal.key, bags.key) == (FOOD, GROCERIES)
    assert RANK_FOOD < RANK_GROCERIES < RANK_RUNNING < RANK_PARCEL
    running = card("timer:2", "kitchen", RANK_RUNNING)
    box = card(PARCELS, "parcel", RANK_PARCEL)
    assert [a.key for a in ranked([running, box, bags])] == [GROCERIES, "timer:2"]
    assert [a.key for a in ranked([bags, running, meal])] == [FOOD, GROCERIES]


async def test_no_items_total_address_or_order_number_on_the_card(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(9, 45))
    row = {
        "id": 1,
        "tracking": "[]",
        "from_address": "safeway@p.safeway.com",
        "subject": "Your order has been delivered!",
        "body_text": (FIXTURES / "safeway_delivered.txt").read_text(),
        "received_at": local(9, 44).isoformat(),
    }
    said = Verdict(1, "receipt", None, False, "Safeway receipt, $212.60", "")
    await parcels(wall).on_verdict(wall.member("Erin"), None, row, said)  # type: ignore[arg-type]
    async with web_client(wall) as client:
        await frame(wall, client)
        html = await part(wall, client)
    assert "Groceries are here!" in html
    for private in ("Tomatoes", "1.50", "212.60", "Main St", "100000001", "Alex", "Points"):
        assert private not in html
