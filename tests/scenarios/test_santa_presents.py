"""SN5: in December the wall says a parcel is due, or here, and never which shop it's from."""

from __future__ import annotations

import html
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.santa import eve, go, with_santa
from tests.fixtures.web import web_client
from tests.integration.test_wall_doorstep import doorstep, parcels
from tests.integration.test_wall_screen import frame
from tests.scenarios.harness import Scenario
from tests.scenarios.test_santa_side import sheet
from themi import clock
from themi_google import parcel_words
from themi_google.deliveries import Fact, nameless
from themi_home.santa_side import IN_CHAT
from themi_home.wall_talk import WallChat
from themi_home.wall_view import WallView

PACIFIC = ZoneInfo("America/Los_Angeles")
SHOP = "Zeppelin Toys"
PATHS = (
    "/wall", "/wall/part/note", "/wall/part/alerts", "/wall/part/columns", "/wall/part/today",
    "/wall/part/smalls", "/wall/part/week", "/wall/part/night", "/wall/view/note",
    "/wall/view/together",
)  # fmt: skip


@pytest.fixture
async def s(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
) -> AsyncIterator[Scenario]:
    async with with_santa(family, fake_telegram, google=fake_google, gmail=fake_gmail) as scenario:
        go(eve(15, day=10))
        yield scenario


def record(s: Scenario, status: str = "on_the_way", number: str = "1Z1", **more: object) -> int:
    fact = Fact(shop=SHOP, status=status, at=clock.now(), number=number, carriers=("ups",),
                day=clock.now().astimezone(PACIFIC).date(), source="page")  # fmt: skip
    found = parcels(s).record(s.member("Erin").id, replace(fact, **more))  # type: ignore[arg-type]
    assert found is not None
    return found.id


def note(s: Scenario) -> str:
    found = WallView(s.app.services).note()
    return f"{found.text} {found.why}" if found else ""


async def wall(s: Scenario) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        got = [await client.get(path) for path in PATHS]
        return html.unescape("\n".join(r.text for r in got if r.status_code == 200))


STATES: dict[str, dict[str, object]] = {
    "due": {},
    "out": {"status": "out_for_delivery", "window_start": "14:00", "window_end": "16:00"},
    "signed for": {"status": "out_for_delivery", "signature": True},
    "a hitch": {"status": "problem", "problem": "Zeppelin box is damaged"},
    "missed": {"status": "problem", "problem": "Zeppelin box: delivery attempted"},
    "came": {"status": "delivered", "left_at": "Front door"},
    "an email's": {"status": "delivered", "source": "email"},
}


@pytest.mark.parametrize("state", STATES)
async def test_no_part_of_the_wall_names_the_shop(s: Scenario, state: str) -> None:
    facts = dict(STATES[state])
    if facts.get("status") == "delivered":
        facts["delivered_at"] = clock.now()
    record(s, **facts)  # type: ignore[arg-type]
    one = await wall(s)
    assert "parcel" in one.lower()
    assert "zeppelin" not in one.lower()
    record(s, number="1Z2", **facts)  # type: ignore[arg-type]
    assert "zeppelin" not in (await wall(s)).lower()


async def test_the_days_it_covers(s: Scenario) -> None:
    for day, month, hidden in ((30, 11, False), (1, 12, True), (25, 12, True), (26, 12, False)):
        s.app.store.db.execute("DELETE FROM parcels")
        clock.freeze(eve(12, day=day, month=month))
        record(s)
        assert note(s).startswith(
            "A parcel is due today." if hidden else f"A delivery from {SHOP} is due today."
        ), (day, month)
        assert (SHOP in await wall(s)) is not hidden


async def test_turned_off_it_names_them(s: Scenario) -> None:
    s.app.store.set_household_value("santa", "presents_hidden", False)
    record(s)
    assert SHOP in note(s)


