"""WS19: Emails to archive, grouped by sender. A whole sender ticked at once; the bar says what
it will do; Undo after an archive; "Always archive from ..." kept, through the trust tiers,
and used for the next one. The Gmail fake only. The clock starts Wednesday 21 October 2026,
9 am."""

from __future__ import annotations

import re

import httpx

from tests.fakes.gmail_api import FakeGmail
from tests.fixtures.web import sign_in, undo_of
from tests.scenarios.harness import Scenario
from tests.scenarios.test_noise_digest import noise, statuses
from tests.scenarios.test_triage import ERIN, inbox
from themi_google.noise_digest import SENDER_CATEGORY

__all__ = ["inbox"]  # the fixture, from triage's scenarios

COUPONS = {"sender": "Safeway <deals@safeway.example>", "subject": "Digital coupons", "text": "."}
SAVINGS = {"sender": "Safeway <deals@safeway.example>", "subject": "Friday savings", "text": "."}
HOURS = {"sender": "Safeway <deals@safeway.example>", "subject": "Holiday hours", "text": "."}
JOBS = {"sender": "LinkedIn <jobs@linkedin.example>", "subject": "Jobs for you", "text": "."}


def action_of(scenario: Scenario, subject: str) -> int:
    return scenario.app.db.scalar(
        "SELECT p.id FROM pending_actions p JOIN emails e "
        "ON e.id = json_extract(p.payload, '$.email_id') "
        "WHERE p.category = 'email_archive_noise' AND e.subject = ? ORDER BY p.id DESC",
        (subject,),
    )


def in_inbox(scenario: Scenario, inbox: FakeGmail, subject: str) -> bool:
    gid = scenario.app.db.scalar(
        "SELECT service_id FROM emails WHERE subject = ? ORDER BY id DESC", (subject,)
    )
    return "INBOX" in inbox.mailbox(ERIN).messages[gid].labels


async def test_grouped_by_sender_and_a_sender_ticked(
    scenario: Scenario, inbox: FakeGmail, site: httpx.AsyncClient
) -> None:
    await noise(scenario, inbox, COUPONS, JOBS, SAVINGS, HOURS)
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/email/noise")).text
    # the sender with the most first, a count beside it, each email with when it came
    assert page.index(">Safeway</span>") < page.index(">LinkedIn</span>")
    assert re.search(r'>Safeway</span> <span class="count">3</span>', page)
    assert re.search(r'>Digital coupons</span> <span class="muted noise-when">9(:\d\d)? am<', page)
    account = scenario.app.db.scalar("SELECT id FROM linked_accounts")
    assert f'name="sender" value="{account}:deals@safeway.example"' in page

    # Ticking Safeway archives its three; LinkedIn stays.
    await site.post(
        "/email/noise",
        data={"csrf": csrf, "do": "archive", "sender": f"{account}:deals@safeway.example"},
    )
    assert statuses(scenario).count("done") == 3
    assert (
        scenario.app.services.autonomy.action(action_of(scenario, "Jobs for you")).status
        == "pending"
    )
    page = (await site.get("/email/noise")).text
    assert ">Safeway</span>" not in page and ">LinkedIn</span>" in page


async def test_the_bars_words_for_all_and_for_some(
    scenario: Scenario, inbox: FakeGmail, site: httpx.AsyncClient
) -> None:
    await noise(scenario, inbox, COUPONS, SAVINGS, JOBS)
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/email/noise")).text
    bar = page[page.index('class="savebar noise-bar"') :]
    assert ">3 look like noise</span>" in bar
    assert (
        'data-all="Archive all 3" data-some="Archive the {n} ticked">Archive all 3</button>' in bar
    )
    assert 'data-words-some="{n} ticked of 3"' in bar
    assert "noise.js" in page

    # With some ticked, only those; with none, the button means all of them.
    one = action_of(scenario, "Jobs for you")
    await site.post("/email/noise", data={"csrf": csrf, "do": "archive", "action": str(one)})
    assert statuses(scenario) == ["pending", "pending", "done"]
    await site.post("/email/noise", data={"csrf": csrf, "do": "archive"})
    assert statuses(scenario) == ["done", "done", "done"]


