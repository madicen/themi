"""IN9a, IN9b: a household with no Google, its calendars at Fastmail or a server of their own.
The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fakes.caldav import FakeCalDav
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.calendar_service import calendar_file
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from themi.accounts.connections import FASTMAIL, WrongPassword
from themi.calendars import Change, Draft
from themi.calendars.hub import GuestsWouldHear
from themi.core import keys
from themi.modules import Module
from themi.standard.calendar_modules import (
    CalDavModule,
    CalendarBusyModule,
    CalendarsModule,
    HomeCalendarSettings,
)
from themi.storage.secrets import Secret

ADDRESS = "erin@fastmail.example"
PASSWORD = "abcd-efgh"
HOME = ZoneInfo("America/Los_Angeles")


def at(day: int, hour: int) -> datetime:
    return datetime(2026, 10, day, hour, tzinfo=HOME)


def one(uid: str, title: str, *more: str) -> str:
    return calendar_file([f"UID:{uid}", f"SUMMARY:{title}", "DTSTART:20261021T200000Z",
                          "DTEND:20261021T210000Z", *more])  # fmt: skip


@pytest.fixture
def server() -> FakeCalDav:
    server = FakeCalDav()
    server.accounts[ADDRESS] = PASSWORD
    return server


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, server: FakeCalDav
) -> AsyncIterator[Scenario]:
    there = [m for m in family_modules() if m.name != "caldav"]
    more: list[Module] = [CalendarsModule(), CalendarBusyModule(), CalDavModule(server.public())]
    names = {m.name for m in there}
    scenario = Scenario(
        family, fake_telegram, modules=[*there, *(m for m in more if m.name not in names)]
    )
    await scenario.start()
    yield scenario
    await scenario.stop()


@pytest.fixture
async def web(home: Scenario) -> AsyncIterator[httpx.AsyncClient]:
    async with web_client(home) as client:
        yield client


async def add(home: Scenario, web: httpx.AsyncClient) -> tuple[int, str]:
    csrf = await sign_in(home, web, "Erin")
    form = {"csrf": csrf, "address": ADDRESS, "password": PASSWORD}
    assert (await web.post("/accounts/add/fastmail", data=form)).status_code == 303
    return account_id(home, ADDRESS), csrf


def titles(home: Scenario) -> list[str]:
    reader = home.app.services.get(keys.calendars)
    return [e.title for e in reader.entries(home.member("Erin"), at(21, 0), at(24, 0))]


async def test_adding_fastmail_and_choosing_its_calendars(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    school = server.calendar("School", writable=False)
    server.calendar("Chores", holds="VTODO")
    server.put("d.ics", one("d", "Dentist"))
    server.put("s.ics", one("s", "Assembly"), school)
    aid, csrf = await add(home, web)
    page = (await web.get(f"/accounts/{aid}/uses?new=1")).text
    assert f'value="{server.main}" checked' in page  # their own, and not the school's
    assert f'value="{school}" >' in page and "Chores" not in page
    assert titles(home) == []  # nothing's read before they've said
    form = {"csrf": csrf, "calendars_listed": "1", "calendar": "on", "read": server.main,
            f"name_{server.main}": "Home"}  # fmt: skip
    await web.post(f"/accounts/{aid}/uses", data=form)
    assert titles(home) == ["Dentist"]
    busy = home.app.services.get(keys.calendars).blocks(home.member("Erin"), at(21, 0), at(22, 0))
    assert busy == [(at(21, 13), at(21, 14))]
    card = text((await web.get("/accounts")).text).split(f'id="account-{aid}"')[1]
    assert "Reads 1" in card and "Working" in card
    await web.post(f"/accounts/{aid}/uses", data={**form, "read": [server.main, school]})
    assert titles(home) == ["Assembly", "Dentist"] or titles(home) == ["Dentist", "Assembly"]
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "calendars_listed": "1",
                                                  "calendar": "on"})  # fmt: skip
    assert titles(home) == []  # none ticked is none, not the main one


async def test_writing_one_event_through_the_hub(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    """A server that keeps files in its own way, someone else changing it, and guests."""
    server.rewrites = True
    aid, _ = await add(home, web)
    hub = home.app.services.get(keys.calendar_hub)
    draft = Draft("Rent", at(22, 12), at(22, 13), mark="task:12")
    server.lose = "PUT"
    with pytest.raises(Exception, match="didn't answer"):
        await hub.write("task:12", "themikey1", aid, server.main, draft)
    made = await hub.write("task:12", "themikey1", aid, server.main, draft)
    assert list(server.calendars[server.main].files) == ["themikey1.ics"]
    assert "Server" in server.text("themikey1.ics") and hub.what_for(made) == "task:12"
    edits: list[str] = []

    def edit(event: object) -> Change:
        if not edits:  # someone else, between Themi reading it and writing
            theirs = server.text("themikey1.ics").replace("SUMMARY:Rent", "SUMMARY:The rent")
            server.put("themikey1.ics", theirs)
        edits.append(event.title)  # type: ignore[attr-defined]
        return Change(place="Bank")

    await hub.change(aid, server.main, made, edit)
    assert edits == ["Rent", "The rent"]
    assert "SUMMARY:The rent" in server.text("themikey1.ics")
    assert "LOCATION:Bank" in server.text("themikey1.ics")
    guests = ("ORGANIZER:mailto:erin@fastmail.example", "ATTENDEE:mailto:sam@friends.example")
    server.put("lunch.ics", one("lunch", "Lunch", *guests))
    lunch = f"{aid}:lunch.ics"
    with pytest.raises(GuestsWouldHear):
        await hub.change(aid, server.main, lunch, lambda _: Change(title="Late lunch"))
    with pytest.raises(GuestsWouldHear):
        await hub.remove(aid, server.main, lunch)
    await hub.remove(aid, server.main, lunch, guests_ok=True)
    assert "lunch.ics" not in server.calendars[server.main].files


async def test_the_password_only_goes_to_the_services_own_addresses(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    csrf = await sign_in(home, web, "Erin")
    form = {"csrf": csrf, "address": ADDRESS, "password": PASSWORD}
    for where in (
        "https://caldav.fastmail.com.evil.example/dav/", "http://caldav.fastmail.com/dav/",
        "https://caldav.fastmail.com:8443/dav/", "//evil.example/dav/",
    ):  # fmt: skip
        server.redirects = {"/.well-known/caldav": where}
        said = await web.post("/accounts/add/fastmail", data=form)
        assert said.status_code == 400
    server.redirects = {}
    server.person = "https://evil.example/dav/principals/user/erin/"
    assert (await web.post("/accounts/add/fastmail", data=form)).status_code == 400
    assert {host for host, _ in server.passwords} == {"caldav.fastmail.com"}
    assert not home.app.store.linked_accounts(home.member("Erin").id)


async def test_a_server_of_their_own_by_its_address(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    server.accounts["erin"] = PASSWORD
    csrf = await sign_in(home, web, "Erin")
    assert "You type in its CalDAV address" in (await web.get("/accounts/add")).text
    form = {"csrf": csrf, "address": "erin@nas.example", "password": PASSWORD, "name": "erin"}

    async def tried(where: str) -> httpx.Response:
        return await web.post("/accounts/add/other_calendar", data={**form, "calendars": where})

    assert "only uses encrypted" in text((await tried("http://cloud.example.org")).text)
    server.places["cloud.example.org"] = ["192.168.1.20"]
    said = text((await tried("cloud.example.org/remote.php/dav")).text)
    assert "cloud.example.org is on your home network" in said and not server.passwords
    home.app.store.set_household_value(
        HomeCalendarSettings.module, "servers_at_home", ["cloud.example.org"]
    )
    assert (await tried("cloud.example.org/remote.php/dav")).status_code == 303
    account = home.app.store.get_linked_account(account_id(home, "erin@nas.example"))
    assert account.servers["name"] == "erin" and account.used_for("calendar") is False
    assert "cloud.example.org" in text((await web.get("/accounts")).text)


async def test_an_app_password_for_mail_alone(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    """Fastmail makes one that opens only mail: its calendars then say why, and mail works."""

    async def mail(address: str, password: Secret, _: object) -> None:
        if password.reveal() not in ("mail-only", PASSWORD):
            raise WrongPassword

    home.app.services.get(keys.connections).offer(FASTMAIL, "mail", mail)
    csrf = await sign_in(home, web, "Erin")
    form = {"csrf": csrf, "address": ADDRESS, "password": "mail-only"}
    assert (await web.post("/accounts/add/fastmail", data=form)).status_code == 303
    aid = account_id(home, ADDRESS)
    store = home.app.store
    assert set(store.get_linked_account(aid).uses) == {"mail"}
    both = {"csrf": csrf, "mail": "on", "calendar": "on"}
    said = await web.post(f"/accounts/{aid}/uses", data=both)
    assert said.headers["location"].startswith(f"/accounts/{aid}/password")
    assert store.get_linked_account(aid).enabled
    await web.post(f"/accounts/{aid}/password", data={"csrf": csrf, "password": PASSWORD})
    await web.post(f"/accounts/{aid}/uses", data=both)
    account = store.get_linked_account(aid)
    assert account.used_for("mail") and account.used_for("calendar")
    await web.post(f"/accounts/{aid}/password", data={"csrf": csrf, "password": "mail-only"})
    assert "It doesn't open calendars" in text((await web.get("/accounts")).text)
    assert set(store.get_linked_account(aid).uses) == {"mail"}


async def test_a_password_that_stops_working_and_a_server_thats_down(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    server.put("d.ics", one("d", "Dentist"))
    aid, csrf = await add(home, web)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "calendar": "on"})
    server.down = True
    await home.advance(minutes=15)
    await home.run_periodic("calendar.busy")
    assert titles(home) == ["Dentist"] and home.app.store.get_linked_account(aid).enabled
    server.down, server.refusing = False, True
    for _ in range(2):
        await home.advance(minutes=15)
        await home.run_periodic("calendar.busy")
    told = [t for t in home.inbox("Erin") if "stopped accepting its app password" in t]
    assert len(told) == 1 and titles(home) == ["Dentist"]
