"""What a mail service provides (IN3a; the Themi Mail Plan, "What a service provides").

A `MailService` is one kind of account (Gmail); its `mailbox(account)` is one person's. What a
mailbox hands back is a `Message` or a plain value, never the service's own JSON, and what
goes wrong is one of the four errors here. What a service can't do is in `Can`: the hub and
the features ask that, never the service's name.

`tests/integration/test_mail_services.py` checks all of this on every service.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol

from themi.accounts import LinkedAccount
from themi.mail.message import Message


class MailError(Exception):
    """A mailbox couldn't do what was asked. One of the four below."""


class AccessLost(MailError):
    """The sign-in is refused: the account has to be linked again."""


class SlowDown(MailError):
    def __init__(self, message: str, seconds: float | None = None) -> None:
        super().__init__(message)
        self.seconds = seconds  # how long to wait, when it says


class PlaceGone(MailError):
    """The place to carry on from is no longer valid: start afresh."""


class NotAnswering(MailError):
    """It couldn't be reached, or failed."""


@dataclass(frozen=True)
class Can:
    tabs: frozenset[str] = frozenset()  # the inbox tabs apart from the main one, by name
    labels: bool = False
    web_link: bool = False  # a message opens on the web
    keeps_id: bool = False  # a message has the same id after it's archived
    finds_sent: bool = False  # a sent message can be looked for by its Message-ID
    tells_deleted: bool = False  # deleted is told apart from archived
    sends: bool = True  # Themi sends from it (IN11c: not yet from Outlook)


@dataclass(frozen=True)
class Changes:
    new: list[str]  # ids of mail that came to the inbox, oldest first
    handled: list[tuple[str, str]]  # (id, "read" | "archived" | "deleted"), in order
    place: str  # where to carry on from


@dataclass(frozen=True)
class Started:
    recent: list[str] = field(default_factory=list[str])  # ids, oldest first
    place: str = ""


class Mailbox(Protocol):
    async def start(self) -> Started:
        """The inbox's recent mail, and a place to carry on from. Nothing that arrives
        meanwhile may be missed: the place comes first."""
        ...

    async def changes(self, place: str) -> Changes: ...

    async def fetch(self, message_id: str) -> Message | None:
        """One message, never marked read by this; None if it's gone."""
        ...

    async def original(self, message_id: str) -> bytes | None:
        """The message as it was sent, attachments and all."""
        ...

    async def mark_read(self, message_id: str) -> None: ...

    async def archive(self, message_id: str) -> str:
        """Out of the inbox, nothing deleted. Its id afterwards."""
        ...

    async def put_back(self, message_id: str) -> str:
        """Into the inbox again. Its id afterwards."""
        ...

    async def send(self, message: EmailMessage, thread_id: str | None = None) -> str:
        """The sent message's id, or empty when the service doesn't say."""
        ...

    async def has_sent(self, message_id_header: str) -> bool:
        """Whether a message with this Message-ID is in the sent mail, for `Can.finds_sent`."""
        ...

    def link(self, message_id: str) -> str | None:
        """The message on the web, for `Can.web_link`, made from its id. A service whose links
        can't be says each one in `Message.web_link` instead."""
        ...

    async def label(self, message_id: str, name: str) -> None:
        """Only for a service with labels."""
        ...

    async def tabs_shown(self, tabs: frozenset[str]) -> dict[str, bool]:
        """Which of these tabs the account shows as tabs, for those that can be told. Only for
        a service with tabs: mail in one that's off is in the main inbox."""
        ...


class MailService(Protocol):
    @property
    def name(self) -> str:
        """The `provider` of its linked accounts."""
        ...

    @property
    def title(self) -> str:
        """What people call it: "Gmail"."""
        ...

    @property
    def can(self) -> Can: ...

    @property
    def link_again(self) -> str:
        """What its owner is told, once, when an account's sign-in is refused; `{address}`."""
        ...

    def can_archive(self, account: LinkedAccount) -> bool:
        """Whether a message can be put away there. Not `Can`: a service with servers of its
        owner's (IN8c) differs from one account to the next."""
        ...

    def mailbox(self, account: LinkedAccount) -> Mailbox: ...