async def test_a_toy_shops_parcel_on_the_wall_and_in_chat(s: Scenario) -> None:
    first = record(s)
    assert note(s) == "A parcel is due today. The carrier's tracking says so."
    record(s, "delivered", delivered_at=clock.now(), left_at="Front door")
    [card] = doorstep(s)
    assert (card.numerals, card.title) == ("A parcel's here!", "")
    assert card.sub == "The carrier left it at the front door at 3 pm."
    record(s, "delivered", number="1Z2", delivered_at=clock.now())
    [card] = doorstep(s)
    assert [r.name for r in card.rows] == ["Parcel 1", "Parcel 2"]
    parcels(s).not_there(first)
    looking = next(c for c in doorstep(s) if c.state == "looking")
    assert looking.label == "Parcel · not at the door"


async def test_asked_about_it_the_chat_says_and_the_talk_sheet_doesnt(s: Scenario) -> None:
    record(s)
    chat = s.app.services.get(WallChat)
    s.primary.queue_text(f"A delivery from {SHOP} is due today.")
    await chat.receive(s.member("Erin"), "did the zeppelin toys box come?")
    assert sheet(s, "Erin") == [IN_CHAT]
    assert s.inbox("Erin")[-1] == f"A delivery from {SHOP} is due today."  # CH3: in her chat
    s.primary.queue_text(f"The delivery from {SHOP} is late.")
    await s.say("Erin", "and the zeppelin toys one?")
    assert sheet(s, "Erin") == [IN_CHAT]
    s.primary.queue_text("Any time.")
    await chat.receive(s.member("Erin"), "thanks")
    assert sheet(s, "Erin") == [IN_CHAT, "thanks", "Any time."]
    go(eve(9, day=26))
    s.primary.queue_text(f"The delivery from {SHOP} came.")
    await chat.receive(s.member("Erin"), "did it come?")
    assert SHOP in str(sheet(s, "Erin"))


async def test_the_morning_message_still_says(s: Scenario) -> None:
    record(s)
    today = clock.now().astimezone(PACIFIC).date()
    assert SHOP in (parcel_words.morning(parcels(s).news(today), today) or "")


async def test_food_keeps_its_name(s: Scenario) -> None:
    record(s, kind="food", service="DoorDash", shop="Noodle House", status="delivered",
           delivered_at=clock.now(), number="", carriers=())  # fmt: skip
    record(s, number="1Z2", status="delivered", delivered_at=clock.now())
    seen = await wall(s)
    assert "Noodle House" in seen and SHOP not in seen


async def test_every_sentence_the_wall_uses(s: Scenario) -> None:
    today = date(2026, 12, 10)
    record(s, window_start="14:00", window_end="16:00")
    [p] = parcels(s).for_wall(parcels(s).parcels())
    assert p == nameless(p)
    late = replace(p, expected_day=today + timedelta(days=1), problem="Delivery attempted")
    assert parcel_words.problem(late, today) == (
        "The carrier couldn't deliver the parcel. It's now due tomorrow."
    )
    assert parcel_words.problem(replace(p, problem=""), today) == "The parcel has a hitch."
    assert parcel_words.moved(late, today) == "The parcel is now due tomorrow."
    assert parcel_words.due(p) == "A parcel is due between 2 and 4 pm."
    out = replace(p, status="out_for_delivery")
    assert parcel_words.due(out) == "A parcel is out for delivery, due between 2 and 4 pm."
    signed = replace(p, signature=True)
    assert parcel_words.due(signed) == ("A parcel is due today and needs someone to sign for it.")
    assert parcel_words.missing(p) == "The parcel wasn't at the door. Themi's looking into it."
    came = replace(p, status="delivered", source="email")
    assert parcel_words.came(came, PACIFIC) == "A parcel came today. It may be at the door."
    assert parcel_words.several([p, p], "are due today.") == "Two parcels are due today."
    assert parcel_words.why(p, "so") == "The carrier's tracking says so."
