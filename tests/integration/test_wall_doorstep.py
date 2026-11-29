"""PD4: the wall's doorstep alert (the Themi Parcel Lookup and Doorstep Plan, "The doorstep
alert"): Themi out of the front door with the box when a parcel reads as delivered.

Saturday 28 November 2026 in Los Angeles; the wall's bedtime is 11 pm.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from html import unescape
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import frame, with_wall, words
from tests.scenarios.harness import Scenario
from themi import clock
from themi.core import keys
from themi_google.deliveries import Deliveries, Fact, Parcel
from themi_home.wall_alerts import (
    PARCELS,
    WallAlert,
    parcel_alerts,
    ranked,
)
from themi_home.wall_view import WallSettings, WallView

LA = ZoneInfo("America/Los_Angeles")
UNIUNI = "UUS6BJ0000000017209"


def local(hour: int, minute: int = 0, day: int = 28) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=LA)


@pytest.fixture
async def wall(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
) -> AsyncIterator[Scenario]:
    """The wall with Gmail and its triage, where parcels live."""
    clock.freeze(local(9))
    s = with_wall(family, fake_telegram, google=fake_google, gmail=fake_gmail)
    await s.start()
    try:
        yield s
    finally:
        await s.stop()


def parcels(s: Scenario) -> Deliveries:
    found = s.app.services.maybe(keys.deliveries)
    assert found is not None
    return found


def deliver(
    s: Scenario,
    shop: str = "Heavys",
    number: str = UNIUNI,
    at: datetime | None = None,
    *,
    source: str = "page",
    left_at: str = "Front door",
    carrier: str = "uniuni",
) -> Parcel:
    when = at or clock.now()
    found = parcels(s).record(
        s.member("Erin").id,
        Fact(
            shop=shop,
            status="delivered",
            at=when,
            number=number,
            carriers=(carrier,),
            source=source,
            delivered_at=when if source != "email" else None,
            left_at=left_at if source != "email" else "",
            link=f"https://track.flexport.com/{number}",
        ),
    )
    assert found is not None
    return found


def doorstep(s: Scenario) -> list[WallAlert]:
    return [a for a in WallView(s.app.services).alerts() if a.kind == "parcel"]


async def part(s: Scenario, client: httpx.AsyncClient) -> str:
    return (await client.get("/wall/part/alerts", headers={"HX-Request": "true"})).text


async def tap(s: Scenario, client: httpx.AsyncClient, key: str, answer: str) -> httpx.Response:
    csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', (await client.get("/wall")).text)
    assert csrf
    return await client.post(
        "/wall/alert", data={"key": key, "answer": answer}, headers={"X-CSRF-Token": csrf.group(1)}
    )


async def test_out_for_delivery_then_delivered_then_got_it(wall: Scenario) -> None:
    """The scenario: the Heavys parcel out for delivery is a note; delivered, the doorstep
    alert; Got it on one frame takes it off every frame."""
    erin = wall.member("Erin").id
    parcels(wall).record(
        erin,
        Fact(
            shop="Heavys", status="out_for_delivery", at=clock.now(), number=UNIUNI,
            carriers=("uniuni",), source="page", window_end="22:00",
        ),
    )  # fmt: skip
    assert doorstep(wall) == []
    clock.freeze(local(15, 44))
    deliver(wall, at=local(15, 42))
    (card,) = doorstep(wall)
    assert (card.numerals, card.title, card.label) == (
        "A parcel's here!",
        "From Heavys",
        "At the front door",
    )
    assert card.sub == "UniUni left it at the front door at 3:42 pm."
    assert card.sound == "parcel" and card.scene == "doorstep"
    async with web_client(wall) as one, web_client(wall) as two:
        await frame(wall, one)
        await frame(wall, two)
        html = await part(wall, one)
        assert "alert-parcel" in html and 'class="scene"' in html
        assert "Got it" in html and "Not there" in html and "parcel.m4a" in html
        assert UNIUNI not in html  # never the number
        await tap(wall, one, PARCELS, "got_it")
        assert "wall-alert" not in await part(wall, two)
    (kept,) = parcels(wall).parcels()
    assert kept.collected_at is not None


async def test_a_delivered_email_raises_it_with_no_lookup(wall: Scenario) -> None:
    """From an email alone: no page, no time, no place; the alert still comes at once."""
    clock.freeze(local(13, 5))
    deliver(wall, "Amazon", "TBA502887274000", source="email", carrier="amazon")
    (card,) = doorstep(wall)
    assert card.sub == "It came today. It may be at the door."
    assert card.title == "From Amazon"


async def test_two_at_once_each_with_its_own_not_there(wall: Scenario) -> None:
    told: list[int] = []

    async def heard(parcel_id: int) -> None:
        told.append(parcel_id)

    parcels(wall).not_there_listeners.append(heard)
    clock.freeze(local(15, 50))
    amazon = deliver(wall, "Amazon", "TBA502887274000", local(13, 10), left_at="Front porch")
    heavys = deliver(wall, at=local(15, 42))
    (card,) = doorstep(wall)
    assert card.numerals == "Two parcels are here!"
    assert [(r.name, r.line) for r in card.rows] == [
        ("From Amazon", "Came at 1:10 pm. Left at the front porch."),
        ("From Heavys", "Came at 3:42 pm. Left at the front door."),
    ]
    assert [b.label for b in card.buttons] == ["Got them both"]
    async with web_client(wall) as client:
        await frame(wall, client)
        html = unescape(words((await tap(wall, client, f"parcel:{heavys.id}", "not_there")).text))
        assert "I'll look into it" in html and "Found it after all" in html
        assert "I've told Erin, and I'll check UniUni's page again" in html
        assert told == [heavys.id]
        here, looking = doorstep(wall)
        assert here.title == "From Amazon" and looking.state == "looking"
        assert here.sound_key == f"here-{amazon.id}"  # no new chirp for a row going
        await tap(wall, client, f"parcel:{heavys.id}", "found")
    kept = {p.id: p for p in parcels(wall).parcels()}
    assert kept[heavys.id].collected_at is not None and kept[heavys.id].missing_at is None
    assert kept[amazon.id].collected_at is None


async def test_the_looking_card_goes_after_twenty_seconds(wall: Scenario) -> None:
    clock.freeze(local(15, 50))
    p = deliver(wall, at=local(15, 42))
    parcels(wall).not_there(p.id)
    assert [a.state for a in doorstep(wall)] == ["looking"]
    clock.advance(timedelta(seconds=21))
    assert doorstep(wall) == []


async def test_a_second_arrival_chirps_again(wall: Scenario) -> None:
    clock.freeze(local(13, 15))
    first = deliver(wall, "Amazon", "TBA502887274000", local(13, 10))
    (one,) = doorstep(wall)
    clock.freeze(local(15, 45))
    second = deliver(wall, at=local(15, 42))
    (two,) = doorstep(wall)
    assert one.key == two.key == PARCELS
    assert (one.sound_key, two.sound_key) == (f"here-{first.id}", f"here-{second.id}")


async def test_overnight_waits_for_the_morning_and_yesterdays_stays_gone(
    wall: Scenario,
) -> None:
    deliver(wall, "Chewy", "1Z5R89390357567127", local(14, 0, day=27), carrier="ups")
    deliver(wall, at=local(23, 30, day=27))  # after bedtime
    clock.freeze(local(23, 45, day=27))
    assert doorstep(wall) == []  # the wall is asleep
    clock.freeze(local(9, 0))
    (card,) = doorstep(wall)
    assert card.title == "From Heavys"  # yesterday afternoon's Chewy isn't shown again
    assert card.sound == ""  # it came overnight: no chirp at the wake


async def test_a_missing_parcel_never_comes_back(wall: Scenario) -> None:
    clock.freeze(local(15, 50))
    p = deliver(wall, at=local(15, 42))
    parcels(wall).not_there(p.id)
    clock.advance(timedelta(minutes=5))
    deliver(wall, at=local(15, 54))  # a later "delivered" for the same number
    assert doorstep(wall) == []


async def test_it_can_be_switched_off(wall: Scenario) -> None:
    clock.freeze(local(15, 50))
    deliver(wall, at=local(15, 42))
    wall.app.store.save_household(wall.member("Erin"), WallSettings, parcel_alerts=False)
    assert doorstep(wall) == []


def test_it_ranks_under_leaving_and_the_kitchen() -> None:
    now = local(15, 50)

    def card(kind: str, rank: int) -> WallAlert:
        return WallAlert(
            key=kind, kind=kind, state="x", label="", title="", numerals="", sub="",  # type: ignore[arg-type]
            detail="", ends_at=now, rank=rank,
        )  # fmt: skip

    parcel = parcel_alerts(
        [
            Parcel(
                1, 1, "uniuni", UNIUNI, "Heavys", "delivered", None, "", "", "", now, "",
                "page", now,
            )
        ],
        [], now, LA, wake=local(7), told={},
    )[0]  # fmt: skip
    shown = ranked([parcel, card("leave", 1), card("kitchen", 2)])
    assert [a.kind for a in shown] == ["leave", "kitchen"]
    assert [a.kind for a in ranked([parcel, card("kitchen", 2)])] == ["kitchen", "parcel"]
