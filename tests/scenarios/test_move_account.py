"""IN14: moving from one account to another: Erin's mail, from Gmail to iCloud and back. Both are
read until she says it's finished, what Themi learned comes along, and nothing is told twice."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.imap import Account, FakeMailServer
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.mail_service import raw_message
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_expected import expect_pge
from tests.scenarios.test_triage import ERIN, inbox, verdict
from themi.core.tools import ToolContext
from themi.mail.imap import ImapService
from themi_google import keys
from themi_google.triage import find_email

__all__ = ["inbox"]  # the fixture, shared with the triage scenarios

ICLOUD = "erin@icloud.example"
PASSWORD = "abcd-efgh-ijkl-mnop"
SHOP = "deals@shop.example"
SAME = "<leak@mail.example>"
PGE = "PG&E <billing@pge.com>"


@pytest.fixture
def server() -> Iterator[FakeMailServer]:
    server = FakeMailServer()
    server.accounts[ICLOUD] = Account(PASSWORD, "erin")
    server.start()
    yield server
    server.stop()


@pytest.fixture
async def scenario(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
    server: FakeMailServer,
) -> AsyncIterator[Scenario]:
    """The family's Themi, with iCloud mail turned on too."""
    options = connector_options(google=fake_google, gmail=fake_gmail)
    s = Scenario(
        family, fake_telegram, fake_google, fake_gmail,
        modules=family_modules({**options, "imap_mail": ()}),
    )  # fmt: skip
    for service in s.app.services.get(keys.mail).services.values():
        if isinstance(service, ImapService):
            service.wire = server
    await s.start()
    yield s
    await s.stop()


class Erin:
    """Her two inboxes, and her browser."""

    def __init__(
        self, scenario: Scenario, inbox: FakeGmail, server: FakeMailServer, web: httpx.AsyncClient
    ) -> None:
        self.scenario, self.gmail, self.server, self.web = scenario, inbox, server, web
        self.db = scenario.app.db
        self.csrf = ""

    async def begin(self) -> None:
        self.csrf = await sign_in(self.scenario, self.web, "Erin")
        await self.post("/accounts/add/icloud", address=ICLOUD, password=PASSWORD)
        self.old, self.new = account_id(self.scenario), account_id(self.scenario, ICLOUD)

    async def post(self, path: str, **form: str) -> httpx.Response:
        response = await self.web.post(path, data={"csrf": self.csrf, **form})
        assert response.status_code == 303, response.text
        return response

    async def page(self, path: str) -> str:
        return text((await self.web.get(path, follow_redirects=True)).text)

    async def poll(self) -> list[dict[str, Any]]:
        """Both read. The emails that are new to Themi, copies left out."""
        last = self.db.scalar("SELECT COALESCE(MAX(id), 0) FROM emails")
        await self.scenario.advance(minutes=3)
        for job in ("gmail.poll", "imap.poll"):
            await self.scenario.run_periodic(job)
        return self.db.query(
            "SELECT * FROM emails WHERE id > ? AND copy_of IS NULL ORDER BY id", (last,)
        )

    async def sort(self, rows: list[dict[str, Any]], category: str, summary: str = "") -> None:
        extra = {"urgent_kind": "property"} if category == "urgent" else {}
        results = [verdict(r["id"], category, summary, **extra) for r in rows]
        self.scenario.primary.queue_structured({"results": results})
        await self.scenario.run_periodic("email.triage")

    async def start(self) -> None:
        await self.post(f"/accounts/{self.old}/move", to=str(self.new), mail="on")
        await self.poll()  # iCloud's first look


