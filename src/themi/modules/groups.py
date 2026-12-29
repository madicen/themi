"""MP1: the groups the Modules page lists modules in.

A module's `kind` says how it plugs in (a channel, a connector); its `group` says what it's
for (Cooking, Email), and is where the Modules page lists it. The core declares the groups
its own modules are in, here; a pack declares its own groups beside its modules, and core
never names them. The page finds the groups through the modules that point at them.

Inside a group, a module that requires another module of the same group is shown as its
add-on, indented beneath it. A module can also be listed as a guest in other groups
(`also_in`): the Oven is in Home and devices, and shown under Cooking too.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from themi.accounts.setting import PageHeading
from themi.modules import icons
from themi.modules.base import ModuleError
from themi.modules.hubs import needs_of

if TYPE_CHECKING:
    from themi.modules.base import Module

# MP8: the colours a group can have, behind its modules' icons: `.tint-<name>` in themi.css.
# The core owns the list, so a pack's group picks one without core knowing the group.
Tint = Literal[
    "teal", "violet", "magenta", "emerald", "gold", "indigo", "orange", "green", "sky",
    "olive", "blue", "coral", "rose", "apricot", "cyan", "stone", "lavender",
]  # fmt: skip
OWN_TINT = "own"  # Themi's own pages and settings, which belong to no module: the site's green


@dataclass(frozen=True)
class ModuleGroup:
    id: str
    title: str
    summary: str
    order: int  # place on the page, smallest first
    # MP2: what "Turn on the group" ticks. None: every module in it that needs no account.
    starter: tuple[str, ...] | None = None
    folded: bool = False  # starts closed on the page
    # ST2: the Settings page's heading for it, shared with other groups; None: its own title
    heading: PageHeading | None = None
    # ST3: the More page's heading for its modules' pages; None: the Settings one
    pages: PageHeading | None = None
    tint: Tint = "stone"  # MP8: each shipped group has one of its own
    icon: str = icons.MODULES
    devices: bool = False  # MP11: its modules come first on Browse's "If you have one of these"

    @property
    def settings_heading(self) -> PageHeading:
        return self.heading or PageHeading(self.title, self.order)

    @property
    def pages_heading(self) -> PageHeading:
        return self.pages or self.settings_heading


# Headings that groups share, on the Settings page (ST2) and the More page (ST3). A pack's
# own are beside its groups.
YOU_HEADING = PageHeading("You and Themi", 0)
YOUR_DAY_HEADING = PageHeading("Your day", 50)
CALENDAR_HEADING = PageHeading("Email, calendar and trips", 100)
HOUSE_HEADING = PageHeading("Home, money and services", 130)
# The More page's alone: what the household shares, setting Themi up, and looking after it
FAMILY_PAGES = PageHeading("Home and family", 80)
SETUP_PAGES = PageHeading("Settings and accounts", 200)
ADMIN_PAGES = PageHeading("Running Themi", 210)


TALKING = ModuleGroup(
    "talking",
    "Talking to Themi",
    "Where people write to Themi and get its answers.",
    10,
    starter=("telegram", "web_chat"),
    pages=YOU_HEADING,
    tint="teal",
    icon=icons.CHAT,
)
AI = ModuleGroup(
    "ai",
    "AI",
    "The AI services that answer. Themi needs at least one.",
    20,
    starter=("gemini",),
    tint="violet",
    icon=icons.AI,
)
VOICE_AND_PICTURES = ModuleGroup(
    "voice_and_pictures",
    "Voice and pictures",
    "Voice notes and pictures sent to Themi, and pictures it draws.",
    30,
    tint="magenta",
    icon=icons.PICTURE,
)
TASKS = ModuleGroup(
    "tasks",
    "Tasks",
    "Tasks, chores, lists and reminders, and who's doing what.",
    40,
    pages=YOU_HEADING,
    tint="emerald",
    icon=icons.TASKS,
)
YOUR_DAY = ModuleGroup(
    "your_day",
    "Your day",
    "The shape of the day: summaries, focus, breaks and check-ins.",
    50,
    heading=YOUR_DAY_HEADING,
    pages=YOU_HEADING,
    tint="gold",
    icon=icons.SUN,
)
CALENDAR = ModuleGroup(
    "calendar",
    "Calendar",
    "Calendars, events, busy times, time for tasks and travel times.",
    110,
    starter=(
        "calendar",
        "calendar_busy",
        "calendar_copies",
        "calendar_links",
        "calendar_moves",
        "calendar_twins",
        "google_calendar",
        "task_blocks",
        "travel",
    ),
    heading=CALENDAR_HEADING,
    tint="coral",
    icon=icons.WEEK,
)
SERVICES = ModuleGroup(
    "services",
    "Services",
    "Outside services other modules build on.",
    130,
    starter=("google", "weather", "web_search"),
    heading=HOUSE_HEADING,
    tint="stone",
    icon=icons.CONNECTIONS,
)
BEHIND_THE_SCENES = ModuleGroup(
    "behind_the_scenes",
    "Behind the scenes",
    "How Themi remembers, takes commands and learns from its mistakes. Rarely changed.",
    140,
    folded=True,
    pages=YOU_HEADING,
    tint="lavender",
    icon=icons.MAINTENANCE,
)
OTHER = ModuleGroup("other", "Other", "Modules that don't say where they belong.", 999)


def group_of(cls: type[Module]) -> ModuleGroup:
    return cls.group or OTHER


def icon_of(cls: type[Module]) -> str:
    """MP8: a module's icon; its group's when it has none of its own."""
    return cls.icon or group_of(cls).icon


def known_groups(classes: Iterable[type[Module]]) -> list[ModuleGroup]:
    """Every group the modules point at, in page order. Two different groups with one id
    are a mistake in a pack."""
    found: dict[str, ModuleGroup] = {}
    for cls in classes:
        for group in (group_of(cls), *cls.also_in):
            seen = found.setdefault(group.id, group)
            if seen != group:
                raise ModuleError(f"two different module groups are called {group.id}")
    return sorted(found.values(), key=lambda g: (g.order, g.title))


def members(group: ModuleGroup, known: Mapping[str, type[Module]]) -> list[str]:
    return sorted(n for n, c in known.items() if group_of(c).id == group.id)


def guests(group: ModuleGroup, known: Mapping[str, type[Module]]) -> list[str]:
    return sorted(n for n, c in known.items() if any(g.id == group.id for g in c.also_in))


def starter(group: ModuleGroup, known: Mapping[str, type[Module]]) -> list[str]:
    """The modules "Turn on the group" ticks (MP2)."""
    names = members(group, known)
    if group.starter is not None:
        return [n for n in names if n in group.starter]
    return [n for n in names if known[n].needs_accounts is None]


def parent_in_group(name: str, names: Iterable[str], known: Mapping[str, type[Module]]) -> str:
    """The module in `names` that `name` is shown under: of what it requires there, the
    one furthest down (Cooking along needs the cookbook and Recipe groceries, which needs
    the cookbook: it goes under Recipe groceries). "" for a lead."""
    inside = set(names)
    depth: dict[str, int] = {}

    def depth_of(n: str) -> int:
        if n not in depth:
            depth[n] = 0  # a loop can't recurse forever (the loader refuses loops anyway)
            reqs = [r for r in needs_of(n, known) if r in inside]
            depth[n] = 1 + max((depth_of(r) for r in reqs), default=-1)
        return depth[n]

    reqs = [r for r in needs_of(name, known) if r in inside]
    if not reqs:
        return ""
    return max(reqs, key=lambda r: (depth_of(r), r))


def tree(
    names: Iterable[str], known: Mapping[str, type[Module]], title: Mapping[str, str]
) -> list[tuple[str, int]]:
    """`names` in page order with each one's indent, add-ons under what they build on. At
    each level, the ones with add-ons of their own come first, then the rest, by title."""
    names = list(names)
    children: dict[str, list[str]] = {n: [] for n in names}
    leads = []
    for n in names:
        parent = parent_in_group(n, names, known)
        (children[parent] if parent else leads).append(n)

    def key(n: str) -> tuple[bool, str]:
        return (not children[n], title[n].lower())

    out: list[tuple[str, int]] = []

    def visit(n: str, level: int) -> None:
        out.append((n, level))
        for child in sorted(children[n], key=key):
            visit(child, level + 1)

    for lead in sorted(leads, key=key):
        visit(lead, 0)
    return out
