"""PT6b: what Telegram tells a parcel's person: the problem nudge (once per problem, under
quiet hours, a signature today at once, its Remind me staged), and "Tell me when it's
delivered". The Parcels module is on with fake UPS and USPS; Wednesday 21 October 2026,
9 am, Los Angeles."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from html import unescape

import pytest

from tests.fakes.carriers import FakeCarriers
from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_screen import with_wall
from tests.scenarios.harness import Scenario
from tests.scenarios.test_wall_deliveries import note as wall_note
from themi import clock
from themi.core import keys
from themi_google.deliveries import Deliveries, Fact
from themi_google.parcel_nudges import ParcelsPreferences

UPS = "1Z5R89390357567127"
USPS = "9400111206206406260787"
NOT_HOME = "The receiver was not available for delivery."


@pytest.fixture
async def parcels(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
    fake_carriers: FakeCarriers,
) -> AsyncIterator[Scenario]:
    s = with_wall(
        family, fake_telegram, google=fake_google, gmail=fake_gmail, carriers=fake_carriers
    )
    await s.start()
    try:
        yield s
    finally:
        await s.stop()


def deliveries(s: Scenario) -> Deliveries:
    return s.app.services.get(keys.deliveries)


def record(s: Scenario, who: str = "Erin", **fact: object) -> None:
    fact.setdefault("at", clock.now())
    fact.setdefault("shop", "Chewy")
    fact.setdefault("number", UPS)
    fact.setdefault("carriers", ("ups",))
    deliveries(s).record(s.member(who).id, Fact(**fact))  # type: ignore[arg-type]


def attempted(s: Scenario, **more: object) -> None:
    record(
        s,
        "Erin",
        status="problem",
        problem=NOT_HOME,
        day=s.today() + timedelta(days=1),
        source="lookup",
        **more,
    )


async def tell(s: Scenario, minutes: float = 1) -> list[str]:
    """Run the job, let a little time pass; what Erin was sent meanwhile."""
    before = len(s.inbox("Erin"))
    await s.run_periodic("parcels.tell")
    await s.advance(minutes=minutes)
    return s.inbox("Erin")[before:]


def prefer(s: Scenario, who: str = "Erin", **values: bool) -> None:
    member = s.member(who)
    s.app.store.save_preferences(member, member.id, ParcelsPreferences, **values)


def about(texts: list[str], shop: str = "Chewy") -> list[str]:
    return [t for t in texts if shop in t]


async def test_a_problem_is_told_once_and_a_new_one_again(parcels: Scenario) -> None:
    record(parcels, status="out_for_delivery")
    assert about(await tell(parcels)) == []  # out for delivery: the wall's, not a message
    attempted(parcels)
    assert about(await tell(parcels)) == [
        "UPS couldn't deliver the parcel from Chewy. It's now due tomorrow. "
        "Want me to put a reminder in for the morning?"
    ]
    attempted(parcels, at=clock.now() + timedelta(minutes=1))  # the same problem again
    assert about(await tell(parcels, minutes=5)) == []
    record(
        parcels,
        status="problem",
        problem="Held at Post Office",
        source="lookup",
        at=clock.now() + timedelta(minutes=2),
    )
    [held] = about(await tell(parcels))
    assert held.startswith("The delivery from Chewy has a hitch (Held at Post Office).")
    assert all(UPS not in t for t in parcels.inbox("Erin"))
    assert about(parcels.inbox("Husband")) == []  # only the person whose email found it


async def test_a_problem_waits_for_quiet_hours_to_end(parcels: Scenario) -> None:
    clock.freeze(datetime(2026, 10, 22, 5, 30, tzinfo=UTC))  # 10:30 pm: Erin's quiet hours
    attempted(parcels)
    assert about(await tell(parcels)) == []
    row = parcels.app.db.one("SELECT priority FROM outbox WHERE dedupe_key LIKE 'parcel-told:%'")
    assert row is not None and row["priority"] == "normal"
    assert len(about(await parcels.advance(hours=10))) == 1  # after 8 am


async def test_a_signature_today_goes_at_once(parcels: Scenario) -> None:
    clock.freeze(datetime(2026, 10, 21, 14, 30, tzinfo=UTC))  # 7:30 am: still quiet hours
    record(
        parcels,
        status="out_for_delivery",
        signature=True,
        window_start="14:15",
        window_end="16:15",
        source="lookup",
    )
    assert about(await tell(parcels)) == [
        "The parcel from Chewy needs someone to sign for it when it comes today, "
        "between 2:15 and 4:15 pm."
    ]
    assert about(await tell(parcels)) == []  # once


async def test_problems_off_sends_nothing_but_the_wall_shows_it(parcels: Scenario) -> None:
    prefer(parcels, parcel_problems=False)
    attempted(parcels)
    assert about(await tell(parcels)) == []
    assert "couldn't deliver the parcel from Chewy" in unescape(await wall_note(parcels))
    prefer(parcels, parcel_problems=True)  # turned on later: no old news
    assert about(await tell(parcels)) == []


async def test_remind_me_is_staged_and_makes_a_task_for_the_morning(parcels: Scenario) -> None:
    attempted(parcels)
    await tell(parcels)
    await parcels.tap("Erin", "Remind me")
    staged = parcels.app.db.one(
        "SELECT summary, executor FROM pending_actions WHERE category = 'parcel_problem_remind'"
    )
    assert staged is not None and staged["executor"] == "parcels.problem_remind"
    assert staged["summary"] == (
        'A reminder, "Look out for the parcel from Chewy", tomorrow at 9 am'
    )
    said = parcels.edits("Erin")[-1]["text"]  # the tap was their yes: done, then told
    assert "remind you tomorrow at 9 am about the parcel from Chewy" in said
    task = parcels.app.db.one(
        "SELECT title, due_on, due_time FROM tasks WHERE title LIKE '%parcel from Chewy'"
    )
    assert task is not None
    assert (task["title"], task["due_on"], task["due_time"]) == (
        "Look out for the parcel from Chewy",
        "2026-10-22",
        "09:00",
    )


async def test_delivered_is_told_only_when_asked_for(parcels: Scenario) -> None:
    came = datetime(2026, 10, 21, 20, 40, tzinfo=UTC)  # 1:40 pm
    clock.freeze(came)
    record(parcels, status="delivered", delivered_at=came, left_at="Front Door", source="lookup")
    assert about(await tell(parcels)) == []  # off by default
    prefer(parcels, parcel_delivered=True)
    record(
        parcels,
        number=USPS,
        carriers=("usps",),
        shop="Etsy",
        status="delivered",
        delivered_at=came,
        left_at="Mailbox",
        source="lookup",
    )
    assert about(await tell(parcels), "Etsy") == [
        "The parcel from Etsy came at 1:40 pm. It was left at the mailbox."
    ]
    assert about(parcels.inbox("Erin")) == []  # Chewy's, seen while off, stays untold


async def test_an_attempt_is_told_once_and_the_next_days_delivery_replaces_it(
    parcels: Scenario, fake_carriers: FakeCarriers
) -> None:
    """The prompt's scenario: UPS's "delivery attempted" sends Erin one nudge and shows on
    the wall; the next day's "delivered" replaces it there."""
    record(parcels, status="on_the_way", day=parcels.today(), source="email")
    clock.freeze(datetime(2026, 10, 21, 23, 0, tzinfo=UTC))  # 4 pm
    fake_carriers.answer("ups", UPS, "ups_exception")
    await parcels.run_periodic("parcels.check")
    [nudge] = about(await tell(parcels))
    assert nudge.startswith("UPS couldn't deliver the parcel from Chewy. It's now due tomorrow.")
    assert unescape(await wall_note(parcels)).startswith(
        "UPS couldn't deliver the parcel from Chewy."
    )
    clock.freeze(datetime(2026, 10, 22, 21, 0, tzinfo=UTC))  # 2 pm Thursday
    fake_carriers.answer("ups", UPS, "ups_delivered_next_day")
    await parcels.run_periodic("parcels.check")
    assert about(await tell(parcels)) == []  # delivered: off by default
    note = unescape(await wall_note(parcels))
    assert "A delivery from Chewy came at 1:40 pm. It was left at the front door." in note
    assert "couldn't deliver" not in note
    assert about(parcels.inbox("Erin")) == [nudge]


async def test_the_settings_page_has_both_and_saves_them(parcels: Scenario) -> None:
    async with web_client(parcels) as site:
        csrf = await sign_in(parcels, site, "Erin")
        page = (await site.get("/settings")).text
        assert 'name="parcel_problems" checked' in page
        assert 'name="parcel_delivered"' in page and 'name="parcel_delivered" checked' not in page
        form = {"csrf": csrf, "quiet_start": "21:30", "quiet_end": "08:00", "daily_limit": "8"}
        await site.post("/settings", data={**form, "parcel_delivered": "on"})
    erin = parcels.member("Erin")
    prefs = parcels.app.store.preferences(erin.id, ParcelsPreferences)
    assert (prefs.parcel_problems, prefs.parcel_delivered) == (False, True)