@pytest.fixture
async def erin(
    scenario: Scenario, inbox: FakeGmail, server: FakeMailServer, site: httpx.AsyncClient
) -> Erin:
    """Gmail in use, with something learned there; iCloud signed in to and not used yet."""
    erin = Erin(scenario, inbox, server, site)
    await erin.begin()
    store, member = scenario.app.store, scenario.member("Erin")
    store.update_linked_account(member, erin.old, urgent_senders=["@school.example"])
    inbox.deliver(ERIN, sender=f"Shop <{SHOP}>", subject="20% off", text="Sale")
    inbox.deliver(ERIN, sender=PGE, subject="Payment confirmation", text="We got $112.")
    await erin.poll()
    await scenario.app.services.get(keys.noise).always_archive(member, erin.old, SHOP)
    expect_pge(scenario)
    return erin


def learned(erin: Erin, account: int) -> tuple[list[str], list[str], list[str]]:
    kept = erin.scenario.app.store.get_linked_account(account)
    rules = erin.db.query("SELECT address FROM noise_senders WHERE account_id = ?", (account,))
    expected = erin.scenario.app.services.get(keys.expected).for_account(account)
    return list(kept.urgent_senders), [r["address"] for r in rules], [e.name for e in expected]


EVERYTHING = (["@school.example"], [SHOP], ["the PG&E confirmation"])


async def test_the_pages_from_gmail_to_icloud(erin: Erin, server: FakeMailServer) -> None:
    card = (await erin.page("/accounts")).split(f'id="account-{erin.old}"')[1]
    assert f'href="/accounts/{erin.old}/move"' in card.split("</article>")[0]
    first = await erin.page(f"/accounts/{erin.old}/move")
    assert "Step 1 of 4" in first and f"{ICLOUD}, iCloud" in first
    assert "Old mail isn't moved." in first
    second = await erin.page(f"/accounts/{erin.old}/move?to={erin.new}&mail=on")
    counts = " ".join(second.split())
    for thing, count in (
        ("Time-sensitive senders", 1),
        ("Senders you don't want to hear about", 1),
        ("Expected emails", 1),
    ):
        assert f"<dt>{thing}</dt><dd>{count}</dd>" in counts
    assert learned(erin, erin.new) == ([], [], [])  # nothing until she starts it

    await erin.start()
    check = await erin.page(f"/accounts/{erin.old}/move")  # it's going, so it opens there
    assert "Step 3 of 4" in check and "No new email has come to iCloud yet." in check
    server.account(ICLOUD).deliver(raw_message("Hello", sender="Gran <gran@mail.example>"))
    await erin.poll()
    check = await erin.page(f"/accounts/{erin.old}/moving")
    assert "The first new email came to iCloud today at" in check
    assert learned(erin, erin.new) == EVERYTHING
    assert "Moving to another account" in await erin.page("/accounts")

    await erin.post(f"/accounts/{erin.old}/moving/finish")
    done = await erin.page(f"/accounts/{erin.old}/moving")
    assert (
        "Step 4 of 4" in done and "still uses its calendars, its tasks and its documents at" in done
    )
    await erin.post(f"/accounts/{erin.old}/moving/retire")
    assert f"Themi doesn't use {ERIN} any more" in await erin.page(f"/accounts/{erin.old}/moving")
    old = erin.scenario.app.store.get_linked_account(erin.old)
    assert old.retired and "Retired" in await erin.page("/accounts")


async def test_nothing_is_told_twice_while_both_are_read(
    erin: Erin, server: FakeMailServer
) -> None:
    await erin.start()
    leak: dict[str, Any] = {"sender": "PM <pm@rentals.example>", "subject": "Leak in unit 2"}
    erin.gmail.deliver(ERIN, text="Call me.", message_id=SAME, **leak)  # forwarded on
    server.account(ICLOUD).deliver(raw_message(leak["subject"], "Call me.",
                                               sender=leak["sender"], message_id=SAME))  # fmt: skip
    rows = await erin.poll()
    assert len(rows) == 1
    await erin.sort(rows, "urgent", "A leak in unit 2")
    await erin.scenario.advance(hours=6)
    assert len([t for t in erin.scenario.inbox("Erin") if "A leak in unit 2" in t]) == 1


