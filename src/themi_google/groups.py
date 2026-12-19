"""MP1: the Google pack's groups on the Modules page (the core's are in themi.modules.groups)."""

from __future__ import annotations

from themi.accounts.setting import PageHeading
from themi.modules import icons
from themi.modules.groups import YOU_HEADING, ModuleGroup

# ST2: one heading on the Settings page (the home pack's trips are under it too)
CALENDAR_HEADING = PageHeading("Email, calendar and trips", 100)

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
CALENDAR = ModuleGroup(
    "calendar",
    "Calendar",
    "Google Calendar, busy times, time for tasks and travel times.",
    110,
    starter=(
        "calendar",
        "calendar_busy",
        "calendar_copies",
        "calendar_moves",
        "calendar_twins",
        "task_blocks",
        "travel",
    ),
    heading=CALENDAR_HEADING,
    tint="coral",
    icon=icons.WEEK,
)
