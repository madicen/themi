"""The services a person can add an account at (IN7), and signing in with an app password.

A module that reads mail or calendars says here which services it does it for: `offer` with one
of the services below, the use, and how to try a password there. Two modules can offer the same
service, one for its mail and one for its calendars; it's one account, with both uses. A service
that signs in on its own site (Google) gives where that starts instead.

An app password opens everything at its service, so what Themi may use it for is Themi's own
switches (`account_uses`) and nothing else. A new account starts with every use off: nothing is
read until its owner has said what for.

A service Themi doesn't know has `asks`: the servers its owner types in (IN8c). They're tried with
the password, and kept with the account.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from themi import clock
from themi.accounts.models import LinkedAccount, Member
from themi.accounts.store import AccountStore, InvalidValue
from themi.accounts.together import and_list
from themi.channels.outbox import Outbox, Priority
from themi.storage.secrets import Secret

log = logging.getLogger(__name__)

SAID_AFTER = timedelta(hours=1)  # not answering for less than this is nobody's business


DOES = {"mail": "mail", "calendar": "calendars", "contacts": "contacts", "tasks": "tasks",
        "groceries": "groceries"}  # fmt: skip


class WrongPassword(Exception):
    """The service refused it."""


class NoAnswer(Exception):
    """The service couldn't be reached, so nobody knows whether it's right."""


# Tries an address and its app password for one use, at the servers typed in (none, for a service
# Themi knows); raises one of the two above, or `InvalidValue` in words for them. What it gives
# back is kept with the account.
Try = Callable[[str, Secret, Mapping[str, str]], Awaitable[Mapping[str, str] | None]]


@dataclass(frozen=True)
class Ask:
    """One thing its owner types in, besides the address and the password."""

    name: str
    label: str
    start: str = ""  # what's there to begin with
    number: bool = False
    optional: bool = False


@dataclass(frozen=True)
class Service:
    """One service on "Add an account"."""

    name: str  # the `provider` of its accounts
    title: str
    says: str = ""  # the line under it; empty: what an app password there is for
    order: int = 50
    steps: tuple[str, ...] = ()  # how to make an app password there
    cancels: str = ""  # what else ends the password, said when it's entered
    why_lost: str = ""  # the usual reason it's refused later
    lost: str = ""  # in place of `LOST`, when its sign-in is refused; `{address}`
    cant: dict[str, str] = field(default_factory=dict[str, str])  # what it never can, by use
    go: str = ""  # added on a page of its own, not with a password: that page
    start: str = ""  # or signed in to on its own site: where that's asked for (a POST)
    after: str = ""  # said when an account signed in to there is removed
    about: tuple[str, ...] = ()  # said before going there
    own_section: bool = False  # its accounts are in a section of their own on Accounts
    asks: tuple[Ask, ...] = ()  # IN8c: how it's reached, typed in
    asks_help: str = ""  # said under them
    company: str = ""  # who runs it, where that's another name
    called: str = ""  # in a sentence, where the title doesn't fit in one
    secret: str = "app password"  # IN18: what's entered there, where that's something else
    opens: str = (
        "An app password opens all of your mail and calendars. Themi's own switches are "
        "the only limit on what it uses."
    )  # said where it's entered
    refused: str = (
        "That wasn't accepted. It has to be an app password, not the one you usually sign in with."
    )
    # What's entered says whose account it is, so its address isn't asked for. Raises as a `Try`.
    whose: Callable[[Secret], Awaitable[str]] | None = None
    words: dict[str, str] = field(default_factory=dict[str, str])  # what a use does there

    @property
    def spoken(self) -> str:
        return self.called or self.title


ICLOUD = Service(
    "icloud", "iCloud", order=20,
    steps=(
        "Sign in at account.apple.com.",
        "Open Sign-In and Security, then App-Specific Passwords.",
        "Make one called Themi, and copy it here.",
    ),
    cancels="If you change your Apple password, Apple cancels this one too, and Themi asks you "
    "for a new one.",
    why_lost="That happens when you change your Apple password.",
)  # fmt: skip
_MAKE_ONE = (
    "Its settings, under security or passwords, have a page for app passwords. Make one called "
    "Themi, and copy it here.",
)
FASTMAIL = Service(
    "fastmail", "Fastmail", order=40,
    steps=(
        f"{_MAKE_ONE[0]} It can be limited to mail, or to calendars, if that's all you want "
        "Themi to use.",
    ),
)  # fmt: skip
YAHOO = Service(
    "yahoo", "Yahoo", order=50, steps=_MAKE_ONE,
    cant={"calendar": "Themi can't read Yahoo's"},
)  # fmt: skip
OTHER_MAIL = Service(
    "other", "Another mail service", "You type in its server names", order=60, steps=_MAKE_ONE,
    lost="Themi can't read {address} any more: its mail server stopped accepting the password. A "
    "new one can go in on Accounts, whenever it suits.",
    asks=(
        Ask("imap", "Server for reading mail (IMAP)"),
        Ask("imap_port", "Its port", "993", number=True),
        Ask("smtp", "Server for sending mail (SMTP)"),
        Ask("smtp_port", "Its port", "465", number=True),
    ),
    asks_help="The service's help pages have these, often under IMAP and SMTP. Only encrypted "
    "connections are used.",
    called="The mail server",
)  # fmt: skip
OTHER_CALENDAR = Service(
    "other_calendar", "Another calendar service", "You type in its CalDAV address", order=70,
    steps=_MAKE_ONE,
    lost="Themi can't read {address} any more: its calendar server stopped accepting the "
    "password. A new one can go in on Accounts, whenever it suits.",
    asks=(
        Ask("calendars", "Calendar address (CalDAV)"),
        Ask("name", "The name you sign in with, if it isn't your address", optional=True),
    ),
    asks_help="The service's help pages have it, often under CalDAV. The server's name alone is "
    "often enough. Only encrypted connections are used.",
    called="The calendar server",
)  # fmt: skip

LOST = (
    "Themi can't read {address} any more: {title} stopped accepting its {secret}. A new one "
    "can go in on Accounts, whenever it suits."
)


def lost_words(service: Service) -> str:
    return service.lost or LOST.replace("{title}", service.title).replace(
        "{secret}", service.secret
    )


class Connections:
    def __init__(self, store: AccountStore, outbox: Outbox) -> None:
        self.store = store
        self.outbox = outbox
        self._services: dict[str, Service] = {}
        self.when_removed: list[Callable[[LinkedAccount], None]] = []
        self._tries: dict[str, dict[str, Try]] = {}
        self._asked: dict[str, set[str]] = {}

    # ----- which services there are ------------------------------------------------------

    def offer(self, service: Service, use: str = "", tried: Try | None = None) -> None:
        self._services[service.name] = service
        if tried is not None:
            self._tries.setdefault(service.name, {})[use] = tried
        elif use:
            self._asked.setdefault(service.name, set()).add(use)

    def services(self) -> list[Service]:
        return sorted(map(self._as_it_is, self._services.values()), key=lambda s: s.order)

    def service(self, name: str) -> Service | None:
        found = self._services.get(name)
        return self._as_it_is(found) if found is not None else None

    def _as_it_is(self, service: Service) -> Service:
        """Its line says only what this Themi has on for it."""
        does = and_list([DOES[u] for u in self.uses(service.name) if u in DOES])
        if service.says or not does:
            return service
        return replace(service, says=f"{does[:1].upper()}{does[1:]}, with an app password")

    def anywhere(self, use: str) -> bool:
        """Whether an account at some service here can be used for that."""
        return any(
            use in self._tries.get(name, {}) or use in self._asked.get(name, ())
            for name, service in self._services.items() if not service.own_section
        )  # fmt: skip

    def takes_password(self, name: str) -> bool:
        return bool(self._tries.get(name))

    def uses(self, name: str) -> tuple[str, ...]:
        """What an app password there can be used for, of what this Themi has on."""
        return tuple(sorted(self._tries.get(name, {}), key=lambda u: (u != "mail", u)))

    def not_allowed_yet(self, account: LinkedAccount) -> tuple[str, ...]:
        """What this Themi has on for an account's service, that its owner hasn't let it do: the
        module came later, or they said no. Signing in there again asks."""
        return tuple(sorted(self._asked.get(account.provider, set()) - set(account.uses)))

    # ----- signing in with an app password ------------------------------------------------

    async def add(
        self,
        member: Member,
        name: str,
        address: str,
        password: Secret,
        servers: Mapping[str, str] | None = None,
    ) -> LinkedAccount:
        """A new account, every use off; one of theirs already here gets the new password.
        Raises `WrongPassword`, `NoAnswer`, or `InvalidValue` in words for them."""
        service = self._services.get(name)
        if service is not None and service.whose is not None and self._tries.get(name):
            address = await self._whose(service.whose, service, password)
        address = address.strip().lower()
        if "@" not in address or not password.reveal().strip():
            raise InvalidValue("It needs the whole email address and the app password.")
        password, kept, uses = await self._accepted(name, address, password, servers or {})
        there = self.store.linked_account_by_address(name, address)
        if there is not None:
            if there.member_id != member.id:
                raise InvalidValue(f"{address} is already linked by someone else here.")
            return self._renew(there, password, kept, uses)
        with self.store.db.transaction():
            account = self.store.add_linked_account(
                member, member.id, name, address, password, uses=uses, kind="password"
            )
            self.store.set_account_servers(account.id, kept)
            for use in account.uses:
                account = self.store.switch_account_use(member, account.id, use, False)
        log.info("Linked a %s account (%s) for member %s", name, account.id, member.id)
        return account

    async def new_password(
        self, member: Member, account: LinkedAccount, password: Secret
    ) -> LinkedAccount:
        """The same account, working again, with its uses as they were, less any that this
        password doesn't open."""
        if account.member_id != member.id or account.kind != "password":
            raise InvalidValue("That account isn't one of yours.")
        if not password.reveal().strip():
            raise InvalidValue("There's nothing in the box.")
        service = self._services.get(account.provider)
        if service is not None and service.whose is not None:
            theirs = await self._whose(service.whose, service, password)
            if theirs != account.address:
                raise InvalidValue(f"That one is for {theirs}, not {account.address}.")
        password, kept, uses = await self._accepted(
            account.provider, account.address, password, account.servers
        )
        return self._renew(account, password, kept, uses)

    @staticmethod
    async def _whose(
        whose: Callable[[Secret], Awaitable[str]], service: Service, password: Secret
    ) -> str:
        if not password.reveal().strip():
            raise InvalidValue(f"It needs the {service.secret}.")
        return await whose(Secret(password.reveal().strip()))

    def _renew(
        self,
        account: LinkedAccount,
        password: Secret,
        servers: Mapping[str, str],
        opened: Collection[str],
    ) -> LinkedAccount:
        refused = set(self.uses(account.provider)) - set(opened)
        with self.store.db.transaction():
            self.store.replace_refresh_token(account.id, password)
            self.store.set_account_servers(account.id, servers)
            self.store.set_linked_account_enabled(account.id, True)
            if refused & set(account.uses):
                self.store.set_account_uses(account.id, set(account.uses) - refused)
        return self.store.get_linked_account(account.id)

    async def _accepted(
        self, name: str, address: str, password: Secret, servers: Mapping[str, str]
    ) -> tuple[Secret, dict[str, str], tuple[str, ...]]:
        """Tried for each use before it's kept: what to keep with it, and the uses it opens. Some
        services make one for mail alone, so opening one of them is enough. Services show it in
        groups, and it's often copied with the spaces round it."""
        tries = self._tries.get(name)
        if not tries:
            raise InvalidValue("That service isn't on in this Themi.")
        password = Secret(password.reveal().strip())
        kept: dict[str, str] = {}
        opened: list[str] = []
        for use, tried in tries.items():
            try:
                kept |= await tried(address, password, servers) or {}
            except WrongPassword:
                continue
            opened.append(use)
        if not opened:
            raise WrongPassword
        return password, kept, tuple(opened)

    # ----- what each account is used for --------------------------------------------------

    def can_use(self, account: LinkedAccount) -> tuple[str, ...]:
        """The uses its owner can switch: what its sign-in allows, and for an app password
        whatever Themi has since learned to do there. For a service with a section of its own
        (Google), mail and calendars only: the others have switches where they're used."""
        able = set(account.uses)
        if account.kind == "password":
            able |= set(self.uses(account.provider))
        service = self._services.get(account.provider)
        if service is None or service.own_section:
            able -= {"contacts", "tasks", "groceries"}
        return tuple(u for u in DOES if u in able)

    async def use_for(
        self, member: Member, account: LinkedAccount, wanted: set[str]
    ) -> LinkedAccount:
        """A use it hasn't had is tried first: its app password may not open that, and finding
        out while reading would look like the whole account being refused. Raises
        `WrongPassword` or `NoAnswer`."""
        able = self.can_use(account)
        tries = self._tries.get(account.provider, {})
        new = (wanted & set(able)) - set(account.uses)
        for use in sorted(new & set(tries)):
            await tries[use](account.address, self.store.refresh_token(account.id), account.servers)
        with self.store.db.transaction():
            if new:
                self.store.set_account_uses(account.id, {*account.uses, *new})
            for use in set(able) & ({*account.uses} | new):
                account = self.store.switch_account_use(member, account.id, use, use in wanted)
        return account

    def remove(self, member: Member, account: LinkedAccount) -> str:
        """Gone from here, with what Themi read from it. What's left for its owner to do at the
        service, in words."""
        self.store.remove_linked_account(member, account.id)
        for forget in self.when_removed:
            forget(account)
        service = self.service(account.provider)
        if service is not None and service.after:
            return service.after
        if account.kind == "password":
            return "Its app password can be cancelled where you made it."
        return ""

    # ----- one that stopped working --------------------------------------------------------

    async def lost(self, account: LinkedAccount) -> None:
        """Its sign-in was refused: `lost_access`, in its service's words."""
        service = self.service(account.provider) or Service(account.provider, account.provider)
        await lost_access(self.store, self.outbox, account, lost_words(service))

    def silent_since(self, account: LinkedAccount) -> datetime | None:
        """Since when a use of it that's on hasn't answered, once that's worth saying."""
        since = min(
            (
                r.failing_since
                for r in (self.store.account_reading(account.id, u) for u in account.uses
                          if account.used_for(u))
                if r.failing_since is not None
            ),
            default=None,
        )  # fmt: skip
        return since if since is not None and clock.now() - since >= SAID_AFTER else None


async def lost_access(
    store: AccountStore, outbox: Outbox, account: LinkedAccount, words: str
) -> None:
    """An account whose sign-in is refused is switched off, and its owner told once, whichever
    of its uses found out first; `words` has `{address}` in it."""
    store.set_linked_account_enabled(account.id, False)
    if store.account_loss_known(account.id):
        return
    store.account_loss_told(account.id)
    await outbox.send(
        store.get_member(account.member_id),
        words.format(address=account.address),
        priority=Priority.NORMAL,
        kind="system",  # once per loss: only linking it again clears that it was told
    )
    log.warning("Lost access to %s account %s; told its owner", account.provider, account.id)
