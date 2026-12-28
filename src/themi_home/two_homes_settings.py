"""HH18: each parent's own settings for a child with two homes."""

from __future__ import annotations

from typing import ClassVar

from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.modules.groups import YOUR_DAY_HEADING, PageHeading


class TwoHomesPreferences(Preferences):
    module: ClassVar[str] = "two_homes"
    row_heading: ClassVar[PageHeading | None] = YOUR_DAY_HEADING  # both are about the parent's day
    child_here: bool = setting(
        False,
        "Days with my child here",
        "Let Themi learn whether your days run differently when your child is here. It assumes "
        "nothing: it counts only once your own days show it matters.",
    )

    morning: bool = setting(
        False,
        "Say where my child is in my morning message",
        "Whose day it is, on the days that are at the other home. It's left out otherwise.",
    )