async def test_whats_expected_is_seen_at_either(erin: Erin, server: FakeMailServer) -> None:
    """PG&E still writes to the old address, then to the new one: never overdue."""
    await erin.start()
    scenario = erin.scenario
    await scenario.advance(hours=24 * 28)
    erin.gmail.deliver(ERIN, sender=PGE, subject="Payment confirmation", text="We got $115.")
    await erin.sort(await erin.poll(), "routine")
    await erin.post(f"/accounts/{erin.old}/moving/finish")
    await scenario.advance(hours=24 * 28)
    server.account(ICLOUD).deliver(raw_message("Payment confirmation", "We got $90.", sender=PGE))
    await erin.sort(await erin.poll(), "routine")
    await scenario.run_periodic("email.expected")
    assert not [t for t in scenario.inbox("Erin") if "hasn't shown up" in t]
    await scenario.advance(hours=24 * 34)
    await scenario.run_periodic("email.expected")
    (late,) = [t for t in scenario.inbox("Erin") if "hasn't shown up" in t]
    assert ICLOUD in late


async def test_going_back_puts_it_all_as_it_was(erin: Erin) -> None:
    store, member = erin.scenario.app.store, erin.scenario.member("Erin")
    await erin.start()
    store.update_linked_account(  # one she adds there meanwhile isn't taken away
        member, erin.new, urgent_senders=["@school.example", "gran@mail.example"]
    )
    response = await erin.post(f"/accounts/{erin.old}/moving/back")
    said = await erin.page(response.headers["location"])
    assert f"Back to Google, as it was before. {ICLOUD} is still linked." in said
    assert learned(erin, erin.old) == EVERYTHING
    assert learned(erin, erin.new) == (["gran@mail.example"], [], [])
    assert store.get_linked_account(erin.old).watched
    assert not store.get_linked_account(erin.new).watched
    assert (await erin.page(f"/accounts/{erin.old}/move")).count("Step 1 of 4") == 1


async def test_removing_the_new_account_first_goes_back(erin: Erin) -> None:
    await erin.start()
    await erin.post(f"/accounts/{erin.new}/remove")
    assert learned(erin, erin.old) == EVERYTHING


async def test_after_finishing_the_old_mail_is_still_found_and_it_can_move_back(
    erin: Erin, inbox: FakeGmail
) -> None:
    scenario, member = erin.scenario, erin.scenario.member("Erin")
    await erin.start()
    # A sender she decides about at the old one while moving comes along at the end
    inbox.deliver(ERIN, sender="Jobs <jobs@jobs.example>", subject="Jobs for you", text="Ten")
    await erin.poll()
    noise = scenario.app.services.get(keys.noise)
    await noise.always_archive(member, erin.old, "jobs@jobs.example")
    await erin.post(f"/accounts/{erin.old}/moving/finish")
    assert learned(erin, erin.new)[1] == [SHOP, "jobs@jobs.example"]

    ctx = ToolContext(member, scenario.app.services)
    found = find_email(ctx, "payment confirmation")
    assert found is not None and found["account_id"] == erin.old
    calls = inbox.calls_to("history")
    inbox.deliver(ERIN, sender=PGE, subject="After", text="Hi")
    assert await erin.poll() == [] and inbox.calls_to("history") == calls

    # The amounts it knows from before still say what's usual
    moves = scenario.app.services.get(keys.account_moves)
    assert moves.together(erin.new) == [erin.new, erin.old]


async def test_someone_elses_account_cant_be_moved(erin: Erin) -> None:
    his = await sign_in(erin.scenario, erin.web, "Husband")
    for path in (f"/accounts/{erin.old}/move", f"/accounts/{erin.old}/moving"):
        assert (await erin.web.get(path)).headers["location"].startswith("/accounts")
    form = {"csrf": his, "to": str(erin.new), "mail": "on"}
    await erin.web.post(f"/accounts/{erin.old}/move", data=form)
    assert erin.db.query("SELECT * FROM account_moves") == []
