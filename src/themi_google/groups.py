"""MP1: the Google pack's groups on the Modules page (the core's are in themi.modules.groups)."""

from __future__ import annotations

from themi.modules import icons
from themi.modules.groups import CALENDAR as CALENDAR
from themi.modules.groups import CALENDAR_HEADING, YOU_HEADING, ModuleGroup

EMAIL = ModuleGroup(
    "email",
    "Email",
    "Gmail read and sorted: what matters, what's expected, and what's noise.",
    100,
    heading=CALENDAR_HEADING,
    pages=YOU_HEADING,
    tint="blue",
    icon=icons.MAIL,
)
