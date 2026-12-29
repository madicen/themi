"""IN8c: mail at a service Themi doesn't know, by the servers its owner types in. The clock starts
Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import httpx
import pytest

from tests.fakes.imap import Account, FakeMailServer
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.mail_service import raw_message
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_triage import verdict
from themi.core import keys
from themi.mail.imap import ImapService
from themi.modules import Module
from themi.standard.mail_module import HomeMailSettings, ImapMailModule, MailModule
from themi_google.google_modules import EmailTriageModule

ADDRESS = "erin@garden.example"
PASSWORD = "abcd-efgh"
PLACES = {
    "imap.garden.example": ["93.184.216.34"],
    "smtp.garden.example": ["93.184.216.35"],
    "nas.garden.example": ["192.168.1.20"],  # a name like any other, that leads home
}


@pytest.fixture
def server() -> Iterator[FakeMailServer]:
    server = FakeMailServer()
    server.accounts[ADDRESS] = Account(PASSWORD)
    server.start()
    yield server
    server.stop()


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, server: FakeMailServer
) -> AsyncIterator[Scenario]:
    there = family_modules()
    more: list[Module] = [MailModule(), ImapMailModule(), EmailTriageModule()]
    names = {m.name for m in there}
    scenario = Scenario(
        family, fake_telegram, modules=[*there, *(m for m in more if m.name not in names)]
    )
    other = scenario.app.services.get(keys.mail).services["other"]
    assert isinstance(other, ImapService) and other.reach is not None
    other.wire = server
    other.reach.lookup = lambda host: PLACES.get(host, [host])
    await scenario.start()
    yield scenario
    await scenario.stop()


@pytest.fixture
async def web(home: Scenario) -> AsyncIterator[httpx.AsyncClient]:
    async with web_client(home) as client:
        yield client


async def add(web: httpx.AsyncClient, csrf: str, **typed: str) -> httpx.Response:
    form = {
        "csrf": csrf, "address": ADDRESS, "password": PASSWORD, "imap": "imap.garden.example",
        "imap_port": "993", "smtp": "smtp.garden.example", "smtp_port": "465", **typed,
    }  # fmt: skip
    return await web.post("/accounts/add/other", data=form)


async def read_mail(home: Scenario, web: httpx.AsyncClient, csrf: str) -> int:
    aid = account_id(home, ADDRESS)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "mail": "on"})
    await home.run_periodic("imap.poll")
    return aid


async def triage(home: Scenario) -> list[str]:
    """What's staged for the one email there, sorted as noise."""
    (row,) = home.app.db.query("SELECT id FROM emails")
    home.primary.queue_structured({"results": [verdict(row["id"], "noise", "A sale")]})
    await home.run_periodic("email.triage")
    return [r["category"] for r in home.app.db.query("SELECT category FROM pending_actions")]


async def test_servers_typed_in_are_tried_kept_and_read(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    csrf = await sign_in(home, web, "Erin")
    assert "You type in its server names" in (await web.get("/accounts/add")).text
    page = (await web.get("/accounts/add/other")).text
    assert "Add another mail service" in page and 'value="993"' in page
    assert (await add(web, csrf, imap=" IMAP.garden.example ")).status_code == 303
    aid = await read_mail(home, web, csrf)
    server.account(ADDRESS).deliver(raw_message("20% off", sender="Shop <deals@shop.example>"))
    await home.advance(minutes=3)
    await home.run_periodic("imap.poll")
    card = text((await web.get("/accounts")).text).split(f'id="account-{aid}"')[1]
    assert "imap.garden.example" in card and "Watches the inbox" in card
    assert await triage(home) == ["email_archive_noise"]


async def test_no_archive_offered_where_it_would_touch_other_mail(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    server.abilities -= {"MOVE", "UIDPLUS"}
    csrf = await sign_in(home, web, "Erin")
    await add(web, csrf)
    await read_mail(home, web, csrf)
    server.account(ADDRESS).deliver(raw_message("20% off", sender="Shop <deals@shop.example>"))
    await home.advance(minutes=3)
    await home.run_periodic("imap.poll")
    assert await triage(home) == []


async def test_a_server_at_home_waits_for_an_admins_yes(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    csrf = await sign_in(home, web, "Erin")
    for where in ("nas.garden.example", "192.168.1.20", "127.0.0.1"):
        said = await add(web, csrf, imap=where)
        assert said.status_code == 400 and f"{where} is on your home network" in text(said.text)
        said = await add(web, csrf, smtp=where)
        assert said.status_code == 400 and f"{where} is on your home network" in text(said.text)
    assert "nas.garden.example" not in "".join(server.sign_ins)
    store = home.app.store
    store.set_household_value(HomeMailSettings.module, "servers_at_home", ["NAS.garden.example"])
    assert (await add(web, csrf, imap="nas.garden.example")).status_code == 303


async def test_a_name_that_comes_to_lead_home_is_no_longer_read(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    csrf = await sign_in(home, web, "Erin")
    await add(web, csrf)
    aid = await read_mail(home, web, csrf)
    signed_in = len(server.sign_ins)
    monkeypatch.setitem(PLACES, "imap.garden.example", ["192.168.1.1"])
    await home.advance(minutes=3)
    await home.run_periodic("imap.poll")
    assert len(server.sign_ins) == signed_in
    assert home.app.store.account_reading(aid).failures == 1


async def test_what_was_wrong_is_said_with_what_they_typed_still_there(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    csrf = await sign_in(home, web, "Erin")
    said = await add(web, csrf, imap="https://garden.example/mail")
    assert "without https://" in text(said.text) and 'value="smtp.garden.example"' in said.text
    assert "A port is a number" in text((await add(web, csrf, smtp_port="0")).text)
    said = await add(web, csrf, password="not-this")
    assert "wasn't accepted" in text(said.text) and "not-this" not in said.text
    server.down = True
    assert "imap.garden.example didn't answer" in text((await add(web, csrf)).text)
    assert not home.app.store.linked_accounts(home.member("Erin").id)


async def test_a_new_password_keeps_the_servers(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    csrf = await sign_in(home, web, "Erin")
    await add(web, csrf)
    aid = await read_mail(home, web, csrf)
    server.account(ADDRESS).password = "another"
    await home.advance(minutes=3)
    await home.run_periodic("imap.poll")
    assert "The mail server stopped accepting" in text((await web.get("/accounts")).text)
    assert ADDRESS in (await web.get(f"/accounts/{aid}/password")).text
    await web.post(f"/accounts/{aid}/password", data={"csrf": csrf, "password": "another"})
    account = home.app.store.get_linked_account(aid)
    assert account.used_for("mail") and account.servers["imap"] == "imap.garden.example"
