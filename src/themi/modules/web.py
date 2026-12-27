"""CR4: what a module adds to the website: its pages, and their places in the menu."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from themi.accounts.setting import PageHeading

if TYPE_CHECKING:
    from fastapi import APIRouter

    from themi.accounts import Member
    from themi.modules.groups import ModuleGroup
    from themi.web.kit import Kit


@dataclass(frozen=True)
class MenuEntry:
    """A page on the More page. ST3: like a setting, it's placed by its module: under the
    module's group's heading (`ModuleGroup.pages_heading`), or the `heading` it names."""

    href: str
    label: str  # on the More page
    hint: str  # the line under it
    order: int  # place under its heading, smallest first
    icon: str = ""  # an inline SVG path (themi.modules.icons); every page has one
    admin_only: bool = False
    bar_label: str = ""  # a shorter name on the bar; the label when empty
    heading: PageHeading | None = None  # None: its module's group's, filled in by ctx.web
    main: bool = False  # on everyone's bar to begin with (Home, Tasks, Lists)
    # ST4: other modules whose settings shape this page: their rows are linked at its foot,
    # after its own module's
    settings_of: tuple[str, ...] = ()
    module: str = ""  # whose it is, filled in by ctx.web; empty: the core's
    # MP9: whose colour its icon is in; None: its module's group's, filled in by ctx.web, or
    # Themi's own for a core page that names none
    group: ModuleGroup | None = None
    new_tab: bool = False  # F66f: opens in a tab of its own (the wall's full-screen page)
    # MG9: who it shows to, past admin_only (None: everyone it's open to)
    shown: Callable[[Member], bool] | None = None
    # CH2: how many things there they haven't seen (the chat's new messages); 0 shows nothing
    badge: Callable[[Member], int] | None = None


@dataclass(frozen=True)
class WebPages:
    """A module's routes (built from the site's `Kit`) and its menu entries."""

    routes: Callable[[Kit], APIRouter]
    menu: tuple[MenuEntry, ...] = ()


# ----- CR17a: the dashboard's panels and the Accounts page's sections, from modules -----

Values = Callable[["Member"], "dict[str, object] | None"]


@dataclass(frozen=True)
class Panel:
    """A panel on the dashboard (a template under the site's templates), placed by `order`
    between "Waiting on you" and "Recently". `values` adds what its template shows."""

    order: int
    template: str
    values: Values | None = None
    side: str = "right"  # WS2: Home's columns: "left" what needs you, "right" what's happening


@dataclass(frozen=True)
class AccountsSection:
    """A part of the Accounts page. A member's own (Google accounts, music) come first;
    `household` ones are rows under "Household connections", shown to admins only.
    `values` adds what its template shows; when it gives None, the section isn't shown."""

    order: int
    template: str
    values: Values | None = None
    household: bool = False
    # WS9: what's broken here, in a few words each ("the fridge", "erin@example.com"), for
    # the page's summary line; None: nothing it could say
    problems: Callable[[Member], list[str]] | None = None


@dataclass(frozen=True)
class WaitingLink:
    """A line in "Waiting on you" that stands for some of the member's waiting actions (the
    noise digest's emails), which then don't get a card each."""

    href: str
    text: str
    held: frozenset[int] = frozenset()  # the actions it stands for


Waiting = Callable[["Member"], "WaitingLink | None"]


# ----- MP4: what each module registered, for its own page on the Modules page -----------


@dataclass(frozen=True)
class SettingsSection:
    """A part of a module's settings that its model can't describe (the body double's way of
    keeping company for each kind of job): shown on the module's row of the Settings page
    and on its own page, under the model's settings (ST1)."""

    template: str
    values: Callable[[Member], dict[str, object]] | None = None
    save: Callable[[Member, object], None] | None = None


Owned = SettingsSection | AccountsSection | MenuEntry


@dataclass(frozen=True)
class OwnedBy:
    """What one module added to the website: its Settings sections, Accounts sections and
    menu entries, in the order it added them."""

    settings: tuple[SettingsSection, ...] = ()
    accounts: tuple[AccountsSection, ...] = ()
    menu: tuple[MenuEntry, ...] = ()
