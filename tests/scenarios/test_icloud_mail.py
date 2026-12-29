"""IN8a, IN8b: a household with no Google: iCloud mail added with an app password, sorted,
archived and answered like any other. The clock starts Wednesday 21 October 2026, 9 am."""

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
from tests.integration.test_imap import note
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_triage import verdict
from themi.autonomy import Decision
from themi.core import keys
from themi.mail.imap import ImapService
from themi.modules import Module
from themi.standard.mail_module import ImapMailModule, MailModule
from themi_google.google_modules import EmailTriageModule

ADDRESS = "erin@icloud.example"
PASSWORD = "abcd-efgh-ijkl-mnop"
BILL = "PG&E <bills@pge.example>"


@pytest.fixture
def server() -> Iterator[FakeMailServer]:
    server = FakeMailServer()
    server.accounts[ADDRESS] = Account(PASSWORD, "erin")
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
    for service in scenario.app.services.get(keys.mail).services.values():
        assert isinstance(service, ImapService)
        service.wire = server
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
    assert (await web.post("/accounts/add/icloud", data=form)).status_code == 303
    aid = account_id(home, ADDRESS)
    form = {"csrf": csrf, "mail": "on", "urgent_senders": "@school.example"}
    await web.post(f"/accounts/{aid}/uses", data=form)
    await home.run_periodic("imap.poll")
    return aid, csrf


async def poll(home: Scenario) -> list[dict[str, object]]:
    await home.advance(minutes=3)
    await home.run_periodic("imap.poll")
    return home.app.db.query("SELECT * FROM emails ORDER BY id")


async def test_adding_icloud_and_reading_its_inbox(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    server.account(ADDRESS).deliver(raw_message("Old news"))
    server.account(ADDRESS).deliver(raw_message("Filed by a rule"), folder="Work")
    await sign_in(home, web, "Erin")
    page = text((await web.get("/accounts/add")).text)
    assert "Mail, with an app password" in page and "calendars, with" not in page
    aid, _ = await add(home, web)
    server.account(ADDRESS).deliver(raw_message("Your bill", "It's $84.", sender=BILL))
    rows = await poll(home)
    assert [(r["subject"], r["initial"]) for r in rows] == [("Old news", 1), ("Your bill", 0)]
    card = text((await web.get("/accounts")).text).split(f'id="account-{aid}"')[1]
    assert "Watches the inbox" in card and "Working" in card
    uses = (await web.get(f"/accounts/{aid}/uses")).text
    assert "@school.example" in uses
    assert not server.open  # nothing left connected between polls


async def test_noise_is_archived_and_put_back_and_never_new_again(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    await add(home, web)
    account = server.account(ADDRESS)
    account.deliver(raw_message("20% off", sender="Shop <deals@shop.example>"))
    (sale,) = await poll(home)
    erin, autonomy = home.member("Erin"), home.app.services.autonomy
    mail = home.app.services.get(keys.mail)
    card = await autonomy.stage(
        "email_archive_noise", erin, "A sale to archive", {"email_id": sale["id"]}, "mail.archive"
    )
    await autonomy.resolve(card.action.id, Decision.APPROVE, by=erin)
    assert not account.inbox.messages and len(account.folders["Archive"].messages) == 1
    await mail.put_back(int(str(sale["id"])))
    assert len(account.inbox.messages) == 1
    (row,) = await poll(home)
    assert row["in_inbox"] and row["id"] == sale["id"]


async def test_a_renumbered_inbox_announces_nothing_old(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    await add(home, web)
    account = server.account(ADDRESS)
    account.deliver(raw_message("Your bill", sender=BILL))
    (bill,) = await poll(home)
    heard: list[str] = []

    async def hear(event: object) -> None:
        heard.append(event.message.subject)  # type: ignore[attr-defined]

    mail = home.app.services.get(keys.mail)
    mail.listeners.append(hear)
    account.renumber()
    account.deliver(raw_message("New", sender=BILL))
    rows = await poll(home)
    assert [r["subject"] for r in rows] == ["Your bill", "New"] and heard == ["New"]
    await mail.archive(int(str(bill["id"])))  # by its new number
    (left,) = account.inbox.messages.values()
    assert b"Subject: New" in left.raw


async def test_mail_dealt_with_in_their_own_app(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    await add(home, web)
    account = server.account(ADDRESS)
    read = account.deliver(raw_message("Read there"))
    gone = account.deliver(raw_message("Filed there"))
    await poll(home)
    account.inbox.messages[read].flags.add("\\Seen")
    back = account.moved(gone, "Work")
    rows = await poll(home)
    assert [(r["unread"], r["in_inbox"]) for r in rows] == [(0, 1), (1, 0)]
    kept = account.folders["Work"].messages.pop(back)  # and they put it back
    account.inbox.add(kept.raw, kept.flags, kept.at)
    rows = await poll(home)
    assert len(rows) == 2 and rows[1]["in_inbox"] == 1


async def test_a_reply_goes_once_though_themi_stopped_before_noting_it(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    await add(home, web)
    server.account(ADDRESS).deliver(raw_message("Lease", "Can we talk?", sender=BILL))
    (lease,) = await poll(home)
    home.primary.queue_structured(
        {
            "results": [
                verdict(int(str(lease["id"])), "needs_reply", "They ask to talk",
                        reply_draft="Happy to. Thursday?")
            ]
        }
    )  # fmt: skip
    await home.run_periodic("email.triage")
    (action,) = home.app.db.query("SELECT id FROM pending_actions WHERE category = 'email_reply'")
    erin = home.member("Erin")
    await home.app.services.autonomy.resolve(action["id"], Decision.APPROVE, by=erin)
    assert len(server.sent) == 1 and b"Happy to. Thursday?" in server.sent[0]
    assert b"erin@icloud.example" in server.sent[0]

    # As if it had stopped between sending and noting it
    home.app.db.execute("UPDATE email_sends SET sent = 0")
    mail = home.app.services.get(keys.mail)
    (begun,) = home.app.db.query("SELECT * FROM email_sends")
    await mail.send(begun["idempotency_key"], begun["account_id"], note())
    assert len(server.sent) == 1


async def test_a_cancelled_app_password_is_told_once(
    home: Scenario, web: httpx.AsyncClient, server: FakeMailServer
) -> None:
    aid, csrf = await add(home, web)
    server.account(ADDRESS).password = "another"
    await poll(home)
    await poll(home)
    told = [t for t in home.inbox("Erin") if "stopped accepting its app password" in t]
    assert len(told) == 1 and ADDRESS in told[0]
    assert "Needs a new password" in (await web.get("/accounts")).text
    form = {"csrf": csrf, "password": "another"}
    await web.post(f"/accounts/{aid}/password", data=form)
    assert home.app.store.get_linked_account(aid).used_for("mail")
