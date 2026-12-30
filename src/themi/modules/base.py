"""The module contract's plain parts: the base class, setup steps, jobs and errors."""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Literal, TypeVar

from themi.accounts.household import HouseholdSettings
from themi.accounts.preferences import Preferences
from themi.channels.kinds import MessageKind
from themi.migration.ownership import Owned
from themi.modules.settings import ModuleSettings, read_settings

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.core.tools import ToolGroup
    from themi.modules.context import ModuleContext
    from themi.modules.groups import ModuleGroup
    from themi.settings import Settings
    from themi.storage.secrets import Secret


T = TypeVar("T")


# CR19: what a module is, shown by kind (in this order) on the Modules page (SP4).
# A channel is how people talk to Themi; an AI provider answers; a capability is something
# Themi can do with what it's sent (voice notes, pictures) or make (pictures); a connector
# brings an outside service; a feature is everything else.
ModuleKind = Literal["channel", "ai", "capability", "connector", "feature"]
KINDS: tuple[ModuleKind, ...] = ("channel", "ai", "capability", "connector", "feature")


class ModuleError(Exception):
    """A module list that can't be loaded: a missing requirement, a cycle, a name twice,
    or a service asked for that nobody provided. The message names the modules involved."""


class LibraryMissing(Exception):
    """Raised by `build` when the Python library a module needs isn't installed (an
    optional extra left out of this install). Settings can't fix it: the image or venv
    needs the extra, so the report says that instead of "its settings aren't there"."""

    def __init__(self, library: str, extra: str) -> None:
        super().__init__(
            f"the {library} library is missing "
            f"(it comes with the {extra} extra: pip install 'themi[{extra}]', "
            "or a Themi image built with it)"
        )
        self.library = library
        self.extra = extra


@dataclass(frozen=True)
class PeriodicTask:
    name: str
    every: timedelta
    run: Callable[[], Awaitable[object]]
    prompt: bool = False  # AR3: someone waits for it, so no other job holds it up


@dataclass(frozen=True)
class AccountNeed:
    """SP3a: what someone links on the website before the module does anything (a Google
    account, the dishwasher), where, and who: each person who wants it, or an admin for
    the household. The Modules page shows it until `Module.accounts_linked` says so."""

    what: str  # "a Google account"
    where: str  # "/accounts"
    who: Literal["each person", "an admin", "anyone"] = "each person"
    # SP3b: a query that finds a row once it's linked (by anyone), for `accounts_linked`
    linked_when: str = ""
    # F83g: said when one is linked and this install lacks the module's library
    already: str = ""
    step: str = "Link it"  # MP10: the button that leads there
    asks: str = "an account to link"  # MP11: what it takes, on a card of one that's off


@dataclass(frozen=True)
class Outside:
    """TP1: what a module contacts outside the home, in words for its page, and when:

    always   it's no use without it
    part     only for one thing it does (`what`); the rest works at home
    chosen   only for what a person turns on for themselves (`what`), with Private on too
    address  it depends on the address it's given (an AI server, which may be at home)
    never    it contacts nothing itself (`STAYS_HOME`)

    Private (TP2) goes by this, not by the module's kind: Safeway is a feature, and goes
    outside. What a module reaches only through another one that's on is that one's to say."""

    who: str = ""  # "Google"
    when: Literal["always", "part", "chosen", "address", "never"] = "always"
    what: str = ""  # "a cookbook kept in Google Docs"

    @property
    def words(self) -> str:
        if self.when == "never":
            return "Nothing outside your home, itself"
        said = self.who[:1].upper() + self.who[1:]
        return f"{said}, for {self.what}" if self.what else said


STAYS_HOME = Outside(when="never")


@dataclass(frozen=True)
class Said:
    """MP12: a line of a module's sample chat: Themi's, or (`me`) the person's."""

    words: str
    me: bool = False


def as_job(fn: Callable[[], object]) -> Callable[[], Awaitable[object]]:
    """Wrap a quick synchronous job so the scheduler can await it."""

    async def run() -> object:
        return fn()

    return run


class ModuleSetup:
    """What a module is built from (CR5a, CR5b): the app's core settings, the environment
    and themi.toml's module sections (for module settings), and objects modules share (one
    Cozyla client for two modules)."""

    def __init__(
        self,
        settings: Settings,
        section: dict[str, object] | None = None,
        shared: dict[str, object] | None = None,
        *,
        module: str = "",
        sections: dict[str, dict[str, object]] | None = None,
        stored: dict[str, dict[str, Secret]] | None = None,
    ) -> None:
        self.settings = settings
        self.section = section or {}
        self._shared = {} if shared is None else shared
        self.module = module
        self.sections = sections or ({module: self.section} if module else {})
        self.stored = stored or {}  # SP2: secrets kept on the Modules page, by module

    def shared(self, key: str, make: Callable[[], T]) -> T:
        if key not in self._shared:
            self._shared[key] = make()
        return self._shared[key]  # type: ignore[return-value]

    def read[S: ModuleSettings](self, model: type[S], module: str = "") -> S:
        """A module's settings: this module's, or another's it builds on (Google's, for the
        cookbook). Raises SettingsProblem with lines for the person."""
        name = module or self.module
        key = f"settings:{name}:{model.__name__}"
        return self.shared(
            key,
            lambda: read_settings(
                model,
                self.settings.environment,
                self.sections.get(name, {}),
                name,
                self.stored.get(name),
            ),
        )


