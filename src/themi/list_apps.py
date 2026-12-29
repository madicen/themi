"""Lists in someone's own account at another service, for a feature that keeps one in step (IN19).

A service with lists (Todoist, Microsoft To Do) registers a `ListApp`; a feature says which use it
has for them (`wanted`: "groceries"). Each service then offers that use on Accounts, where the
account's owner switches it on. Neither has to know the other, or which was installed first.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol

from themi.accounts import LinkedAccount


class ListAppError(Exception):
    """The service couldn't be asked, or refused a change; tried again later."""


class ListAccessLost(ListAppError):
    """The service refuses the account's sign-in."""


@dataclass(frozen=True)
class ListItem:
    id: str
    text: str
    done: bool = False


class AppList(Protocol):
    """One list. Every method raises `ListAppError`."""

    @property
    def id(self) -> str: ...

    async def items(self, known: Collection[str]) -> list[ListItem]:
        """What's open on it, and which of the `known` ones are done. A known one that isn't here
        was deleted, or moved to another list."""
        ...

    async def add(self, text: str) -> str: ...

    async def check(self, item_id: str) -> None: ...

    async def remove(self, item_id: str) -> None: ...


class ListApp(Protocol):
    @property
    def name(self) -> str: ...  # `LinkedAccount.provider`

    @property
    def title(self) -> str: ...

    def offer(self, use: str) -> None:
        """An account there can be used for this too."""
        ...

    async def open(self, account: LinkedAccount, called: str) -> AppList:
        """The list with that name, made if there is none."""
        ...


class ListApps:
    def __init__(self) -> None:
        self.apps: dict[str, ListApp] = {}
        self._uses: set[str] = set()

    def register(self, app: ListApp) -> None:
        self.apps[app.name] = app
        for use in sorted(self._uses):
            app.offer(use)

    def wanted(self, use: str) -> None:
        self._uses.add(use)
        for app in self.apps.values():
            app.offer(use)
