"""FD2: a food order at the door (the Food deliveries prompts): from DoorDash's drop-off
email to the wall's card to Got it, and Not there's word on where to ask. Saturday 28
November 2026 in Los Angeles."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from html import unescape
from pathlib import Path

import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_doorstep import local, parcels, part, tap
from tests.integration.test_wall_screen import frame, with_wall, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import ERIN, arrive, link, verdict
from themi import clock
from themi_google.deliveries import Fact, Parcel
from themi_home.wall_alerts import FOOD

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"


@pytest.fixture
async def home(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
) -> AsyncIterator[Scenario]:
    """The wall, with Erin's inbox linked and watched."""
    s = with_wall(family, fake_telegram, google=fake_google, gmail=fake_gmail)
    await s.start()
    try:
        async with web_client(s) as site:
            await link(s, site, fake_google, "Erin", ERIN)
        await s.tap("Erin", "Watch it")
        await s.run_periodic("gmail.poll")
        yield s
    finally:
        await s.stop()


def food(s: Scenario, at: datetime, service: str = "DoorDash", shop: str = "Chipotle") -> Parcel:
    found = parcels(s).record(
        s.member("Erin").id,
        Fact(shop=shop, status="delivered", at=at, kind="food", service=service),
    )
    assert found is not None
    return found


async def not_there(s: Scenario, order: Parcel) -> str:
    async with web_client(s) as client:
        await frame(s, client)
        return unescape(words((await tap(s, client, f"parcel:{order.id}", "not_there")).text))


async def test_the_drop_off_email_puts_dinner_on_the_wall(home: Scenario) -> None:
    """The scenario: the Chipotle drop-off email comes in; the next wall poll shows
    "Dinner's here!" with a chirp; Got it clears it."""
    clock.freeze(local(18, 15))
    inbox: FakeGmail = home.gmail  # type: ignore[assignment]
    [email] = await arrive(
        home,
        inbox,
        {
            "sender": "DoorDash <no-reply@doordash.com>",
            "subject": "Details of your no-contact delivery from Chipotle Mexican Grill",
            "text": (FIXTURES / "doordash_dropoff.txt").read_text(),
        },
    )
    home.primary.queue_structured(  # the model sees a receipt, and no parcel
        {"results": [{**verdict(email, "receipt", "DoorDash receipt"), "parcels": []}]}
    )
    await home.run_periodic("email.triage")
    async with web_client(home) as client:
        await frame(home, client)
        html = await part(home, client)
        assert "Dinner&#39;s here!" in html and "From Chipotle Mexican Grill" in html
        assert 'data-sound="parcel"' in html
        await tap(home, client, FOOD, "got_it")
        assert "wall-alert" not in await part(home, client)
    assert home.app.db.scalar("SELECT category FROM emails WHERE id = ?", (email,)) == "receipt"


async def test_not_there_says_where_the_dasher_can_be_reached(home: Scenario) -> None:
    clock.freeze(local(18, 25))
    order = food(home, local(18, 18))
    html = await not_there(home, order)
    assert "I'll let Erin know" in html
    assert "The Dasher can be messaged in the DoorDash app until 6:48." in html
    [sent] = [t for t in home.inbox("Erin") if "Chipotle" in t]
    assert sent == (
        "The Chipotle order isn't at the door. You can message the Dasher in the DoorDash app "
        "until 6:48; after that, DoorDash support can help."
    )
    row = home.app.db.one("SELECT follow_up_at FROM parcels WHERE id = ?", (order.id,))
    assert row is not None and row["follow_up_at"] is None  # no page to look at again
    with pytest.raises(AssertionError, match="no button 'Remind me'"):
        await home.tap("Erin", "Remind me")
    await home.tap("Erin", "Found it")
    kept = parcels(home).get(order.id)
    assert kept is not None and kept.collected_at is not None and kept.missing_at is None
    [(_, edit)] = home.telegram.calls_in_order("editMessageText")[-1:]
    assert edit["text"] == "Glad the Chipotle order turned up."  # the message, edited


async def test_after_half_an_hour_its_doordash_support(home: Scenario) -> None:
    clock.freeze(local(19, 0))
    order = food(home, local(18, 18))
    html = await not_there(home, order)
    assert "DoorDash support can help, in the DoorDash app." in html
    assert home.inbox("Erin")[-1] == (
        "The Chipotle order isn't at the door. DoorDash support can help, in the DoorDash app."
    )


async def test_another_service_says_its_app(home: Scenario) -> None:
    clock.freeze(local(18, 25))
    order = food(home, local(18, 18), service="Uber Eats", shop="Thai Place")
    html = await not_there(home, order)
    assert "You can reach them in the Uber Eats app." in html and "until" not in html
    assert home.inbox("Erin")[-1] == (
        "The Thai Place order isn't at the door. You can reach them in the Uber Eats app."
    )
