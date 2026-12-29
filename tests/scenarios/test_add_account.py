"""IN7: adding an account at a service with an app password, choosing its uses, and what's said
when it stops working. The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_calendar_two_services import Work
from tests.scenarios.test_triage import ERIN, link
from themi.accounts import LinkedAccount
from themi.accounts.connections import ICLOUD, YAHOO, NoAnswer, WrongPassword
from themi.calendars import AccessLost, Event, NotAnswering
from themi.core import keys
from themi.storage.secrets import Secret

ADDRESS = "erin@icloud.example"
GOOD = "abcd-efgh-ijkl-mnop"


class Cloud(Work):
    """A service with app passwords: its sign-in, and its calendar."""

    name = "icloud"
    title = "iCloud calendar"
    company = "Apple"

    def __init__(self) -> None:
        super().__init__()
        self.password = GOOD
        self.tried: list[tuple[str, str]] = []
        self.reads = 0
        self.refused = False

    async def check(self, address: str, password: Secret, servers: Mapping[str, str]) -> None:
        self.tried.append((address, password.reveal()))
        if self.down:
            raise NoAnswer
        if password.reveal() != self.password:
            raise WrongPassword

    def open(self, account: LinkedAccount, tz: ZoneInfo) -> Cloud:
        return self

    async def read(self, calendar_id: str, starts: datetime, ends: datetime) -> list[Event]:
        self.reads += 1
        if self.refused:
            raise AccessLost("refused")
        if self.down:
            raise NotAnswering("down")
        return await super().read(calendar_id, starts, ends)


@pytest.fixture
def cloud(scenario: Scenario) -> Cloud:
    cloud = Cloud()
    cloud.has("Dentist", "2026-10-21T12:00:00-07:00", "2026-10-21T13:00:00-07:00")
    connections = scenario.app.services.get(keys.connections)
    connections.offer(ICLOUD, "mail", cloud.check)
    connections.offer(ICLOUD, "calendar", cloud.check)
    scenario.app.services.get(keys.calendar_hub).register(cloud)
    return cloud


async def add(site: httpx.AsyncClient, csrf: str, password: str = GOOD) -> httpx.Response:
    return await site.post(
        "/accounts/add/icloud", data={"csrf": csrf, "address": ADDRESS, "password": password}
    )


async def added(
    scenario: Scenario, site: httpx.AsyncClient, *uses: str, who: str = "Erin"
) -> tuple[int, str]:
    csrf = await sign_in(scenario, site, who)
    assert (await add(site, csrf)).status_code == 303
    aid = account_id(scenario, ADDRESS)
    await site.post(f"/accounts/{aid}/uses", data={"csrf": csrf, **dict.fromkeys(uses, "on")})
    return aid, csrf


def titles(scenario: Scenario) -> list[str]:
    rows = scenario.app.db.query("SELECT title FROM calendar_entries ORDER BY title")
    return [r["title"] for r in rows]


def told(scenario: Scenario) -> list[str]:
    sent = scenario.telegram.calls_in_order("sendMessage")
    return [m["text"] for _, m in sent if "Themi can't read" in m["text"]]


async def test_with_only_google_the_accounts_page_is_as_it_was(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    await sign_in(scenario, site, "Erin")
    assert "Add an account" not in (await site.get("/accounts")).text


async def test_picking_a_service_signing_in_and_choosing_its_uses(
    fake_google: FakeGoogle, scenario: Scenario, cloud: Cloud, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    assert 'href="/accounts/add"' in (await site.get("/accounts")).text
    page = text((await site.get("/accounts/add")).text)
    assert 'href="/accounts/add/icloud"' in page and 'href="/accounts/add/google"' in page
    assert "Fastmail" not in page  # nothing here reads it

    page = text((await site.get("/accounts/add/icloud")).text)
    assert "App-Specific Passwords" in page and "only limit on what it uses" in page
    answer = await add(site, csrf, f" {GOOD} ")  # copied with the spaces round it
    aid = account_id(scenario, ADDRESS)
    assert answer.headers["location"] == f"/accounts/{aid}/uses?new=1"
    await scenario.run_periodic("calendar.busy")
    assert cloud.reads == 0  # not before they've said what for

    page = (await site.get(answer.headers["location"])).text
    assert page.count("checked") == 3  # and its one calendar (IN9a)
    await site.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "calendar": "on"})
    assert titles(scenario) == ["Dentist"]
    card = text((await site.get("/accounts")).text).split(f'id="account-{aid}"')[1]
    assert "Working" in card and "Not used" in card and "Reads 1" in card


async def test_a_wrong_password_is_said_and_never_shown_kept_or_logged(
    scenario: Scenario, cloud: Cloud, site: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    csrf = await sign_in(scenario, site, "Erin")
    answer = await add(site, csrf, "my-usual-password")
    page = text(answer.text)
    assert answer.status_code == 400 and "has to be an app password" in page
    assert ADDRESS in page and "my-usual-password" not in page
    cloud.down = True
    assert "didn't answer" in text((await add(site, csrf)).text)
    cloud.down = False
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM linked_accounts") == 0

    await add(site, csrf)
    kept = scenario.app.db.scalar("SELECT refresh_token FROM linked_accounts")
    assert GOOD.encode() not in bytes(kept)
    assert GOOD not in caplog.text and "my-usual-password" not in caplog.text


async def test_someone_elses_account_isnt_taken(
    scenario: Scenario, cloud: Cloud, site: httpx.AsyncClient
) -> None:
    aid, _ = await added(scenario, site, "calendar")
    csrf = await sign_in(scenario, site, "Husband")
    assert "someone else here" in (await add(site, csrf)).text
    for path in ("uses", "password", "remove"):
        answer = await site.post(f"/accounts/{aid}/{path}", data={"csrf": csrf, "password": GOOD})
        assert answer.headers["location"] == "/accounts"
    account = scenario.app.store.get_linked_account(aid)
    assert account.used_for("calendar") and account.member_id == scenario.member("Erin").id


async def test_a_calendar_switched_off_takes_what_was_read_with_it(
    scenario: Scenario, cloud: Cloud, site: httpx.AsyncClient
) -> None:
    aid, csrf = await added(scenario, site, "calendar")
    assert titles(scenario) == ["Dentist"]
    await site.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "mail": "on"})
    assert titles(scenario) == []
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM calendar_busy") == 0


async def test_a_revoked_password_is_told_once_and_a_new_one_brings_it_back(
    scenario: Scenario, cloud: Cloud, site: httpx.AsyncClient
) -> None:
    aid, csrf = await added(scenario, site, "calendar")
    cloud.refused = True
    cloud.password = "new-password"
    await scenario.run_periodic("calendar.busy")
    await scenario.run_periodic("calendar.busy")
    (message,) = told(scenario)
    assert "iCloud stopped accepting its app password" in message
    await scenario.advance(hours=24)
    assert len(told(scenario)) == 1
    csrf = await sign_in(scenario, site, "Erin")
    page = text((await site.get("/accounts")).text)
    assert f"Everything's connected except {ADDRESS}." in page
    card = page.split(f'id="account-{aid}"')[1]
    assert "Needs a new password" in card and "iCloud, since Wednesday" in card
    assert "when you change your Apple password" in card
    assert titles(scenario) == ["Dentist"]  # what was read is still here

    old = await site.post(f"/accounts/{aid}/password", data={"csrf": csrf, "password": GOOD})
    assert old.status_code == 400
    cloud.refused = False
    await site.post(f"/accounts/{aid}/password", data={"csrf": csrf, "password": "new-password"})
    account = scenario.app.store.get_linked_account(aid)
    assert account.enabled and account.used_for("calendar") and not account.used_for("mail")
    assert "Everything's connected." in text((await site.get("/accounts")).text)


async def test_one_that_doesnt_answer_says_so_after_an_hour_and_asks_nothing(
    scenario: Scenario, cloud: Cloud, site: httpx.AsyncClient
) -> None:
    aid, _ = await added(scenario, site, "calendar")
    cloud.down = True
    await scenario.run_periodic("calendar.busy")
    assert "Not answering" not in (await site.get("/accounts")).text
    await scenario.advance(hours=3)
    page = text((await site.get("/accounts")).text)
    assert "iCloud, for 3 hours" in page and "nothing for you to do" in page
    assert "Everything's connected." in page and told(scenario) == []
    cloud.down = False
    await scenario.run_periodic("calendar.busy")
    assert "Not answering" not in (await site.get("/accounts")).text
    assert scenario.app.store.get_linked_account(aid).enabled


async def test_removing_it_deletes_what_was_read(
    scenario: Scenario, cloud: Cloud, site: httpx.AsyncClient
) -> None:
    aid, csrf = await added(scenario, site, "calendar")
    await site.post(f"/accounts/{aid}/remove", data={"csrf": csrf})
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM linked_accounts") == 0
    assert titles(scenario) == []


async def test_what_a_service_never_can_is_said_on_its_card(
    scenario: Scenario, cloud: Cloud, site: httpx.AsyncClient
) -> None:
    connections = scenario.app.services.get(keys.connections)
    connections.offer(YAHOO, "mail", cloud.check)
    csrf = await sign_in(scenario, site, "Erin")
    form = {"csrf": csrf, "address": "erin@yahoo.example", "password": GOOD}
    await site.post("/accounts/add/yahoo", data=form)
    page = text((await site.get("/accounts")).text)
    assert "Themi can't read Yahoo's" in page


async def test_a_google_calendar_can_be_switched_off_and_its_mail_left_on(
    scenario: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal, site: httpx.AsyncClient
) -> None:
    fake_gcal.add_event(ERIN, "2026-10-21T12:00:00-07:00", "2026-10-21T13:00:00-07:00",
                        summary="Lunch")  # fmt: skip
    await link(scenario, site, fake_google, "Erin", ERIN)
    await scenario.run_periodic("calendar.busy")
    csrf = await sign_in(scenario, site, "Erin")
    aid = account_id(scenario)
    assert f'href="/accounts/{aid}/uses"' in (await site.get("/accounts")).text
    await site.post(f"/accounts/{aid}/uses", data={"csrf": csrf, "mail": "on"})
    account = scenario.app.store.get_linked_account(aid)
    assert account.used_for("mail") and not account.used_for("calendar")
    assert titles(scenario) == []


async def test_a_google_link_the_calendar_finds_refused_first_is_still_told(
    scenario: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal, site: httpx.AsyncClient
) -> None:
    """The calendar's read switched the account off, and then nobody asked its mail again."""
    await link(scenario, site, fake_google, "Erin", ERIN)
    fake_google.revoke_everything_for(ERIN)
    google = scenario.app.services.get(keys.google)
    google.forget_access_token(account_id(scenario))
    await scenario.run_periodic("calendar.busy")
    await scenario.run_periodic("gmail.poll")
    (message,) = told(scenario)
    assert "Google stopped accepting its link" in message
