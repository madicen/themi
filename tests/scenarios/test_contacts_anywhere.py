"""IN13: someone looked up in Fastmail's and Outlook's contacts beside Google's, by whoever lets
Themi. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date

import httpx
import pytest

from tests.fakes.caldav import FakeCalDav
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.microsoft import FakeMicrosoft
from tests.fakes.people_api import FakePeople
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_caldav import ADDRESS as FASTMAIL
from tests.scenarios.test_caldav import PASSWORD, server
from tests.scenarios.test_contacts import look_up, turn_on
from tests.scenarios.test_focus import tool_result
from tests.scenarios.test_outlook import ADDRESS as OUTLOOK
from tests.scenarios.test_outlook import add
from tests.scenarios.test_triage import ERIN, link
from themi.modules import Module
from themi.standard.calendar_modules import CalDavModule
from themi.standard.carddav_module import CardDavModule
from themi_microsoft.modules import MicrosoftModule, OutlookContactsModule

__all__ = ["server"]  # the fixture, shared with the calendar scenarios


@pytest.fixture
async def scenario(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_microsoft: FakeMicrosoft,
    fake_google: FakeGoogle, fake_people: FakePeople, server: FakeCalDav,
) -> AsyncIterator[Scenario]:  # fmt: skip
    there = family_modules(connector_options(google=fake_google, people=fake_people))
    ours: list[Module] = [
        CalDavModule(server.public()), CardDavModule(server.public()),
        MicrosoftModule(fake_microsoft.config(), date(2027, 1, 1)), OutlookContactsModule(),
    ]  # fmt: skip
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


async def fastmail(scenario: Scenario, web: httpx.AsyncClient, csrf: str) -> int:
    form = {"csrf": csrf, "address": FASTMAIL, "password": PASSWORD}
    assert (await web.post("/accounts/add/fastmail", data=form)).status_code == 303
    return account_id(scenario, FASTMAIL)


async def test_each_account_is_let_by_its_own_switch(
    scenario: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    server.card("FN:Rosa Diaz", "NICKNAME:Rosie", "TEL:+1 555 010 2247")
    server.card("FN:Ambrosa Ltd", "TEL:+1 555 010 9999")
    csrf = await sign_in(scenario, web, "Erin")
    aid = await fastmail(scenario, web, csrf)
    page = (await web.get(f"/accounts/{aid}/uses?new=1")).text
    assert 'name="contacts" >' in page and 'name="calendar" checked' in page  # theirs to tick
    said = await look_up(scenario, "Erin", "What's Rosa's number?", "Rosa")
    assert "hasn't let Themi look in their Fastmail contacts" in said and server.searched == []
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "contacts": "on"})
    card = text((await web.get("/accounts")).text).split(f'id="account-{aid}"')[1]
    assert "Looked in when you ask" in card
    said = await look_up(scenario, "Erin", "What's Rosa's number?", "Rosa")
    assert "Rosa Diaz; phone +1 555 010 2247" in said and "Ambrosa" not in said
    assert "Rosa Diaz" in await look_up(scenario, "Erin", "and Rosie's?", "Rosie")
    asked = len(server.searched)
    said = await look_up(scenario, "Husband", "What's Rosa's number?", "Rosa")
    assert "Rosa Diaz" not in said and len(server.searched) == asked  # never a partner's


async def test_someone_in_three_places_is_one_person(
    scenario: Scenario, web: httpx.AsyncClient, site: httpx.AsyncClient, server: FakeCalDav,
    fake_google: FakeGoogle, fake_people: FakePeople, fake_microsoft: FakeMicrosoft,
) -> None:  # fmt: skip
    turn_on(scenario)
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_people.add(ERIN, "Julie Moss", phones=["+1 303 555 0101"])
    server.card("FN:Julie Moss", "TEL:(303) 555-0101", "EMAIL:julie@example.com")
    csrf = await sign_in(scenario, web, "Erin")
    aid = await fastmail(scenario, web, csrf)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "contacts": "on"})
    await add(web, fake_microsoft, csrf)
    theirs = fake_microsoft.state.people[OUTLOOK]
    for n in range(4):
        theirs.add(f"Someone {n}")
    theirs.add("Julie Moss", mobilePhone="303-555-0101", birthday="1604-03-04T00:00:00Z")
    theirs.add("Julian Park", folder="AQfriends=", homePhones=["+1 650 555 0199"])
    aid = account_id(scenario, OUTLOOK)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "contacts": "on"})
    said = await look_up(scenario, "Erin", "What's Julie Moss's number?", "Julie Moss")
    assert "Julie Moss; phone +1 303 555 0101; email julie@example.com; birthday 4 March" in said
    assert said.count("Julie Moss;") == 1
    asked = theirs.asked
    assert "Julian Park" in await look_up(scenario, "Erin", "And Julian?", "Julian")
    assert theirs.asked == asked  # read a moment ago
    # One that's down: what the others have, and that it may not be all
    server.down = True
    await scenario.advance(minutes=10)
    fake_microsoft.state.down = True
    said = await look_up(scenario, "Erin", "Julie's number again?", "Julie")
    assert "Julie Moss; phone +1 303 555 0101" in said
    assert "Fastmail contacts and Outlook contacts couldn't be read just now" in said
    scenario.primary.queue_tool_call(
        "add_reminder", {"date": "2026-10-21", "time": "19:00", "text": "Text Julie Moss"}
    )
    scenario.primary.queue_text("Reminder set.")
    await scenario.say("Erin", "At 7pm, remind me to text Julie Moss")
    assert '"Text Julie Moss"' in tool_result(scenario)  # there may be another Julie


async def test_a_service_with_no_contacts_is_still_added(
    scenario: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    csrf = await sign_in(scenario, web, "Erin")
    aid = await fastmail(scenario, web, csrf)
    page = (await web.get(f"/accounts/{aid}/uses?new=1")).text
    assert 'name="calendar"' in page
    # ticking it is tried, and says so
    back = await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "contacts": "on"})
    assert back.headers["location"].startswith(f"/accounts/{aid}/password")


async def test_a_sign_in_thats_refused_is_said_on_accounts(
    scenario: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(scenario, web, "Erin")
    await add(web, fake_microsoft, csrf)
    aid = account_id(scenario, OUTLOOK)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "contacts": "on"})
    fake_microsoft.take_back(OUTLOOK)
    await scenario.advance(hours=2)
    said = await look_up(scenario, "Erin", "What's Julie's number?", "Julie")
    assert "Outlook contacts couldn't be read just now" in said
    assert "Needs signing in" in (await web.get("/accounts")).text
