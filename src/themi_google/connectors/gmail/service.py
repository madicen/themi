"""Gmail as one of the mail services (IN3a): `GmailClient`'s calls as `themi.mail` asks them.

- Starting: the inbox's last `INITIAL_SYNC_DAYS` days. The profile's history id, the place, is
  read before listing, so nothing that arrives meanwhile is missed.
- Changes: `history.list` from the stored history id. Gmail keeps about a week of history; an
  older one is `PlaceGone`.
- Archiving is taking INBOX off: the mail stays in All Mail, under the same id.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from email.message import EmailMessage

from themi.accounts import LinkedAccount
from themi.mail.message import Message
from themi.mail.service import (
    AccessLost,
    Can,
    Changes,
    NotAnswering,
    PlaceGone,
    SlowDown,
    Started,
)
from themi_google.connectors.gmail.client import (
    GmailAuthError,
    GmailClient,
    GmailError,
    HistoryExpired,
    RateLimited,
)
from themi_google.connectors.gmail.parse import TABS, parse_message, web_link
from themi_google.connectors.google import GoogleAccounts, TokenRevoked
from themi_google.connectors.google.accounts import SERVICE

INITIAL_SYNC_DAYS = 7
INITIAL_SYNC_LIMIT = 200
RELINK_ALERT = (
    "Themi can't read {address} any more: Google stopped accepting its link. Sending "
    "/link gmail and choosing that address again would fix it, whenever it suits."
)


@contextmanager
def _said_plainly() -> Generator[None]:
    try:
        yield
    except (TokenRevoked, GmailAuthError) as exc:
        raise AccessLost(str(exc)) from exc
    except RateLimited as exc:
        raise SlowDown(str(exc), exc.retry_after) from exc
    except HistoryExpired as exc:
        raise PlaceGone(str(exc)) from exc
    except GmailError as exc:
        raise NotAnswering(str(exc)) from exc


class GmailBox:
    """One person's mailbox (`themi.mail.service.Mailbox`)."""

    def __init__(self, client: GmailClient, address: str) -> None:
        self.client = client
        self.address = address

    async def start(self) -> Started:
        with _said_plainly():
            place = str((await self.client.profile())["historyId"])
            ids: list[str] = []
            page: str | None = None
            while len(ids) < INITIAL_SYNC_LIMIT:
                batch, page = await self.client.list_messages(
                    f"newer_than:{INITIAL_SYNC_DAYS}d", page_token=page
                )
                ids += batch
                if not page:
                    break
        return Started(ids[:INITIAL_SYNC_LIMIT][::-1], place)

    async def changes(self, place: str) -> Changes:
        new: list[str] = []
        handled: list[tuple[str, str]] = []
        page: str | None = None
        with _said_plainly():
            while True:
                got = await self.client.history(place, page_token=page)
                new += got.added
                handled += got.handled
                page = got.next_page
                if not page:
                    return Changes(new, handled, got.history_id)

    async def fetch(self, message_id: str) -> Message | None:
        with _said_plainly():
            raw = await self.client.get_message(message_id)
        return parse_message(raw) if raw is not None else None

    async def original(self, message_id: str) -> bytes | None:
        with _said_plainly():
            return await self.client.get_raw(message_id)

    async def mark_read(self, message_id: str) -> None:
        with _said_plainly():
            await self.client.modify(message_id, remove=["UNREAD"])

    async def archive(self, message_id: str) -> str:
        with _said_plainly():
            await self.client.modify(message_id, remove=["INBOX"])
        return message_id

    async def put_back(self, message_id: str) -> str:
        with _said_plainly():
            await self.client.modify(message_id, add=["INBOX"])
        return message_id

    async def label(self, message_id: str, name: str) -> None:
        with _said_plainly():
            existing = {i["name"].lower(): i["id"] for i in await self.client.labels()}
            label_id = existing.get(name.lower()) or (await self.client.create_label(name))["id"]
            await self.client.modify(message_id, add=[label_id])

    async def send(self, message: EmailMessage, thread_id: str | None = None) -> str:
        with _said_plainly():
            return str((await self.client.send(bytes(message), thread_id)).get("id", ""))

    async def has_sent(self, message_id_header: str) -> bool:
        query = f"rfc822msgid:{message_id_header.strip('<>')}"
        with _said_plainly():
            found, _ = await self.client.list_messages(query=query, label="SENT")
        return bool(found)

    def link(self, message_id: str) -> str | None:
        return web_link(self.address, message_id)

    async def tabs_shown(self, tabs: frozenset[str]) -> dict[str, bool]:
        """Gmail's own search says: a category whose inbox mail comes up under
        "category:primary" isn't a tab."""
        shown: dict[str, bool] = {}
        with _said_plainly():
            for label, tab in sorted(TABS.items()):
                if tab not in tabs:
                    continue
                query = "in:inbox category:primary"
                in_primary, _ = await self.client.list_messages(query=query, label=label)
                if in_primary:
                    shown[tab] = False
                    continue
                in_inbox, _ = await self.client.list_messages(query="in:inbox", label=label)
                if in_inbox:
                    shown[tab] = True
        return shown


class GmailService:
    name = SERVICE
    title = "Gmail"
    link_again = RELINK_ALERT
    can = Can(
        tabs=frozenset(TABS.values()),
        labels=True,
        web_link=True,
        keeps_id=True,
        finds_sent=True,
        tells_deleted=True,
    )

    def __init__(self, google: GoogleAccounts) -> None:
        self.google = google

    def can_archive(self, account: LinkedAccount) -> bool:
        return True

    def client(self, account_id: int) -> GmailClient:
        client = GmailClient(
            self.google.oauth.config.gmail_url,
            lambda: self.google.access_token(account_id),
            lambda: self.google.forget_access_token(account_id),
        )
        client.tally = self.google.tally  # UC3
        return client

    def mailbox(self, account: LinkedAccount) -> GmailBox:
        return GmailBox(self.client(account.id), account.address)
