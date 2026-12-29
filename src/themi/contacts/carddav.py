"""Contacts at any service with CardDAV (IN13): found from its address by the standard's path
(RFC 6764, 6352), and searched there by name, so only the ones that match are ever read.

Asking, and the care taken with the password and where a server leads, are the calendars'
(`themi.calendars.caldav.Client`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import urljoin, urlsplit
from xml.sax.saxutils import quoteattr

from themi import calendars
from themi.accounts import LinkedAccount
from themi.calendars.caldav import DAV, SPACES, XML, Client, SignIn, href_of, listed
from themi.contacts.contact import WORD, Contact, matches
from themi.contacts.hub import AccessLost, ContactsError
from themi.contacts.vcard import read_card
from themi.public import Public
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

CARD = "{urn:ietf:params:xml:ns:carddav}"


class NoContacts(ContactsError):
    """Something's there, and it isn't anyone's contacts."""


class CardDavContacts:
    """At one company; or, without a `start`, wherever each account's owner typed in."""

    def __init__(
        self, password: Callable[[int], Secret], public: Public, start: str = "", domain: str = ""
    ) -> None:
        self.password = password
        self.public = public
        self.start = start
        self.domain = domain
        self._found: dict[tuple[int, str, str], list[str]] = {}

    async def search(self, account: LinkedAccount, query: str) -> list[Contact]:
        sign_in = SignIn(
            self.start or account.servers.get("calendars", ""),
            account.servers.get("name") or account.address,
            self.password(account.id),
            self.domain,
        )
        key = (account.id, sign_in.start, sign_in.name)
        client = Client(self.public, sign_in)
        if key not in self._found:
            self._found[key] = await self._books(client)
        found: list[Contact] = []
        try:
            for book in self._found[key]:
                found += await self._matching(client, book, query)
        except ContactsError:
            del self._found[key]  # they may have moved: found again next time
            raise
        return found

    async def try_password(
        self, address: str, password: Secret, start: str = "", name: str = ""
    ) -> None:
        """Finds the contacts. Raises a `ContactsError`."""
        sign_in = SignIn(start or self.start, name or address, password, self.domain)
        await self._books(Client(self.public, sign_in))

    # ----- finding them -----------------------------------------------------------------

    async def _books(self, client: Client) -> list[str]:
        """The address of each of their address books."""
        start = client.sign_in.start
        tries = [urljoin(start, "/.well-known/carddav"), urljoin(start, "/")]
        if urlsplit(start).path not in ("", "/"):
            tries.insert(1, start)
        last: ContactsError = NoContacts("there are no contacts at that address")
        for url in tries:
            try:
                for at, props in await _props(client, url, "<D:current-user-principal/>"):
                    person = href_of(props, f"{DAV}current-user-principal")
                    books = await self._books_of(client, urljoin(at, person)) if person else []
                    if books:
                        return books
            except AccessLost:
                raise
            except ContactsError as exc:  # another of them may be the one
                last = exc
        raise last

    @staticmethod
    async def _books_of(client: Client, person: str) -> list[str]:
        for at, props in await _props(client, person, "<K:addressbook-home-set/>"):
            if home := href_of(props, f"{CARD}addressbook-home-set"):
                home = urljoin(at, home)
                return [
                    book
                    for book, about in await _props(client, home, "<D:resourcetype/>", depth=1)
                    if about.find(f"{DAV}resourcetype/{CARD}addressbook") is not None
                    and urlsplit(book).netloc == urlsplit(home).netloc
                ]
        return []

    # ----- searching ----------------------------------------------------------------------

    @staticmethod
    async def _matching(client: Client, book: str, query: str) -> list[Contact]:
        """The server is asked for names that hold each word anywhere; which of them begin a word
        is worked out here."""
        words = "".join(
            f'<K:text-match collation="i;unicode-casemap" match-type="contains">{_text(w)}'
            "</K:text-match>"
            for w in WORD.findall(query)
        )
        if not words:
            return []
        fields = "".join(
            f'<K:prop-filter name={quoteattr(f)} test="allof">{words}</K:prop-filter>'
            for f in ("FN", "NICKNAME", "ORG")
        )
        body = (
            f"<K:addressbook-query {SPACES}><D:prop><D:getetag/><K:address-data/></D:prop>"
            f'<K:filter test="anyof">{fields}</K:filter></K:addressbook-query>'
        )
        try:
            answer = await client.ask("REPORT", book, body, {**XML, "Depth": "1"})
            if answer.status != 207:
                raise ContactsError(f"the server answered {answer.status}")
            cards = [
                read_card(text)
                for _, props in listed(answer)
                if (text := props.findtext(f"{CARD}address-data"))
            ]
        except calendars.AccessLost as exc:
            raise AccessLost(str(exc)) from None
        except calendars.CalendarError as exc:
            raise ContactsError(str(exc)) from None
        return [c.contact for c in cards if c and matches(query, c.contact.name, *c.also)]


def _text(word: str) -> str:
    return word.replace("&", "&amp;").replace("<", "&lt;")


async def _props(client: Client, url: str, wanted: str, depth: int = 0) -> list[tuple[str, Any]]:
    try:
        return await client.props(url, wanted, depth)
    except calendars.AccessLost as exc:
        raise AccessLost(str(exc)) from None
    except calendars.CalendarError as exc:
        raise ContactsError(str(exc)) from None
