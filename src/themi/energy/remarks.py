"""Clear energy remarks, caught in code when the model didn't record them.

The model records energy remarks with `log_energy_note` and `log_energy_level`,
but not reliably (prompt 28's evals; the Shadow Calendar review found none of
Erin's "medium energy day" remarks). This is the backstop: a few unmistakable,
first-person patterns only, so a stray "I feel good about that plan" isn't read
as energy. It runs after a turn that recorded nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_DAY_LEVEL = re.compile(r"\b(low|medium|mid|middling|moderate|high)[- ]energy\b", re.IGNORECASE)
_LEVELS = {"low": -1.0, "medium": 0.0, "mid": 0.0, "middling": 0.0, "moderate": 0.0, "high": 1.0}
_DRAIN = re.compile(
    r"\b(?:i'?m|i am|i feel|feeling|i'?ve got|i have)\b[^.!?]{0,25}?\b(?:exhausted|drained|"
    r"wiped(?: out)?|knackered|spent|burn(?:ed|t) out|running on empty|nothing left|fried)\b"
    r"|\btook (?:a lot|so much|everything) out of me\b",
    re.IGNORECASE,
)
_BOOST = re.compile(
    r"\b(?:i feel|i'?m feeling|feeling|i feel like)\s+(?:really |so |much |a lot )?(?:great|"
    r"refreshed|energi[sz]ed|human again|rested|good|recharged)\b(?!\s+about)",
    re.IGNORECASE,
)


# EM2a: unwell, in the first person only ("I'm sick", "I've got a cold"), and better again.
_UNWELL = re.compile(
    r"\b(?:i'?m|i am|i feel|feeling|i'?m feeling)\s+(?:really |so |pretty |a bit |kind of )?"
    r"(?:sick|ill|unwell|under the weather|poorly)\b"
    r"|\b(?:i'?ve got|i have|i got|i caught|i'?ve caught)\s+(?:a |the )?(?:cold|flu|fever|"
    r"stomach bug|bug|migraine|covid)\b",
    re.IGNORECASE,
)
_BETTER = re.compile(
    r"\b(?:i'?m|i am|i feel|feeling|i'?m feeling)\s+(?:much |a lot |a bit |so much )?better\b"
    r"(?!\s+about)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Remark:
    source: str  # "day_level", "text_note", "sick" or "better" (EM2a)
    value: float
    words: str  # what was said, for the note
    at: int = 0  # where in the message


# EV3: "even when I'm burnt out", "if I'm sick": how they might feel sometime, not now
_SOMETIME = re.compile(r"\b(?:when(?:ever)?|if|unless|in case|once)\s+$", re.IGNORECASE)


def _now(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    """The first match that's about now."""
    found = pattern.finditer(text)
    return next((m for m in found if not _SOMETIME.search(text[: m.start()])), None)


def energy_remark(text: str) -> Remark | None:
    """The clearest energy remark in `text`, if there is one."""
    if m := _now(_UNWELL, text):
        return Remark("sick", -1.0, m.group(0), m.start())
    if m := _now(_BETTER, text):
        return Remark("better", 0.0, m.group(0), m.start())
    if m := _DAY_LEVEL.search(text):
        return Remark("day_level", _LEVELS[m.group(1).lower()], m.group(0), m.start())
    if m := _now(_DRAIN, text):
        return Remark("text_note", -2.0, m.group(0), m.start())
    if m := _now(_BOOST, text):
        return Remark("text_note", 2.0, m.group(0), m.start())
    return None
