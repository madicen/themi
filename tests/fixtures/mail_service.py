"""IN1: what every mail service does for Themi, as tests see it, and today's Gmail behind it.

`MailService` is a mailbox seen from both sides: the person's (mail arrives, they archive it
in their own app, the service misbehaves) and Themi's (the calls in the Mail Plan's "What a
service provides"). `tests/integration/test_mail_services.py` runs the same tests on each one.
To add a service, write its class here and put it in `SERVICES`.

A service says what it can't do in `can`; the tests ask that, never the service's name.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from typing import Any, Protocol

import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fixtures.family import SeededFamily
from tests.integration.test_gmail_sync import Rig
from themi_google.connectors.gmail.client import (
    GmailAuthError,
    GmailClient,
    GmailError,
    HistoryExpired,
    RateLimited,
)
from themi_google.connectors.gmail.parse import in_primary, parse_message, web_link

ADDRESS = "erin@example.com"


@dataclass(frozen=True)
class Can:
    tabs: bool = True  # has a main inbox apart from other tabs
    labels: bool = True
    web_link: bool = True  # a message opens on the web
    keeps_id: bool = True  # a message has the same id after it's archived
    tells_deleted: bool = True  # deleted is told apart from archived


# The four ways any service fails, which the hub will answer the same for all of them.
class AccessLost(Exception):
    """The sign-in is refused: it has to be linked again."""


class SlowDown(Exception):
    def __init__(self, seconds: float | None) -> None:
        super().__init__("slow down")
        self.seconds = seconds


class PlaceGone(Exception):
    """The place to carry on from is no longer valid."""


class NotAnswering(Exception):
    pass


@dataclass(frozen=True)
class Changes:
    new: list[str]  # ids, oldest first
    handled: list[tuple[str, str]]  # (id, "read" | "archived" | "deleted")
    place: str


@dataclass(frozen=True)
class Read:
    """A message as Themi reads it."""

    sender: str
    sender_name: str
    to: tuple[str, ...]
    subject: str
    text: str
    message_id: str
    attachments: tuple[tuple[str, int], ...]
    in_inbox: bool
    unread: bool
    main: bool  # in the inbox people look at, not another tab


class MailService(Protocol):
    can: Can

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

    # ----- Themi's side -----
    async def start(self) -> tuple[list[str], str]: ...  # recent mail oldest first, a place
    async def changes(self, place: str) -> Changes: ...
    async def fetch(self, message: str) -> Read | None: ...
    async def original(self, message: str) -> bytes | None: ...
    async def mark_read(self, message: str) -> None: ...
    async def archive(self, message: str) -> str: ...  # its id afterwards
    async def put_back(self, message: str) -> str: ...
    async def label(self, message: str, name: str) -> None: ...
    async def send(self, message: EmailMessage, reply_to: str | None = None) -> None: ...
    def link(self, message: str) -> str | None: ...


@asynccontextmanager
async def _said_plainly() -> AsyncIterator[None]:
    try:
        yield
    except GmailAuthError as exc:
        raise AccessLost from exc
    except RateLimited as exc:
        raise SlowDown(exc.retry_after) from exc
    except HistoryExpired as exc:
        raise PlaceGone from exc
    except GmailError as exc:
        raise NotAnswering from exc


class GmailService:
    """Today's Gmail client, as a service. IN3a puts the real one in its place."""

    can = Can()

    def __init__(self, rig: Rig, account_id: int) -> None:
        self.rig = rig
        self.fake: FakeGmail = rig.fake_gmail
        self.client: GmailClient = rig.sync.client(account_id)

    @classmethod
    async def linked(cls, request: pytest.FixtureRequest) -> GmailService:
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

    # ----- Themi's side -----

    async def start(self) -> tuple[list[str], str]:
        async with _said_plainly():
            place = str((await self.client.profile())["historyId"])
            ids: list[str] = []
            page: str | None = None
            while True:
                batch, page = await self.client.list_messages("newer_than:7d", page_token=page)
                ids += batch
                if not page:
                    return ids[::-1], place

    async def changes(self, place: str) -> Changes:
        new: list[str] = []
        handled: list[tuple[str, str]] = []
        page: str | None = None
        async with _said_plainly():
            while True:
                got = await self.client.history(place, page_token=page)
                new += got.added
                handled += got.handled
                page = got.next_page
                if not page:
                    return Changes(new, handled, got.history_id)

    async def fetch(self, message: str) -> Read | None:
        async with _said_plainly():
            raw = await self.client.get_message(message)
        if raw is None:
            return None
        m = parse_message(raw)
        return Read(
            m.from_address,
            m.from_name,
            m.to,
            m.subject,
            m.text,
            m.message_id_header,
            tuple((a.filename, a.size) for a in m.attachments),
            "INBOX" in m.label_ids,
            "UNREAD" in m.label_ids,
            in_primary(m.label_ids),
        )

    async def original(self, message: str) -> bytes | None:
        async with _said_plainly():
            return await self.client.get_raw(message)

    async def mark_read(self, message: str) -> None:
        async with _said_plainly():
            await self.client.modify(message, remove=["UNREAD"])

    async def archive(self, message: str) -> str:
        async with _said_plainly():
            return str((await self.client.modify(message, remove=["INBOX"]))["id"])

    async def put_back(self, message: str) -> str:
        async with _said_plainly():
            return str((await self.client.modify(message, add=["INBOX"]))["id"])

    async def label(self, message: str, name: str) -> None:
        async with _said_plainly():
            known = {found["name"]: found["id"] for found in await self.client.labels()}
            number = known.get(name) or (await self.client.create_label(name))["id"]
            await self.client.modify(message, add=[number])

    async def send(self, message: EmailMessage, reply_to: str | None = None) -> None:
        async with _said_plainly():
            thread = None
            if reply_to is not None:
                thread = str((await self.client.get_message(reply_to) or {})["threadId"])
            await self.client.send(bytes(message), thread)

    def link(self, message: str) -> str | None:
        return web_link(ADDRESS, message)


SERVICES: dict[str, Callable[[pytest.FixtureRequest], Any]] = {"gmail": GmailService.linked}