async def test_undo_puts_them_back(
    scenario: Scenario, inbox: FakeGmail, site: httpx.AsyncClient
) -> None:
    await noise(scenario, inbox, COUPONS, JOBS)
    csrf = await sign_in(scenario, site, "Erin")
    response = await site.post("/email/noise", data={"csrf": csrf, "do": "archive"})
    assert not in_inbox(scenario, inbox, "Digital coupons")
    page = (await site.get(response.headers["location"])).text
    assert "Archived 2." in page
    undo = undo_of(page)
    assert undo is not None and undo[0] == "/email/noise/undo"
    response = await site.post(undo[0], data={"csrf": csrf, **undo[1]})
    assert in_inbox(scenario, inbox, "Digital coupons") and in_inbox(
        scenario, inbox, "Jobs for you"
    )
    assert "Back in the inbox: 2." in (await site.get(response.headers["location"])).text

    # Not his to undo.
    site.cookies.clear()
    his = await sign_in(scenario, site, "Husband")
    before = inbox.calls_to("modify")
    await site.post(undo[0], data={"csrf": his, **undo[1]})
    assert inbox.calls_to("modify") == before


async def test_always_archive_is_kept_and_used_next_time(
    scenario: Scenario, inbox: FakeGmail, site: httpx.AsyncClient
) -> None:
    await noise(scenario, inbox, COUPONS, JOBS)
    csrf = await sign_in(scenario, site, "Erin")
    account = scenario.app.db.scalar("SELECT id FROM linked_accounts")
    page = (await site.get("/email/noise")).text
    assert "Always archive from Safeway</button>" in page
    response = await site.post(
        "/email/noise/always",
        data={"csrf": csrf, "account": str(account), "address": "deals@safeway.example"},
    )
    page = (await site.get(response.headers["location"])).text
    assert "Mail from Safeway that looks like noise is archived from now on." in page
    # asked through the trust tiers, as its own category; the one waiting is archived too
    rule = scenario.app.db.one(
        "SELECT status, executor FROM pending_actions WHERE category = ?", (SENDER_CATEGORY,)
    )
    assert rule == {"status": "done", "executor": "noise.always_archive"}
    assert not in_inbox(scenario, inbox, "Digital coupons")
    assert in_inbox(scenario, inbox, "Jobs for you")
    assert "Always archived" in page and "deals@safeway.example" in page

    # The next one from Safeway is archived before anyone is asked.
    await noise(scenario, inbox, SAVINGS)
    await scenario.run_periodic("email.noise")
    assert not in_inbox(scenario, inbox, "Friday savings")
    page = (await site.get("/email/noise")).text
    assert ">Friday savings<" not in page and ">Jobs for you<" in page

    # Asked about again once the rule is gone.
    rule_id = scenario.app.db.scalar("SELECT id FROM noise_senders")
    await site.post(f"/email/noise/rules/{rule_id}/stop", data={"csrf": csrf})
    await noise(scenario, inbox, HOURS)
    await scenario.run_periodic("email.noise")
    assert in_inbox(scenario, inbox, "Holiday hours")


async def test_not_his_inbox_to_make_a_rule_for(
    scenario: Scenario, inbox: FakeGmail, site: httpx.AsyncClient
) -> None:
    await noise(scenario, inbox, COUPONS)
    account = scenario.app.db.scalar("SELECT id FROM linked_accounts")
    csrf = await sign_in(scenario, site, "Husband")
    response = await site.post(
        "/email/noise/always",
        data={"csrf": csrf, "account": str(account), "address": "deals@safeway.example"},
    )
    page = (await site.get(response.headers["location"])).text
    assert "That isn&#39;t one of your inboxes." in page
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM noise_senders") == 0
