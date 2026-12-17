"""ST1: the core's own rows on the Settings page: quiet hours, phrasing, what Themi notices.
Each has a template under `templates/settings/` and is saved by `site.save_settings`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from themi.localtime import time_words
from themi.modules import icons
from themi.web.setting_rows import CoreRow


def _noticing(page: Mapping[str, Any]) -> str:
    tracking = page["tracking"]
    return f"{sum(1 for _, _, on in tracking if on)} of {len(tracking)} on"


def _gentle(page: Mapping[str, Any]) -> str:
    member = page["member"]
    if not member.pda_enabled:
        return "Off"
    return f"On, {page['strengths'][member.pda_strength].split(':')[0].lower()}"


def _busy(page: Mapping[str, Any]) -> str:
    return ", ".join(b.label() for b in page["member"].busy_times) or "None yet"


# ST1: the core's own rows on the Settings page. A module's setting can join one of them by
# naming it (`setting(..., row="phrasing")`).
CORE_ROWS = (
    CoreRow(
        "quiet",
        "Quiet hours",
        "settings/quiet.html",
        10,
        lambda page: (
            f"{time_words(page['member'].quiet_start)}\u2013{time_words(page['member'].quiet_end)}"
        ),
        icons.MOON,
    ),
    CoreRow(
        "busy",
        "Busy times",
        "settings/busy.html",
        20,
        _busy,
        icons.CLOCK,
    ),
    CoreRow(
        "limit",
        "How often Themi starts a conversation",
        "settings/limit.html",
        30,
        lambda page: f"At most {page['member'].daily_limit} a day",
        icons.CHAT,
    ),
    CoreRow(
        "phrasing",
        "How Themi says things",
        "settings/phrasing.html",
        40,
        lambda page: (
            "Plain: say it straight"
            if page["member"].phrasing == "plain"
            else "Gentle: indirect and low-key"
        ),
        icons.PEN,
    ),
    CoreRow(
        "pda",
        "Gentle phrasing",
        "settings/gentle.html",
        50,
        _gentle,
        icons.HEART,
    ),
    CoreRow(  # F87: the member's own
        "pronouns",
        "My pronouns",
        "settings/pronouns.html",
        60,
        lambda page: page["person_pronouns"][page["member"].pronouns],
        icons.ACCOUNTS,
    ),
    CoreRow(  # F35a: Themi's pronouns, the family's one choice
        "themi",
        "How Themi is spoken of",
        "settings/themi.html",
        70,
        lambda page: page["pronoun_choices"][page["themi_pronouns"]],
        icons.CHAT_LINES,
    ),
    CoreRow(
        "tracking",
        "What Themi notices about you",
        "settings/tracking.html",
        80,
        _noticing,
        icons.EYE,
    ),
)
