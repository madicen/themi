"""ST4: "What Themi does alone", under headings.

Each module says which trust-tier categories it asks under (`Module.actions`), so one is
under the heading its settings are under. Those whose modules are all off come last, folded:
their tiers are kept for when one is turned on again, and an "automatic" that was granted
can still be taken back.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from themi.accounts.setting import PageHeading
from themi.autonomy.engine import Category
from themi.modules.base import Module
from themi.modules.groups import HOUSE_HEADING, OTHER
from themi.web.setting_rows import heading_of

# The core's own: what Themi asks under with no module behind it
CORE_ACTIONS = {"server_control": HOUSE_HEADING}


@dataclass
class ActionGroup:
    heading: PageHeading
    categories: list[Category] = field(default_factory=list)


def action_groups(
    categories: Iterable[Category], known: Iterable[type[Module]], running: set[str]
) -> tuple[list[ActionGroup], list[Category]]:
    """The categories under their modules' headings, and those of modules that are off."""
    owners: dict[str, list[type[Module]]] = {}
    for cls in known:
        for name in cls.actions:
            owners.setdefault(name, []).append(cls)
    groups: dict[PageHeading, ActionGroup] = {}
    off: list[Category] = []
    for category in categories:
        theirs = owners.get(category.name, [])
        on = [cls for cls in theirs if cls.name in running]
        if theirs and not on:
            off.append(category)
            continue
        heading = (
            heading_of(on[0], on[0].preferences or on[0].household)
            if on
            else CORE_ACTIONS.get(category.name, OTHER.settings_heading)
        )
        groups.setdefault(heading, ActionGroup(heading)).categories.append(category)
    in_order = sorted(groups.values(), key=lambda g: (g.heading.order, g.heading.title))
    return in_order, off
