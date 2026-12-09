"""FD5, FD6: a Safeway delivery (the Food deliveries prompts): from its four emails to the
wall's note and the groceries card, and Not there's word on who can help. The fixtures'
order (Tuesday 3 November) moved to Saturday 28 November 2026 in Los Angeles."""

from __future__ import annotations

from html import unescape
from pathlib import Path

import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fixtures.web import web_client
from tests.integration.test_wall_doorstep import local, parcels, part, tap
from tests.integration.test_wall_food import the_note
from tests.integration.test_wall_screen import frame, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_food_deliveries import home, not_there  # noqa: F401  (the fixture)
from tests.scenarios.test_triage import arrive, verdict
from themi import clock
from themi_google.deliveries import Fact, Parcel
from themi_home.wall_alerts import GROCERIES

FIXTURES = Path(__file__).parents[1] / "fixtures" / "food_emails"
SENDER = "Safeway <safeway@p.safeway.com>"


def text(fixture: str) -> str:
    return (
        (FIXTURES / fixture)
        .read_text()
        .replace("Tuesday, November 03, 2026", "Saturday, November 28, 2026")
        .replace("Tuesday November 03, 2026", "Saturday November 28, 2026")
        .replace("Tuesday, Nov 03, 2026", "Saturday, Nov 28, 2026")
        .replace("Tuesday, Nov 3", "Saturday, Nov 28")
    )


async def safeway_email(s: Scenario, subject: str, fixture: str, category: str) -> int:
    inbox: FakeGmail = s.gmail  # type: ignore[assignment]
    [email] = await arrive(s, inbox, {"sender": SENDER, "subject": subject, "text": text(fixture)})
    s.primary.queue_structured(  # the model sees a receipt or a confirmation, and no parcel
        {"results": [{**verdict(email, category, "Safeway order"), "parcels": []}]}
    )
    await s.run_periodic("email.triage")
    return email


async def test_the_four_emails_to_the_groceries_card(home: Scenario) -> None:  # noqa: F811
    """The scenario: placed the night before (nothing on the wall), "comes today" in the
    morning, "is on its way", then the delivered email brings "Groceries are here!" with a
    chirp, and Got it clears it."""
    clock.freeze(local(22, 0, day=27))
    await safeway_email(home, "Your delivery order has been placed.", "safeway_placed.txt",
                        "confirmation")  # fmt: skip
    assert "Safeway" not in await the_note(home)
    clock.freeze(local(7, 41))
    await safeway_email(home, "Your delivery order is ready!", "safeway_ready.txt", "receipt")
    assert "The Safeway order comes today, 9:00 to 10:00." in await the_note(home)
    clock.freeze(local(9, 9))
    await safeway_email(home, "Your Safeway order is on its way", "safeway_on_its_way.txt",
                        "confirmation")  # fmt: skip
    assert "The Safeway order is on its way, 9:00 to 10:00." in await the_note(home)
    clock.freeze(local(9, 44))  # the email arrives at 9:44, as it says
    delivered = await safeway_email(
        home, "Your order has been delivered!", "safeway_delivered.txt", "receipt"
    )
    [order] = parcels(home).parcels(kind="food")
    assert (order.status, order.service, order.order_number) == (
        "delivered", "Safeway", "100000001",
    )  # fmt: skip
    async with web_client(home) as client:
        await frame(home, client)
        html = await part(home, client)
        said = unescape(words(html))
        assert "Groceries are here!" in said and "From Safeway" in said
        assert "Delivered at 9:44." in said and 'data-sound="parcel"' in html
        await tap(home, client, GROCERIES, "got_it")
        assert "wall-alert" not in await part(home, client)
    assert "Safeway order" not in await the_note(home)
    category = home.app.db.scalar("SELECT category FROM emails WHERE id = ?", (delivered,))
    assert category == "receipt"  # expenses and the pantry read it as before


def groceries(s: Scenario) -> Parcel:
    found = parcels(s).record(
        s.member("Erin").id,
        Fact(shop="Safeway", status="delivered", at=local(9, 44), delivered_at=local(9, 44),
             kind="food", service="Safeway", order_number="100000001"),
    )  # fmt: skip
    assert found is not None
    return found


async def test_not_there_says_safeway_can_help(home: Scenario) -> None:  # noqa: F811
    clock.freeze(local(9, 50))
    order = groceries(home)
    html = await not_there(home, order)
    assert "I'll let Erin know" in html
    assert "Safeway's support can help: 1-877-505-4040." in html
    [sent] = [t for t in home.inbox("Erin") if "Safeway" in t]
    assert sent == (
        "The Safeway order isn't at the door. Safeway's customer support can help: "
        "1-877-505-4040."
    )
    row = home.app.db.one("SELECT follow_up_at FROM parcels WHERE id = ?", (order.id,))
    assert row is not None and row["follow_up_at"] is None  # no page to look at again
    with pytest.raises(AssertionError, match="no button 'Remind me'"):
        await home.tap("Erin", "Remind me")
    await home.tap("Erin", "Found it")
    kept = parcels(home).get(order.id)
    assert kept is not None and kept.collected_at is not None and kept.missing_at is None
    [(_, edit)] = home.telegram.calls_in_order("editMessageText")[-1:]
    assert edit["text"] == "Glad the Safeway order turned up."
