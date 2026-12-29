"""IN12: Outlook's calendars in a household that also has Google's and Fastmail's (iCloud's are
read as Fastmail's are). The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date

import httpx
import pytest

from tests.fakes.caldav import FakeCalDav
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.microsoft import FakeMicrosoft
from tests.fakes.outlook_calendar import Calendars, global_id
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_caldav import ADDRESS as FASTMAIL
from tests.scenarios.test_caldav import PASSWORD, at, calendar_file, server
from tests.scenarios.test_calendar_details import linked, prompt_for, read
from tests.scenarios.test_outlook import ADDRESS as OUTLOOK
from tests.scenarios.test_outlook import add
from tests.scenarios.test_triage import ERIN
from themi.calendars import Change, Draft
from themi.calendars.hub import GuestsWouldHear
from themi.core import keys
from themi.modules import Module
from themi.standard.calendar_modules import CalDavModule
from themi.standard.mail_module import MailModule
from themi_microsoft.modules import MicrosoftModule, OutlookCalendarModule, OutlookMailModule

__all__ = ["linked", "server"]  # the fixtures, shared with the other calendar scenarios

UID = "meeting-1@google.example"


@pytest.fixture
async def scenario(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_microsoft: FakeMicrosoft,
    fake_google: FakeGoogle, fake_gcal: FakeGcal, server: FakeCalDav,
) -> AsyncIterator[Scenario]:  # fmt: skip
    ours: list[Module] = [
        MailModule(), CalDavModule(server.public()), OutlookMailModule(), OutlookCalendarModule(),
        MicrosoftModule(fake_microsoft.config(), date(2027, 1, 1)),
    ]  # fmt: skip
    there = family_modules(connector_options(google=fake_google, gcal=fake_gcal))
    names = {m.name for m in ours}
    scenario = Scenario(
        family, fake_telegram, modules=[*(m for m in there if m.name not in names), *ours]
    )
    await scenario.start()
    yield scenario
    await scenario.stop()


@pytest.fixture
async def web(scenario: Scenario) -> AsyncIterator[httpx.AsyncClient]:
    async with web_client(scenario) as client:
        yield client


async def outlook(
    scenario: Scenario, web: httpx.AsyncClient, fake: FakeMicrosoft, csrf: str
) -> tuple[int, Calendars]:
    """Signed in, with the calendar it suggests read."""
    await add(web, fake, csrf)
    aid, kept = account_id(scenario, OUTLOOK), fake.state.calendars[OUTLOOK]
    page = (await web.get(f"/accounts/{aid}/uses?new=1")).text
    assert f'value="{kept.main}" checked' in page
    form = {"csrf": csrf, "calendars_listed": "1", "calendar": "on", "read": kept.main,
            f"name_{kept.main}": "Work"}  # fmt: skip
    await web.post(f"/accounts/{aid}/uses", data=form)
    return aid, kept


def titles(scenario: Scenario) -> list[str]:
    reader = scenario.app.services.get(keys.calendars)
    return [e.title for e in reader.entries(scenario.member("Erin"), at(21, 0), at(24, 0))]


async def test_one_meeting_at_google_fastmail_and_outlook_is_one_event(
    scenario: Scenario, linked: FakeGcal, web: httpx.AsyncClient, server: FakeCalDav,
    fake_microsoft: FakeMicrosoft,
) -> None:  # fmt: skip
    csrf = await sign_in(scenario, web, "Erin")
    _, kept = await outlook(scenario, web, fake_microsoft, csrf)
    form = {"csrf": csrf, "address": FASTMAIL, "password": PASSWORD}
    await web.post("/accounts/add/fastmail", data=form)
    await web.post(
        f"/accounts/{account_id(scenario, FASTMAIL)}/uses",
        data={"csrf": csrf, "calendars_listed": "1", "calendar": "on", "read": server.main,
              f"name_{server.main}": "Home"},
    )  # fmt: skip
    linked.add_event(ERIN, at(21, 10).isoformat(), at(21, 11).isoformat(), summary="Planning",
                     iCalUID=UID)  # fmt: skip
    server.put(
        "m.ics",
        calendar_file(
            [f"UID:{UID}", "SUMMARY:Planning", "DTSTART:20261021T170000Z", "DTEND:20261021T180000Z"]
        ),
    )
    kept.add("Planning", at(21, 10), at(21, 11), uid=global_id(UID), guests=["sam@x.example"])
    kept.add("Stand-up", at(21, 12), at(21, 13))
    await read(scenario)
    assert titles(scenario) == ["Planning", "Stand-up"]
    assert (await prompt_for(scenario, "Erin")).count("Planning") == 1
    reader = scenario.app.services.get(keys.calendars)
    busy = reader.blocks(scenario.member("Erin"), at(21, 0), at(22, 0))
    assert busy == [(at(21, 10), at(21, 11)), (at(21, 12), at(21, 13))]


async def test_themis_event_in_outlook_and_its_guests(
    scenario: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(scenario, web, "Erin")
    aid, kept = await outlook(scenario, web, fake_microsoft, csrf)
    hub = scenario.app.services.get(keys.calendar_hub)
    rent = Draft("Rent", at(22, 9), at(22, 10))
    made = await hub.write("task:12", "themikey1", aid, kept.main, rent)
    await hub.change(aid, kept.main, made, lambda _: Change(place="Bank"))
    (event,) = kept.events.values()
    assert (event["subject"], event["location"]["displayName"]) == ("Rent", "Bank")
    lunch = kept.add("Lunch", at(22, 12), at(22, 13), guests=["sam@friends.example"])
    with pytest.raises(GuestsWouldHear):
        await hub.change(aid, kept.main, f"{aid}:{lunch}", lambda _: Change(title="Late lunch"))
    assert kept.guests_told == 0 and kept.events[lunch]["subject"] == "Lunch"


async def test_an_account_from_before_is_asked_for_its_calendars_by_signing_in_again(
    scenario: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(scenario, web, "Erin")
    there = await web.post("/accounts/microsoft/sign-in", data={"csrf": csrf})
    only_mail = ("offline_access", "User.Read", "Mail.ReadWrite")
    await web.get(fake_microsoft.consent(there.headers["location"], OUTLOOK, only_mail))
    aid = account_id(scenario, OUTLOOK)
    page = text((await web.get("/accounts")).text)
    assert "Not allowed yet" in page and "Sign in to allow the rest" in page
    await add(web, fake_microsoft, csrf)
    assert account_id(scenario, OUTLOOK) == aid
    page = (await web.get("/accounts")).text
    assert "Not allowed yet" not in page and "Sign in to allow the rest" not in page


async def test_a_calendar_that_stops_answering_keeps_its_last_read(
    scenario: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(scenario, web, "Erin")
    _, kept = await outlook(scenario, web, fake_microsoft, csrf)
    kept.add("Stand-up", at(21, 12), at(21, 13))
    await read(scenario)
    fake_microsoft.state.down = True
    kept.add("Review", at(21, 14), at(21, 15))
    await read(scenario)
    assert titles(scenario) == ["Stand-up"]
    fake_microsoft.state.down = False
    await read(scenario)
    assert titles(scenario) == ["Stand-up", "Review"]
