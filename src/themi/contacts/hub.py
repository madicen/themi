"""Every source of a member's own contacts, asked as one (IN13).

Only the asking person's own accounts are ever searched, and only the ones they've let Themi use
for this. Nothing is kept, and nothing is written to anyone's contacts. Names, numbers and
addresses aren't logged.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from themi.accounts import LinkedAccount, Member
from themi.accounts.store import AccountStore
from themi.contacts.contact import Contact, merged

log = logging.getLogger(__name__)

USE = "contacts"  # `LinkedAccount.uses`
NONE_ADDED = (
    "{name} has no account whose contacts Themi can look in. They can add one on Accounts. Say so; "
    "never guess a number."
)
NOT_CHOSEN = (
    "{name} hasn't let Themi look in their {title}. It's their own choice, on Accounts, under that "
    "account. Say so plainly; never guess a number."
)


class ContactsError(Exception):
    """They couldn't be read, in a few words."""


class AccessLost(ContactsError):
    """The service refuses the account's sign-in."""


class ContactBook(Protocol):
    """One account's contacts."""

    @property
    def title(self) -> str: ...  # "Google contacts"

    async def search(self, query: str) -> list[Contact]:
        """Those with a word of their name beginning with each word of `query`. Raises
        `ContactsError`."""
        ...


class ContactSource(Protocol):
    @property
    def name(self) -> str: ...

    def books(self, member: Member) -> list[ContactBook]:
        """What this member lets Themi search now."""
        ...

    def why_not(self, member: Member) -> str:
        """How they'd let it, in words for the model; empty when there's nothing to say."""
        ...


@dataclass(frozen=True)
class Found:
    people: list[Contact]
    failed: tuple[str, ...] = ()  # the books that couldn't be read


class Contacts:
    def __init__(self) -> None:
        self.sources: dict[str, ContactSource] = {}

    def register(self, source: ContactSource) -> None:
        self.sources[source.name] = source

    def _books(self, member: Member) -> list[ContactBook]:
        return [b for source in self.sources.values() for b in source.books(member)]

    def why_not(self, member: Member) -> str:
        """Why none of theirs can be searched; empty when some can."""
        if self._books(member):
            return ""
        said = [w for source in self.sources.values() if (w := source.why_not(member))]
        return " ".join(said) or NONE_ADDED.format(name=member.name)

    async def search(self, member: Member, query: str) -> Found:
        books = self._books(member)
        answers = await asyncio.gather(*(self._ask(member, b, query) for b in books))
        failed = [b.title for b, answer in zip(books, answers, strict=True) if answer is None]
        return Found(merged([a for a in answers if a is not None]), tuple(dict.fromkeys(failed)))

    @staticmethod
    async def _ask(member: Member, book: ContactBook, query: str) -> list[Contact] | None:
        try:
            return await book.search(query)
        except ContactsError as exc:
            log.info("%s of member %s: %s", book.title, member.id, exc)
            return None

    async def number_of(self, member: Member, name: str) -> str | None:
        """The number of the one person of that name who has one. None when it's not sure: two
        of them, or somewhere that didn't answer and may have another."""
        found = await self.search(member, name)
        with_one = [c for c in found.people if c.phones]
        return with_one[0].phones[0] if len(with_one) == 1 and not found.failed else None


class AccountContacts:
    """The contacts of the accounts at one service, each let by its own switch on Accounts."""

    def __init__(
        self,
        store: AccountStore,
        provider: str,
        title: str,
        search: Callable[[LinkedAccount, str], Awaitable[list[Contact]]],
        lost: Callable[[LinkedAccount], Awaitable[None]],
    ) -> None:
        self.store = store
        self.name = provider
        self.title = title
        self._search = search
        self._lost = lost

    def _accounts(self, member: Member) -> list[LinkedAccount]:
        return [a for a in self.store.linked_accounts(member.id) if a.provider == self.name]

    def books(self, member: Member) -> list[ContactBook]:
        return [_AccountBook(self, a) for a in self._accounts(member) if a.used_for(USE)]

    def why_not(self, member: Member) -> str:
        if not any(a.enabled and not a.retired for a in self._accounts(member)):
            return ""
        return NOT_CHOSEN.format(name=member.name, title=self.title)

    async def search(self, account: LinkedAccount, query: str) -> list[Contact]:
        try:
            return await self._search(account, query)
        except AccessLost:
            await self._lost(account)
            raise


@dataclass(frozen=True)
class _AccountBook:
    source: AccountContacts
    account: LinkedAccount

    @property
    def title(self) -> str:
        return self.source.title

    async def search(self, query: str) -> list[Contact]:
        return await self.source.search(self.account, query)
