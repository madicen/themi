"""IN1: what every mail service does for Themi, as tests see it, and today's Gmail behind it.

`Mail` is a mailbox seen from both sides: the person's (mail arrives, they archive it in
their own app, the service misbehaves) and Themi's (`box`, the `themi.mail.Mailbox` the hub
calls). `tests/integration/test_mail_services.py` runs the same tests on each one.
To add a service, write its class here and put it in `SERVICES`.

A service says what it can't do in `can`; the tests ask that, never the service's name.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any, Protocol

import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fixtures.family import SeededFamily
from tests.integration.test_gmail_sync import Rig
from themi.mail import Can, Mailbox
from themi_google.connectors.gmail import GmailService

ADDRESS = "erin@example.com"


class Mail(Protocol):
    can: Can
    box: Mailbox  # Themi's side: what the hub calls

    # ----- the person's side: their mailbox, and the service's moods -----
    def arrives(
        self,
        subject: str,
        text: str | None = "Hello",
        *,
        html: str | None = None,
        sender: str = ...,
        attachments: tuple[tuple[str, str, int], ...] = (),
        age: timedelta = ...,
        filed: bool = False,  # straight to a folder, not the inbox
        tab: bool = False,  # to a tab other than the main one
    ) -> str: ...
    def by_hand(self, message: str, how: str) -> None: ...  # "read" | "archived" | "deleted"
    def state(self, message: str) -> tuple[bool, bool]: ...  # (in the inbox, unread)
    def labels_on(self, message: str) -> list[str]: ...
    def sent(self) -> list[dict[str, Any]]: ...  # headers, body, attachments
    def forgets_places(self) -> None: ...
    def says_slow_down(self, seconds: int) -> None: ...
    def breaks(self) -> None: ...  # the next call fails
    def refuses(self) -> None: ...  # the sign-in is no longer taken


class Gmail:
    can = GmailService.can

    def __init__(self, rig: Rig, account_id: int) -> None:
        self.rig = rig
        self.fake: FakeGmail = rig.fake_gmail
        self.box: Mailbox = rig.sync.mailbox(account_id)

    @classmethod
    async def linked(cls, request: pytest.FixtureRequest) -> Gmail:
        family: SeededFamily = request.getfixturevalue("family")
        rig = Rig(
            family, request.getfixturevalue("fake_google"), request.getfixturevalue("fake_gmail")
        )
        return cls(rig, (await rig.link(family.erin, ADDRESS)).id)

    # ----- the person's side -----

    def arrives(
        self,
        subject: str,
        text: str | None = "Hello",
        *,
        html: str | None = None,
        sender: str = "Bank <alerts@bank.example>",
        attachments: tuple[tuple[str, str, int], ...] = (),
        age: timedelta = timedelta(0),
        filed: bool = False,
        tab: bool = False,
    ) -> str:
        labels = ("UNREAD",) if filed else ("INBOX", "UNREAD")
        return self.fake.deliver(
            ADDRESS,
            sender=sender,
            subject=subject,
            text=text,
            html=html,
            attachments=attachments,
            labels=(*labels, "CATEGORY_PROMOTIONS") if tab else labels,
            age=age,
        )

    def by_hand(self, message: str, how: str) -> None:
        remove = {"read": ["UNREAD"], "archived": ["INBOX"], "deleted": []}[how]
        self.fake.by_hand(ADDRESS, message, remove=remove, delete=how == "deleted")

    def state(self, message: str) -> tuple[bool, bool]:
        labels = self.fake.mailbox(ADDRESS).messages[message].labels
        return "INBOX" in labels, "UNREAD" in labels

    def labels_on(self, message: str) -> list[str]:
        box = self.fake.mailbox(ADDRESS)
        return [box.labels[i] for i in box.messages[message].labels if i in box.labels]

    def sent(self) -> list[dict[str, Any]]:
        return self.fake.mailbox(ADDRESS).sent

    def forgets_places(self) -> None:
        self.fake.expire_history(ADDRESS)

    def says_slow_down(self, seconds: int) -> None:
        self.fake.fail("history", 429, retry_after=seconds)

    def breaks(self) -> None:
        for endpoint in ("history", "get", "modify", "send"):
            self.fake.fail(endpoint, 503)

    def refuses(self) -> None:
        for endpoint in ("history", "get", "modify", "send"):
            self.fake.fail(endpoint, 401, times=2)  # and again with a fresh token


SERVICES: dict[str, Callable[[pytest.FixtureRequest], Any]] = {"gmail": Gmail.linked}
