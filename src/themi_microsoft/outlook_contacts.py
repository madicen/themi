"""Outlook's contacts, looked someone up in by name (IN13).

Microsoft's pages don't say that contacts can be searched or filtered by name, so an account's are
read whole, only when it's asked, and kept in memory for a few minutes: one question is often
several searches. Nothing is written down.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from themi import clock
from themi.accounts import LinkedAccount
from themi.contacts import AccessLost, Contact, ContactsError, birthday_words, matches
from themi_microsoft.graph import AccountGraph, Graph, GraphError, Refused

KEPT_FOR = timedelta(minutes=5)
MOST = 10_000  # in one account
NO_YEAR = 1604  # what Outlook has for a birthday with no year
WANTED = (
    "id,displayName,givenName,surname,nickName,companyName,mobilePhone,homePhones,businessPhones,"
    "emailAddresses,birthday"
)


class OutlookContacts:
    def __init__(self, graph: Graph) -> None:
        self.graph = graph
        self._read: dict[int, tuple[datetime, list[dict[str, Any]]]] = {}

    async def search(self, account: LinkedAccount, query: str) -> list[Contact]:
        read_at, people = self._read.get(account.id, (None, []))
        if read_at is None or clock.now() - read_at > KEPT_FOR:
            try:
                people = await self._all(self.graph.of(account.id))
            except Refused as exc:
                raise AccessLost(str(exc)) from exc
            except GraphError as exc:
                raise ContactsError(str(exc)) from exc
            self._read[account.id] = (clock.now(), people)
        return [
            _contact(p) for p in people
            if matches(query, _name(p), *(str(p.get(k) or "") for k in ("nickName", "companyName")))
        ]  # fmt: skip

    def forget(self, account_id: int) -> None:
        self._read.pop(account_id, None)

    async def _all(self, graph: AccountGraph) -> list[dict[str, Any]]:
        """Of their main folder, and of the folders they've made."""
        folders = await self._pages(graph, "/me/contactFolders", "id")
        paths = [f"/me/contactFolders/{quote(str(f['id']), safe='')}/contacts" for f in folders]
        found: dict[str, dict[str, Any]] = {}
        for path in ("/me/contacts", *paths):  # it may be among the folders too
            for each in await self._pages(graph, path, WANTED):
                found.setdefault(str(each["id"]), each)
        return list(found.values())

    @staticmethod
    async def _pages(graph: AccountGraph, path: str, wanted: str) -> list[dict[str, Any]]:
        page = await graph.get(path, {"$select": wanted, "$top": "100"})
        found: list[dict[str, Any]] = list(page.get("value", []))
        while page.get("@odata.nextLink") and len(found) < MOST:
            page = await graph.get(str(page["@odata.nextLink"]))
            found += page.get("value", [])
        return found


def _name(raw: dict[str, Any]) -> str:
    whole = " ".join(str(raw.get(k) or "") for k in ("givenName", "surname")).strip()
    return str(raw.get("displayName") or whole or raw.get("companyName") or "").strip()


def _contact(raw: dict[str, Any]) -> Contact:
    phones = [raw.get("mobilePhone"), *(raw.get("homePhones") or []),
              *(raw.get("businessPhones") or [])]  # fmt: skip
    emails = [e.get("address") for e in raw.get("emailAddresses") or []]
    return Contact(
        _name(raw),
        tuple(str(p).strip() for p in phones if p),
        tuple(str(e).strip() for e in emails if e),
        _birthday(str(raw.get("birthday") or "")),
    )


def _birthday(said: str) -> str:
    try:
        when = datetime.fromisoformat(said[:10])
    except ValueError:
        return ""
    return birthday_words(when.month, when.day, None if when.year <= NO_YEAR else when.year)
