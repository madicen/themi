"""Outlook's mail, as one of the mail services (IN11a, IN11b; the Themi Mail Plan, "Outlook").

- What changed is asked of the inbox alone. The place to carry on from is an address Microsoft
  gives, and Microsoft forgets it after a while: `PlaceGone`.
- A change to a message comes as the message again, read or not, with nothing to say it isn't new.
  So everything recent there is told as new, and the hub leaves out what it has.
- A message that left the inbox was put away or deleted: Microsoft doesn't say which, and it counts
  as archived.
- The message itself is read from the original, like IMAP's.
- Mail that Outlook marks "other" is treated like a Gmail tab. Microsoft has no way to ask whether
  someone has Focused Inbox on.
- Nothing is sent from it yet (IN11c).
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Any
from urllib.parse import quote

from themi import clock
from themi.accounts import LinkedAccount
from themi.mail import (
    AccessLost,
    Can,
    Changes,
    Mailbox,
    Message,
    NotAnswering,
    PlaceGone,
    SlowDown,
    Started,
)
from themi.mail.raw import read_raw
from themi_microsoft.graph import (
    AccountGraph,
    Busy,
    Graph,
    GraphError,
    NotThere,
    PlaceLost,
    Refused,
)
from themi_microsoft.sign_in import PROVIDER, MicrosoftAccounts

RECENT = timedelta(days=7)
AT_FIRST = 200  # messages, however busy the week was
PAGE = "odata.maxpagesize=100"
OTHER = "other"
LOST = (
    "Themi can't read {address} any more: Microsoft stopped accepting its sign-in. Signing in "
    "again on Accounts fixes it, whenever it suits."
)


@contextmanager
def _said_plainly() -> Generator[None]:
    try:
        yield
    except Refused as exc:
        raise AccessLost(str(exc)) from exc
    except Busy as exc:
        raise SlowDown(str(exc), exc.seconds) from exc
    except PlaceLost as exc:
        raise PlaceGone(str(exc)) from exc
    except GraphError as exc:
        raise NotAnswering(str(exc)) from exc


def _moment(value: Any) -> datetime:
    return datetime.fromisoformat(str(value))


def _path(message_id: str) -> str:
    return f"/me/messages/{quote(message_id, safe='')}"


class OutlookBox:
    """One person's mailbox (`themi.mail.service.Mailbox`)."""

    def __init__(self, graph: AccountGraph) -> None:
        self.graph = graph
        self._inbox_id = ""

    async def _inbox(self) -> str:
        if not self._inbox_id:
            found = await self.graph.get("/me/mailFolders/inbox", {"$select": "id"})
            self._inbox_id = str(found.get("id", ""))
        return self._inbox_id

    # ----- what's new --------------------------------------------------------------------

    async def _pages(
        self, path: str, params: dict[str, str] | None = None
    ) -> tuple[dict[str, dict[str, Any]], str]:
        """What each message changed since is now, by id, and the place after them."""
        found: dict[str, dict[str, Any]] = {}
        while True:
            page = await self.graph.get(path, params, prefer=PAGE)
            for item in page.get("value", []):
                found.pop(str(item["id"]), None)  # the last word on it, in its order
                found[str(item["id"])] = item
            if page.get("@odata.nextLink"):
                path, params = str(page["@odata.nextLink"]), None
            elif page.get("@odata.deltaLink"):
                return found, str(page["@odata.deltaLink"])
            else:
                raise GraphError("Microsoft gave no place to carry on from")

    @staticmethod
    def _recent(found: dict[str, dict[str, Any]]) -> list[str]:
        """Those in the inbox that came lately, oldest first. What isn't new says when it came
        only sometimes."""
        since = clock.now() - RECENT
        came = [
            (_moment(item["receivedDateTime"]), message_id)
            for message_id, item in found.items()
            if "@removed" not in item and item.get("receivedDateTime")
        ]
        return [m for at, m in sorted(came, key=lambda c: c[0]) if at >= since]

    async def start(self) -> Started:
        since = f"{clock.now() - RECENT:%Y-%m-%dT%H:%M:%SZ}"
        with _said_plainly():
            found, place = await self._pages(
                "/me/mailFolders/inbox/messages/delta",
                {
                    "$select": "id,receivedDateTime,isRead",
                    "$filter": f"receivedDateTime ge {since}",
                },
            )
        return Started(self._recent(found)[-AT_FIRST:], place)

    async def changes(self, place: str) -> Changes:
        with _said_plainly():
            found, after = await self._pages(place)
        handled = [
            (message_id, "archived" if "@removed" in item else "read")
            for message_id, item in found.items()
            if "@removed" in item or item.get("isRead")
        ]
        return Changes(self._recent(found), handled, after)

    # ----- reading -----------------------------------------------------------------------

    async def fetch(self, message_id: str) -> Message | None:
        wanted = "receivedDateTime,isRead,parentFolderId,inferenceClassification,webLink"
        with _said_plainly():
            try:
                about = await self.graph.get(_path(message_id), {"$select": wanted})
                raw = await self.graph.raw(f"{_path(message_id)}/$value")
            except NotThere:
                return None
            in_inbox = about.get("parentFolderId") == await self._inbox()
        message = read_raw(
            raw, id=message_id, received_at=_moment(about["receivedDateTime"]),
            in_inbox=in_inbox, unread=not about.get("isRead"),
        )  # fmt: skip
        link = str(about.get("webLink") or "")
        return replace(
            message,
            tab=OTHER if about.get("inferenceClassification") == OTHER else "",
            web_link=link if link.startswith("https://") else "",
        )

    async def original(self, message_id: str) -> bytes | None:
        with _said_plainly():
            try:
                return await self.graph.raw(f"{_path(message_id)}/$value")
            except NotThere:
                return None

    def link(self, message_id: str) -> str | None:
        return None  # each message says its own

    async def tabs_shown(self, tabs: frozenset[str]) -> dict[str, bool]:
        return {}

    # ----- changing ----------------------------------------------------------------------

    async def mark_read(self, message_id: str) -> None:
        with _said_plainly():
            await self.graph.send("PATCH", _path(message_id), {"isRead": True})

    async def archive(self, message_id: str) -> str:
        with _said_plainly():
            return await self._move(message_id, "archive", from_inbox=True)

    async def put_back(self, message_id: str) -> str:
        with _said_plainly():
            return await self._move(message_id, "inbox", from_inbox=False)

    async def _move(self, message_id: str, to: str, *, from_inbox: bool) -> str:
        """Only one that's still where it's moved from: its owner may have filed it since."""
        now = await self.graph.get(_path(message_id), {"$select": "parentFolderId"})
        if (now.get("parentFolderId") == await self._inbox()) != from_inbox:
            return message_id
        moved = await self.graph.send("POST", f"{_path(message_id)}/move", {"destinationId": to})
        return str(moved.get("id") or message_id)

    async def label(self, message_id: str, name: str) -> None:
        raise NotAnswering("Outlook has no labels that Themi uses")

    async def send(self, message: EmailMessage, thread_id: str | None = None) -> str:
        raise NotAnswering("Themi doesn't send from Outlook yet")

    async def has_sent(self, message_id_header: str) -> bool:
        return False


class OutlookMail:
    name = PROVIDER
    title = "Outlook"
    link_again = LOST
    can = Can(tabs=frozenset({OTHER}), web_link=True, keeps_id=True, sends=False)

    def __init__(self, accounts: MicrosoftAccounts) -> None:
        self.graph = Graph(accounts)

    def can_archive(self, account: LinkedAccount) -> bool:
        return True

    def mailbox(self, account: LinkedAccount) -> Mailbox:
        return OutlookBox(self.graph.of(account.id))
