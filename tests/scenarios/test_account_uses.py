"""IN2: a Google account linked for its calendar alone, each use switched on its own, and one
that's retired. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from urllib.parse import urlsplit

import httpx

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id
from tests.scenarios.test_triage import ERIN, link
from themi_google.connectors.google import CALENDAR_SCOPES

NOON = ("2026-10-21T12:00:00-07:00", "2026-10-21T13:00:00-07:00")


def read(scenario: Scenario) -> list[str]:
    rows = scenario.app.db.query("SELECT title FROM calendar_entries ORDER BY title")
    return [r["title"] for r in rows]


async def test_a_calendar_can_be_linked_without_its_mail(
    scenario: Scenario,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
    fake_gcal: FakeGcal,
    site: httpx.AsyncClient,
) -> None:
    fake_gcal.add_event(ERIN, *NOON, summary="Dentist")
    fake_gmail.deliver(ERIN, sender="a@b.example", subject="Private", text="x")
    (reply,) = await scenario.say("Erin", "/link gmail")
    said = len(scenario.telegram.calls_in_order("sendMessage"))
    callback = urlsplit(
        fake_google.consent(
            reply.splitlines()[-1], ERIN, scopes=("openid", "email", *CALENDAR_SCOPES)
        )
    )
    page = await site.get(f"{callback.path}?{callback.query}")
    assert page.status_code == 200 and "inbox" not in page.text

    await scenario.run_periodic("gmail.poll")
    await scenario.run_periodic("calendar.busy")
    assert read(scenario) == ["Dentist"]
    assert fake_gmail.calls == []  # its mail is never asked for
    sent = scenario.telegram.calls_in_order("sendMessage")
    assert len(sent) == said  # and nobody asks whether to watch it

    await sign_in(scenario, site, "Erin")
    card = (await site.get("/accounts")).text.split(f'id="account-{account_id(scenario)}"')[1]
    assert "Calendars" in card
    assert "Themi watches this inbox" not in card and "Expected emails" not in card
    assert "Link again for" in card  # with Gmail ticked this time


async def test_a_calendar_switched_off_isnt_read_and_the_mail_still_is(
    scenario: Scenario,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
    fake_gcal: FakeGcal,
    site: httpx.AsyncClient,
) -> None:
    await link(scenario, site, fake_google, "Erin", ERIN)
    store, erin = scenario.app.store, scenario.member("Erin")
    store.switch_account_use(erin, account_id(scenario), "calendar", False)
    fake_gcal.add_event(ERIN, *NOON, summary="Dentist")
    await scenario.run_periodic("calendar.busy")
    await scenario.run_periodic("gmail.poll")
    assert read(scenario) == [] and fake_gmail.calls_to("list") > 0


async def test_a_retired_account_is_left_alone_and_linking_it_brings_it_back(
    scenario: Scenario,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
    fake_gcal: FakeGcal,
    site: httpx.AsyncClient,
) -> None:
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_gmail.deliver(ERIN, sender="a@b.example", subject="Before", text="x")
    await scenario.run_periodic("gmail.poll")
    scenario.app.store.retire_account(scenario.member("Erin"), account_id(scenario))
    mail, calendar = len(fake_gmail.calls), len(fake_gcal.calls)
    await scenario.advance(hours=1)
    assert (len(fake_gmail.calls), len(fake_gcal.calls)) == (mail, calendar)
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM emails") == 1  # kept

    await sign_in(scenario, site, "Erin")
    page = (await site.get("/accounts")).text.replace("&#39;", "'")
    assert "Everything's connected." in page and "Retired" in page
    assert "Link it again" not in page  # nothing's wrong with it

    fake_gmail.deliver(ERIN, sender="a@b.example", subject="While away", text="x")
    (reply,) = await scenario.say("Erin", "/link gmail")
    callback = urlsplit(fake_google.consent(reply.splitlines()[-1], ERIN))
    await site.get(f"{callback.path}?{callback.query}")
    await scenario.run_periodic("gmail.poll")
    rows = scenario.app.db.query("SELECT subject FROM emails ORDER BY id")
    assert [r["subject"] for r in rows] == ["Before", "While away"]
