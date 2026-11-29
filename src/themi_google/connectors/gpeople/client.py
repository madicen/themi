"""A small Google People API client (v1) over `httpx`, read-only (F66g, idea #298).

Only `people:searchContacts`: a person's own contacts, by name, with their names, phone
numbers, email addresses and birthdays. Google asks for one search with an empty query
first, to warm its cache, so the first search of each client sends that. Like the Tasks
client, a 401 drops the cached access token and retries once. Nothing is ever written.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from themi.http import tls
from themi.storage.secrets import Secret
from themi.usage import NO_TALLY, Tally

log = logging.getLogger(__name__)

TIMEOUT = 20.0
READ_MASK = "names,phoneNumbers,emailAddresses,birthdays"
PAGE = 10  # the most searchContacts returns at once is 30; a name rarely needs more

TokenSource = Callable[[], Awaitable[Secret]]


class PeopleError(Exception):
    pass


@dataclass(frozen=True)
class Contact:
    name: str
    phones: tuple[str, ...] = ()
    emails: tuple[str, ...] = ()
    birthday: str = ""  # "4 March", or "4 March 1990"


class PeopleClient:
    tally: Tally = NO_TALLY  # UC3: the Google meter, from GoogleAccounts

    def __init__(
        self, base_url: str, token: TokenSource, on_unauthorized: Callable[[], None]
    ) -> None:
        self.base = f"{base_url.rstrip('/')}/v1"
        self.token = token
        self.on_unauthorized = on_unauthorized
        self._warm = False

    async def search(self, query: str) -> list[Contact]:
        if not self._warm:  # Google's guide: an empty search first warms the cache
            await self._request({"query": "", "readMask": READ_MASK})
            self._warm = True
        body = await self._request(
            {"query": query, "readMask": READ_MASK, "pageSize": str(PAGE)}
        )
        return [_contact(r.get("person") or {}) for r in body.get("results", [])]

    async def _request(self, params: dict[str, str]) -> dict[str, Any]:
        for attempt in (1, 2):
            token = await self.token()
            try:
                async with httpx.AsyncClient(verify=tls(), timeout=TIMEOUT) as client:
                    response = await client.get(
                        f"{self.base}/people:searchContacts",
                        params=params,
                        headers={"Authorization": f"Bearer {token.reveal()}"},
                    )
            except httpx.HTTPError as exc:
                raise PeopleError(
                    f"Google contacts couldn't be reached ({type(exc).__name__})"
                ) from exc
            self.tally(response.status_code)
            if response.status_code == 401 and attempt == 1:
                self.on_unauthorized()
                continue
            if response.status_code == 200:
                return response.json() if response.content else {}
            if response.status_code == 403:
                raise PeopleError("Google contacts aren't allowed for this account")
            log.info("Google People returned HTTP %s", response.status_code)
            raise PeopleError(f"Google contacts returned HTTP {response.status_code}")
        raise AssertionError("unreachable")


def _contact(person: dict[str, Any]) -> Contact:
    names = person.get("names") or [{}]
    name = str(names[0].get("displayName") or "").strip()
    phones = tuple(
        str(p.get("value")).strip() for p in person.get("phoneNumbers") or [] if p.get("value")
    )
    emails = tuple(
        str(e.get("value")).strip() for e in person.get("emailAddresses") or [] if e.get("value")
    )
    return Contact(name, phones, emails, _birthday(person.get("birthdays") or []))


def _birthday(birthdays: list[dict[str, Any]]) -> str:
    for b in birthdays:
        d = b.get("date") or {}
        if d.get("month") and d.get("day"):
            when = date(int(d.get("year") or 2000), int(d["month"]), int(d["day"]))
            words = f"{when.day} {when:%B}"
            return f"{words} {d['year']}" if d.get("year") else words
    return ""
