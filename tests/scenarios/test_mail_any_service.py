"""IN4: the email cards and buttons for mail that isn't Gmail's, and for what was already
waiting when the actions took their new names."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import httpx
import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_email_buttons import SCHWAB, SCHWAB_SUMMARY, alert, keyboard, labels
from tests.scenarios.test_open_email import SITE
from tests.scenarios.test_triage import ERIN, arrive, inbox
from themi.accounts import LinkedAccount
from themi.autonomy import Decision
from themi.mail import Mailbox
from themi_google import keys

__all__ = ["inbox"]  # the fixture, shared with the triage scenarios

SALE = {"sender": "Shop <deals@shop.example>", "subject": "20% off", "text": "This weekend"}


class Plainmail:
    """Gmail with less: no page for a message on the web, no labels and no tabs."""

    name = "google"
    title = "Plainmail"
    link_again = "Link {address} again."

    def __init__(self, real: Any) -> None:
        self.real = real
        self.can = replace(real.can, web_link=False, labels=False, tabs=frozenset())

    def can_archive(self, account: LinkedAccount) -> bool:
        return True

    def mailbox(self, account: LinkedAccount) -> Mailbox:
        return self.real.mailbox(account)


@pytest.fixture
def plain(scenario: Scenario, inbox: FakeGmail) -> None:
    mail = scenario.app.services.get(keys.mail)
    mail.register(Plainmail(mail.services["google"]))


@pytest.mark.usefixtures("plain")
async def test_mail_with_no_web_page_is_read_on_themis_signed_in(
    scenario: Scenario, inbox: FakeGmail, site: httpx.AsyncClient
) -> None:
    scenario.app.services.site_url = SITE
    email_id = await alert(scenario, inbox, {**SCHWAB, "text": "Hi <b>\nCall us"}, SCHWAB_SUMMARY)
    assert labels(scenario) == ["Read it", "Not important", "Mark read", "Make it a task"]
    assert keyboard(scenario)[0]["url"] == f"{SITE}/email/read/{email_id}"

    signed_out = await site.get(f"/email/read/{email_id}")
    assert "Call us" not in signed_out.text
    await sign_in(scenario, site, "Husband")  # an admin too: it's still not his mail
    his = await site.get(f"/email/read/{email_id}")
    assert his.status_code == 404 and "Call us" not in his.text
    site.cookies.clear()
    await sign_in(scenario, site, "Erin")
    hers = await site.get(f"/email/read/{email_id}")
    assert hers.status_code == 200
    assert "Hi &lt;b&gt;\nCall us" in hers.text and str(SCHWAB["subject"]) in hers.text


@pytest.mark.usefixtures("plain")
async def test_without_a_website_theres_no_button_that_goes_nowhere(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    await alert(scenario, inbox, SCHWAB, SCHWAB_SUMMARY)
    assert labels(scenario) == ["Not important", "Mark read", "Make it a task"]


async def test_a_card_from_before_the_new_names_still_acts(
    scenario: Scenario, inbox: FakeGmail
) -> None:
    (email_id,) = await arrive(scenario, inbox, SALE)
    message = next(iter(inbox.mailbox(ERIN).messages.values()))
    autonomy, erin = scenario.app.services.autonomy, scenario.member("Erin")
    card = await autonomy.stage(
        "email_mark_read", erin, "A sale to mark as read", {"email_id": email_id}, "gmail.mark_read"
    )
    await autonomy.resolve(card.action.id, Decision.APPROVE, by=erin)
    assert "UNREAD" not in message.labels
    # A rule is about the category, so what they made automatic stays so under the new name.
    autonomy.grant_tier2("email_archive_noise", via_rule_id=1, by=erin)
    await autonomy.stage(
        "email_archive_noise", erin, "A sale to archive", {"email_id": email_id}, "mail.archive"
    )
    assert "INBOX" not in message.labels
