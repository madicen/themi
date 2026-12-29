"""IN11a, IN11b: an Outlook account from "Add an account" to its mail read, put away and lost. The
clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date, timedelta

import httpx
import pytest

from tests.fakes.microsoft import FakeMicrosoft
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.mail_service import raw_message
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_triage import verdict
from themi import clock
from themi.core import keys
from themi.modules import Module
from themi.standard.mail_module import MailModule
from themi_google.google_modules import EmailTriageModule
from themi_microsoft.modules import MicrosoftModule, OutlookMailModule

ADDRESS = "erin@outlook.example"


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_microsoft: FakeMicrosoft
) -> AsyncIterator[Scenario]:
    there = family_modules()
    more: list[Module] = [
        MailModule(), MicrosoftModule(fake_microsoft.config(), date(2027, 1, 1)),
        OutlookMailModule(), EmailTriageModule(),
    ]  # fmt: skip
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


async def add(web: httpx.AsyncClient, fake: FakeMicrosoft, csrf: str) -> httpx.Response:
    """From the button to back here, having accepted."""
    there = await web.post("/accounts/microsoft/sign-in", data={"csrf": csrf})
    assert there.status_code == 303
    return await web.get(fake.consent(there.headers["location"], ADDRESS))


async def added(home: Scenario, web: httpx.AsyncClient, fake: FakeMicrosoft, csrf: str) -> int:
    await add(web, fake, csrf)
    aid = account_id(home, ADDRESS)
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "mail": "on"})
    await home.run_periodic("outlook.poll")
    return aid


async def comes(home: Scenario, fake: FakeMicrosoft, subject: str, other: bool = False) -> str:
    message = raw_message(subject, sender="Shop <deals@shop.example>")
    kept = fake.state.mail[ADDRESS].deliver(message, clock.now(), other=other)
    await home.advance(minutes=3)
    await home.run_periodic("outlook.poll")
    return kept


async def triage(home: Scenario, category: str) -> list[str]:
    (row,) = home.app.db.query("SELECT id FROM emails")
    said = verdict(row["id"], category, "A sale")
    if category == "needs_reply":
        said["reply_draft"] = "Yes please."
    home.primary.queue_structured({"results": [said]})
    await home.run_periodic("email.triage")
    return [r["category"] for r in home.app.db.query("SELECT category FROM pending_actions")]


async def test_signing_in_says_what_for_and_then_reads(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    assert "Outlook.com and Microsoft 365" in (await web.get("/accounts/add")).text
    page = (await web.get("/accounts/add/microsoft")).text
    assert "Microsoft will ask what Themi may use" in text(page) and "App password" not in page
    back = await add(web, fake_microsoft, csrf)
    aid = account_id(home, ADDRESS)
    assert back.headers["location"] == f"/accounts/{aid}/uses?new=1"
    message = fake_microsoft.state.mail[ADDRESS].deliver(raw_message("Hello"), clock.now())
    await home.run_periodic("outlook.poll")
    assert home.app.db.query("SELECT * FROM emails") == []  # not until they've said
    await web.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "mail": "on"})
    await home.run_periodic("outlook.poll")
    (row,) = home.app.db.query("SELECT * FROM emails")
    assert row["service_id"] == message
    opens = home.app.services.get(keys.mail).link(row["id"])
    assert opens is not None and opens.startswith("https://outlook.live.example/")
    assert "Watches the inbox" in text((await web.get("/accounts")).text)


async def test_noise_is_put_away_in_outlook(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    await added(home, web, fake_microsoft, csrf)
    message = await comes(home, fake_microsoft, "20% off")
    assert await triage(home, "noise") == ["email_archive_noise"]
    (row,) = home.app.db.query("SELECT id FROM emails")
    await home.app.services.get(keys.mail).archive(row["id"])
    kept = fake_microsoft.state.mail[ADDRESS].messages[message]
    assert kept.folder == "AQarchive=" and not kept.read


async def test_what_outlook_already_set_aside_is_left_there(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    await added(home, web, fake_microsoft, csrf)
    await comes(home, fake_microsoft, "20% off", other=True)
    assert await triage(home, "noise") == []


async def test_no_reply_is_offered_that_couldnt_be_sent(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    await added(home, web, fake_microsoft, csrf)
    await comes(home, fake_microsoft, "Lunch?")
    assert await triage(home, "needs_reply") == []


async def test_access_taken_back_is_said_once_and_signing_in_again_mends_it(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    aid = await added(home, web, fake_microsoft, csrf)
    fake_microsoft.take_back(ADDRESS)
    for _ in range(2):
        await home.advance(minutes=3)
        await home.run_periodic("outlook.poll")
    said = [r["text"] for r in home.app.db.query("SELECT text FROM outbox")]
    assert len([t for t in said if "Microsoft stopped accepting" in t]) == 1
    page = (await web.get("/accounts")).text
    assert "Needs signing in" in page and 'href="/accounts/add/microsoft"' in page
    assert "Microsoft says Themi's access was taken back" in text(page)
    fake_microsoft.let_in_again(ADDRESS)
    assert (await add(web, fake_microsoft, csrf)).headers["location"] == "/accounts"
    account = home.app.store.get_linked_account(aid)
    assert account.enabled and account.used_for("mail")


async def test_removing_it_forgets_it_and_says_what_is_left(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    csrf = await sign_in(home, web, "Erin")
    aid = await added(home, web, fake_microsoft, csrf)
    await web.post(f"/accounts/{aid}/remove", data={"csrf": csrf})
    page = text((await web.get("/accounts")).text)
    assert "account.live.com/consent/Manage" in page
    assert home.app.store.linked_accounts(home.family.erin.id) == []


async def test_saying_no_at_microsoft_changes_nothing(
    home: Scenario, web: httpx.AsyncClient, fake_microsoft: FakeMicrosoft
) -> None:
    await sign_in(home, web, "Erin")
    back = await web.get("/auth/microsoft/callback?error=access_denied&state=x")
    assert back.headers["location"] == "/accounts"
    assert "nothing changed" in text((await web.get("/accounts")).text)


async def test_an_admin_hears_a_month_before_the_secret_runs_out(home: Scenario) -> None:
    def told() -> list[tuple[int, str]]:
        rows = home.app.db.query("SELECT member_id, text FROM outbox WHERE text LIKE '%secret%'")
        return [(r["member_id"], r["text"]) for r in rows]

    await home.run_periodic("microsoft.secret_end")
    assert told() == []
    clock.advance(timedelta(days=45))
    for _ in range(3):
        await home.run_periodic("microsoft.secret_end")
        clock.advance(timedelta(days=2))
    admins = [m.id for m in home.app.store.list_members() if m.is_admin]
    assert sorted(m for m, _ in told()) == admins
    assert "1 January" in told()[0][1]
