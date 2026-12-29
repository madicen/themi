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
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Any, Protocol
from urllib.parse import parse_qs, urlparse

import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.imap import Account, FakeMailServer
from tests.fakes.microsoft import ARCHIVE, INBOX, WORK, FakeMicrosoft
from tests.fakes.microsoft import REDIRECT_URI as MICROSOFT_BACK
from tests.fakes.microsoft import Mailbox as KeptMail
from tests.fixtures.family import SeededFamily
from tests.integration.test_gmail_sync import Rig
from themi import clock
from themi.accounts import LinkedAccount
from themi.mail import Can, Mailbox
from themi.mail.imap import ImapService, Servers, Where
from themi.storage.secrets import Secret
from themi_google.connectors.gmail import GmailService
from themi_microsoft.graph import Graph
from themi_microsoft.outlook_mail import OutlookMail
from themi_microsoft.sign_in import MicrosoftAccounts

ADDRESS = "erin@example.com"
PASSWORD = "abcd-efgh"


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
    def says_slow_down(self, seconds: int) -> int | None: ...  # for how long, if it can say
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

    def says_slow_down(self, seconds: int) -> int | None:
        self.fake.fail("history", 429, retry_after=seconds)
        return seconds

    def breaks(self) -> None:
        for endpoint in ("history", "get", "modify", "send"):
            self.fake.fail(endpoint, 503)

    def refuses(self) -> None:
        for endpoint in ("history", "get", "modify", "send"):
            self.fake.fail(endpoint, 401, times=2)  # and again with a fresh token


class Imap:
    """iCloud, through a fake server that speaks IMAP and SMTP."""

    can = ImapService.can

    def __init__(self, fake: FakeMailServer) -> None:
        self.fake = fake
        self.account = fake.accounts[ADDRESS] = Account(PASSWORD)
        self.service = ImapService(
            "icloud", "iCloud", "", Servers("imap.example", "smtp.example"),
            lambda _: Secret(PASSWORD), wire=fake,
        )  # fmt: skip
        self.box: Mailbox = self.service.mailbox(
            LinkedAccount(1, 1, "icloud", ADDRESS, (), True, clock.now())
        )

    @classmethod
    async def linked(cls, request: pytest.FixtureRequest) -> Imap:
        fake = FakeMailServer()
        fake.start()
        request.addfinalizer(fake.stop)
        return cls(fake)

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
        message = raw_message(subject, text, html=html, sender=sender, attachments=attachments)
        folder = "Work" if filed else "INBOX"
        number = self.account.deliver(message, at=clock.now() - age, folder=folder)
        return str(Where(self.account.folders[folder].numbering, number, folder))

    def by_hand(self, message: str, how: str) -> None:
        number = Where.read(message).number
        if how == "read":
            self.account.inbox.messages[number].flags.add("\\Seen")
        elif how == "archived":
            self.account.moved(number, "Archive")
        else:
            del self.account.inbox.messages[number]

    def state(self, message: str) -> tuple[bool, bool]:
        where = Where.read(message)
        kept = self.account.folders[where.folder].messages[where.number]
        return where.folder == "INBOX", "\\Seen" not in kept.flags

    def labels_on(self, message: str) -> list[str]:
        return []

    def sent(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for raw in self.fake.sent:
            message = message_from_bytes(raw, policy=policy.default)
            assert isinstance(message, EmailMessage)
            body = message.get_body()
            text = body.get_content().strip() if body is not None else ""
            out.append({"headers": {k: str(v) for k, v in message.items()}, "body": text})
        return out

    def forgets_places(self) -> None:
        self.account.renumber()

    def says_slow_down(self, seconds: int) -> int | None:
        self.fake.limit_next = True
        return None  # IMAP has no way to say for how long

    def breaks(self) -> None:
        self.fake.down = True
        self.fake.hang_up()

    def refuses(self) -> None:
        self.fake.refusing = True
        self.fake.hang_up()


class Outlook:
    """Outlook, through a fake Microsoft."""

    can = OutlookMail.can

    def __init__(self, fake: FakeMicrosoft, box: Mailbox) -> None:
        self.fake = fake
        self.kept: KeptMail = fake.add_account(ADDRESS)
        self.box = box

    @classmethod
    async def linked(cls, request: pytest.FixtureRequest) -> Outlook:
        fake: FakeMicrosoft = request.getfixturevalue("fake_microsoft")
        family: SeededFamily = request.getfixturevalue("family")
        accounts = MicrosoftAccounts(family.store, fake.config())
        accounts.wanted.add("mail")
        back = fake.consent(accounts.start_url(family.erin, MICROSOFT_BACK), ADDRESS)
        came = {k: v[0] for k, v in parse_qs(urlparse(back).query).items()}
        account, _ = await accounts.finish(family.erin, came["state"], came["code"], MICROSOFT_BACK)
        return cls(fake, OutlookMail(Graph(accounts)).mailbox(account))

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
        message = raw_message(subject, text, html=html, sender=sender, attachments=attachments)
        # Each a second after the last, as mail comes; Outlook keeps no finer time than that
        at = clock.now() - age - timedelta(days=1) + timedelta(seconds=len(self.kept.messages))
        return self.kept.deliver(message, at, WORK if filed else INBOX, other=tab)

    def by_hand(self, message: str, how: str) -> None:
        if how == "read":
            self.kept.change(message, read=True)
        elif how == "archived":
            self.kept.change(message, folder=ARCHIVE)
        else:
            self.kept.delete(message)

    def state(self, message: str) -> tuple[bool, bool]:
        kept = self.kept.messages[message]
        return kept.folder == INBOX, not kept.read

    def labels_on(self, message: str) -> list[str]:
        return []

    def sent(self) -> list[dict[str, Any]]:
        return []

    def forgets_places(self) -> None:
        self.kept.known_from = len(self.kept.changed) + 1

    def says_slow_down(self, seconds: int) -> int | None:
        self.fake.state.slow_down = seconds
        return seconds

    def breaks(self) -> None:
        self.fake.state.down = True

    def refuses(self) -> None:
        self.fake.take_back(ADDRESS)


def raw_message(
    subject: str,
    text: str | None = "Hello",
    *,
    html: str | None = None,
    sender: str = "Bank <alerts@bank.example>",
    to: str = ADDRESS,
    attachments: tuple[tuple[str, str, int], ...] = (),
    message_id: str = "",
) -> bytes:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = sender, to, subject
    message["Message-ID"] = message_id or make_msgid(domain="bank.example")
    if text is not None:
        message.set_content(text)
        if html is not None:
            message.add_alternative(html, subtype="html")
    else:
        message.set_content(html or "", subtype="html")
    for name, kind, size in attachments:
        main, _, sub = kind.partition("/")
        message.add_attachment(b"x" * size, maintype=main, subtype=sub, filename=name)
    return message.as_bytes(policy=policy.SMTP)


SERVICES: dict[str, Callable[[pytest.FixtureRequest], Any]] = {
    "gmail": Gmail.linked,
    "imap": Imap.linked,
    "outlook": Outlook.linked,
}