class Module:
    """Subclass and set `name`; override `install`. The class attributes are the module's
    declaration, read before anything is installed."""

    name: ClassVar[str] = ""
    kind: ClassVar[ModuleKind] = "feature"  # CR19
    # MP1: where the Modules page lists it (Cooking, Email), and other groups it's shown in
    # as a guest. None: "Other". Its kind still says how it plugs in.
    group: ClassVar[ModuleGroup | None] = None
    also_in: ClassVar[tuple[ModuleGroup, ...]] = ()
    # MP8: an SVG path (themi.modules.icons), shown on its group's colour. Empty: the group's.
    icon: ClassVar[str] = ""
    # SP3a: for the Modules page. A plain name ("Email triage"), one sentence on what it
    # does for the family, what someone links on the website first, and a word on cost
    # ("Free plan is enough"). Its guide is `setup/<name>.md` in its package (`guide`).
    title: ClassVar[str] = ""
    summary: ClassVar[str] = ""
    # MP12: "What it's like" on its page: two to four lines, as someone and Themi would really
    # say them. Only what works today, with made-up names; none for a module nobody talks with.
    sample: ClassVar[tuple[Said, ...]] = ()
    # FR1: other words for it, which the Modules page search finds it by ("refrigerator")
    aliases: ClassVar[tuple[str, ...]] = ()
    needs_accounts: ClassVar[AccountNeed | None] = None
    cost: ClassVar[str] = ""
    where: ClassVar[str] = ""  # HH12: what of it works only in some countries, in a sentence
    # TP1: what it contacts outside the home. One that doesn't say fails the tests.
    outside: ClassVar[Outside | None] = None
    requires: ClassVar[tuple[str, ...]] = ()
    # IN3b: the hub it's a service of ("mail"), which is on whenever one of its services is
    provides: ClassVar[str] = ""
    reads_only: ClassVar[bool] = False  # IN9c: a service nothing can be written to
    usual: ClassVar[bool] = False  # IN9c: its hub's service to suggest when none is on
    # IN9c: the hubs it writes through, so a service that only reads isn't enough for it
    writes: ClassVar[tuple[str, ...]] = ()
    # IN9c: the module this one was part of. A list that doesn't name this one has it as it
    # has that one (`with_split`)
    split_from: ClassVar[str] = ""
    optional: ClassVar[tuple[str, ...]] = ()  # ordered before this one when present
    settings: ClassVar[type[ModuleSettings] | None] = None  # CR5b: from env and themi.toml
    preferences: ClassVar[type[Preferences] | None] = None  # CR7a: per member
    household: ClassVar[type[HouseholdSettings] | None] = None  # CR7c: per household
    # CR6: its own migration track: a package of NNNN_name.sql files, or a folder.
    migrations: ClassVar[str | Path | None] = None
    tool_groups: ClassVar[tuple[ToolGroup, ...]] = ()  # CR8b: the groups its tools are in
    website: ClassVar[str] = ""  # CR11: what's left to do on the website once it's set up
    # AR5b: the outbox kinds it sends: what their outcomes teach the energy model (EM2b),
    # the pauses that hold them, and whether quiet hours and the rest do.
    message_kinds: ClassVar[tuple[MessageKind, ...]] = ()
    # ST4: the trust-tier categories it asks under ("calendar_write"): "What Themi does alone"
    # lists them under its group. One nobody declares fails the tests; two modules may share one.
    actions: ClassVar[tuple[str, ...]] = ()
    # CH4: which of its `actions` have a card that may be shown and answered on a screen
    # others can see (the wall), and which never do: what sends email, spends money, calls
    # someone, or is one person's own business. Each says which; one that doesn't fails the
    # tests, and stays off.
    on_shared_screens: ClassVar[tuple[str, ...]] = ()
    own_screen_only: ClassVar[tuple[str, ...]] = ()
    # KM4: its outbox kinds that may reach a child member once she has a channel
    child_safe_kinds: ClassVar[tuple[str, ...]] = ()
    # IN20b1: what `check()` found that's worth saying when all is well ("in the server Home")
    found: str = ""
    # MG1: who owns each table its migrations make (`themi.migration.ownership`): member,
    # household, shared or local. A table it makes and doesn't declare fails the tests.
    ownership: ClassVar[Mapping[str, Owned]] = {}

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        """This module as the settings set it up, or None when it isn't (a connector with
        no login). Modules that take nothing override nothing."""
        return cls()

    def accounts_linked(self, services: Services) -> bool | None:
        """SP3a: whether what `needs_accounts` names is linked (by anyone, for a member's
        account); None when it can't be told. By default, from its `linked_when` query."""
        need = type(self).needs_accounts
        if need is None or not need.linked_when:
            return None
        try:
            return services.store.db.scalar(need.linked_when) is not None
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc):
                return False  # OV2: its own track's tables come with its first install
            raise

    async def check(self) -> str | None:
        """CR11: try the module's settings against its service, through its own client:
        None when they work, else what's wrong, in plain words. Most have nothing to try.
        The Modules page's Test runs it (SP5)."""
        return None

    def install(self, ctx: ModuleContext) -> None:
        raise NotImplementedError(f"module {self.name or type(self).__name__} has no install")

    def __repr__(self) -> str:
        return f"<module {self.name}>"
