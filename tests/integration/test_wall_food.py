"""FD2: the wall's food card (the Food deliveries prompts): Themi out of the front door when
a DoorDash order (or the like) is dropped off, apart from the parcels' card.

Saturday 28 November 2026 in Los Angeles; the wall's bedtime is 11 pm.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from html import unescape
from pathlib import Path

from tests.fixtures.web import web_client
from tests.integration.test_wall_doorstep import (  # noqa: F401  (the fixture)
    LA,
    deliver,
    doorstep,
    local,
    parcels,
    part,
    tap,
    wall,
)
from tests.integration.test_wall_screen import frame, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi_google.deliveries import Fact, Parcel
from themi_google.triage import Verdict
from themi_home.wall_alerts import (
    FOOD,
    PARCELS,
    RANK_FOOD,
    RANK_LEAVE,
    RANK_PARCEL,
    RANK_RUNNING,
    RANK_UP,
    WallAlert,
    food_alerts,
    ranked,
)
from themi_home.wall_view import WallView

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"


def food(
    s: Scenario, shop: str = "Chipotle Mexican Grill", at: datetime | None = None,
    service: str = "DoorDash",
) -> Parcel:  # fmt: skip
    found = parcels(s).record(
        s.member("Erin").id,
        Fact(shop=shop, status="delivered", at=at or clock.now(), kind="food", service=service),
    )
    assert found is not None
    return found


def cards(s: Scenario) -> dict[str, WallAlert]:
    return {a.key: a for a in doorstep(s)}


async def test_one_order_at_dinner(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(18, 19))
    order = food(wall, at=local(18, 18))
    (card,) = doorstep(wall)
    assert (card.key, card.label, card.numerals, card.title, card.sub) == (
        FOOD,
        "At the front door",
        "Dinner's here!",
        "From Chipotle Mexican Grill",
        "Dropped off at 6:18.",
    )
    assert card.sound == "parcel" and card.sound_key == f"food-{order.id}"
    assert [b.label for b in card.buttons] == ["Got it", "Not there"]
    async with web_client(wall) as client:
        await frame(wall, client)
        html = unescape(words(await part(wall, client)))
        assert "Dinner's here!" in html and "From Chipotle Mexican Grill" in html
        assert "Dropped off at 6:18." in html and "Not there" in html


async def test_lunch_and_breakfast_by_the_hour(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(12, 11))
    food(wall, "Sweetgreen", local(12, 10))
    assert doorstep(wall)[0].numerals == "Lunch is here!"
    clock.freeze(local(10, 31, day=29))
    food(wall, "Bagel Place", local(10, 30, day=29))
    assert doorstep(wall)[0].numerals == "Breakfast's here!"


async def test_two_orders_are_rows(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(18, 30))
    food(wall, "Chipotle Mexican Grill", local(18, 18))
    food(wall, "Sweetgreen", local(18, 25))
    (card,) = doorstep(wall)
    assert [(r.name, r.line) for r in card.rows] == [
        ("From Chipotle Mexican Grill", "Dropped off at 6:18."),
        ("From Sweetgreen", "Dropped off at 6:25."),
    ]
    assert [b.label for b in card.buttons] == ["Got them both"]
    assert all(r.button is not None and r.button.label == "Not there" for r in card.rows)


async def test_food_and_a_parcel_are_two_cards(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(18, 20))
    box = deliver(wall, at=local(15, 42))
    order = food(wall, at=local(18, 18))
    assert list(cards(wall)) == [FOOD, PARCELS]  # food first
    async with web_client(wall) as client:
        await frame(wall, client)
        await tap(wall, client, FOOD, "got_it")
    assert list(cards(wall)) == [PARCELS]
    got = parcels(wall).get(order.id)
    assert got is not None and got.collected_at is not None
    kept = parcels(wall).get(box.id)
    assert kept is not None and kept.collected_at is None


async def test_it_goes_after_two_hours(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(18, 19))
    food(wall, at=local(18, 18))
    clock.freeze(local(20, 17))
    assert list(cards(wall)) == [FOOD]
    clock.freeze(local(20, 19))
    assert doorstep(wall) == []


async def test_a_drop_off_while_the_wall_sleeps_never_shows(wall: Scenario) -> None:  # noqa: F811
    food(wall, "Late Pizza", local(23, 30, day=27))  # after bedtime
    clock.freeze(local(23, 45, day=27))
    assert doorstep(wall) == []
    wake = datetime.combine(local(0).date(), WallView(wall.app.services).morning(), LA)
    food(wall, "Early Bagels", wake - timedelta(minutes=10))  # before the wake
    clock.freeze(wake + timedelta(minutes=5))
    assert doorstep(wall) == []  # neither: cold food at the wake helps nobody


async def test_each_arrival_chirps(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(18, 19))
    first = food(wall, at=local(18, 18))
    (one,) = doorstep(wall)
    clock.freeze(local(18, 26))
    second = food(wall, "Sweetgreen", local(18, 25))
    (two,) = doorstep(wall)
    assert (one.sound_key, two.sound_key) == (f"food-{first.id}", f"food-{second.id}")


def test_it_ranks_under_leaving_and_a_timer_thats_up() -> None:
    now = local(18, 20)

    def card(key: str, kind: str, rank: int) -> WallAlert:
        return WallAlert(
            key=key, kind=kind, state="x", label="", title="", numerals="", sub="",  # type: ignore[arg-type]
            detail="", ends_at=now + timedelta(minutes=5), rank=rank,
        )  # fmt: skip

    order = Parcel(
        1, 1, "", "", "Chipotle Mexican Grill", "delivered", None, "", "", "", now, "", "email",
        now, kind="food", service="DoorDash",
    )  # fmt: skip
    (dinner,) = food_alerts([order], [], now, LA, told={})
    assert dinner.rank == RANK_FOOD
    assert RANK_UP < RANK_LEAVE < RANK_FOOD < RANK_RUNNING < RANK_PARCEL
    up, leave = card("timer:1", "kitchen", RANK_UP), card("leave:1", "leave", RANK_LEAVE)
    running = card("timer:2", "kitchen", RANK_RUNNING)
    box = card(PARCELS, "parcel", RANK_PARCEL)
    assert [a.key for a in ranked([running, box, dinner])] == [FOOD, "timer:2"]
    assert [a.key for a in ranked([dinner, leave, running])] == ["leave:1", FOOD]
    assert [a.key for a in ranked([dinner, up, leave])] == ["timer:1", "leave:1"]


async def test_no_dasher_total_or_address_on_the_card(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(18, 19))
    row = {
        "id": 1,
        "tracking": "[]",
        "from_address": "no-reply@doordash.com",
        "subject": "Details of your no-contact delivery from Chipotle Mexican Grill",
        "body_text": (FIXTURES / "doordash_dropoff.txt").read_text(),
        "received_at": local(18, 18).isoformat(),
    }
    said = Verdict(1, "receipt", None, False, "DoorDash receipt, $53.36", "")
    await parcels(wall).on_verdict(wall.member("Erin"), None, row, said)  # type: ignore[arg-type]
    async with web_client(wall) as client:
        await frame(wall, client)
        html = await part(wall, client)
    assert "Chipotle Mexican Grill" in html
    for private in ("Sam", "53.36", "photo", "Example Street", "Dasher, "):
        assert private not in html


# ----- FD3: on its way, the wall's note ----------------------------------------------------------


def on_its_way(s: Scenario, shop: str = "Chipotle Mexican Grill") -> Parcel:
    found = parcels(s).record(
        s.member("Erin").id,
        Fact(
            shop=shop, status="on_the_way", at=clock.now(), day=local(0).date(),
            window_start="18:03", window_end="18:17", kind="food", service="DoorDash",
        ),
    )  # fmt: skip
    assert found is not None
    return found


async def the_note(s: Scenario) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        got = await client.get("/wall/part/note", headers={"HX-Request": "true"})
        return unescape(words(got.text))


async def test_on_its_way_is_the_note_until_its_dropped_off(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(17, 50))
    on_its_way(wall)
    assert "Chipotle Mexican Grill is on its way, 6:03 to 6:17." in await the_note(wall)
    assert doorstep(wall) == []
    clock.freeze(local(18, 19))
    food(wall, at=local(18, 18))  # the drop-off email: the same order
    assert "on its way" not in await the_note(wall)
    assert [a.numerals for a in doorstep(wall)] == ["Dinner's here!"]


async def test_on_its_way_goes_an_hour_after_its_window(wall: Scenario) -> None:  # noqa: F811
    clock.freeze(local(17, 50))
    on_its_way(wall)
    clock.freeze(local(19, 16))
    assert "on its way" in await the_note(wall)
    clock.freeze(local(19, 18))
    assert "on its way" not in await the_note(wall)
