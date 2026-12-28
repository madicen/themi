"""F114f: whether an event's date can be the one they meant.

On Sunday 27 December 2026 "each weekday next week" was put on 3 January 2028: a Monday, a year
late, and nothing looked at the year. A date is refused when it's more than a year off and they
said no such year, or when all they said of the day was "tomorrow", "next week" or a weekday
and it's weeks away. Any other way of saying a day ("the 15th", "in March", "in six weeks") is
left alone. The refusal says today's date with its year, so the model can send the right one.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, timedelta

from themi.core.tools import ToolFailed

YEAR_AFTER = timedelta(days=365)  # F37c: further off than this, the year is said
MAX_DAYS = 14  # one card's days

NEXT_WEEK = re.compile(r"\bnext week\b", re.IGNORECASE)
_SOON = re.compile(r"\b(?:today|tonight|tomorrow|this week)\b", re.IGNORECASE)
_WEEKDAY = re.compile(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b", re.IGNORECASE)
_LATER_YEAR = re.compile(
    r"\b(?:next year|(?:a|\d+|two|three|four|five|ten) years?|(?:1[2-9]|[2-9]\d) months|"
    r"(?:twelve|eighteen) months)\b",
    re.IGNORECASE,
)
# Some other way of saying which day, so the words above needn't be about it.
_OTHERWISE = re.compile(
    r"\d(?:st|nd|rd|th)\b|\b\d{1,4}[/-]\d{1,2}\b|\b\d{4}\b|"
    r"\b(?:jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\b|\bmay\b|"
    r"\b(?:weeks|months?|years?|after next|from now|following|spring|summer|fall|autumn|winter|"
    r"christmas|easter|thanksgiving|halloween|holidays?|birthday|anniversary|semester|term)\b",
    re.IGNORECASE,
)


def _full(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def check(day: date, today: date, said: str, before: str = "") -> None:
    """Raise when `day` can't be what they said. `before`: their message before this one."""
    year = re.compile(rf"\b{day.year}\b|['\u2019]{day:%y}\b")
    if day > today + YEAR_AFTER and not any(
        year.search(text) or _LATER_YEAR.search(text) for text in (said, before)
    ):
        raise ToolFailed(
            f"{day.isoformat()} is more than a year off, and they didn't say {day.year}. Today "
            f"is {_full(today)}. Send the date they meant, with its year. Nothing was changed."
        )
    if _OTHERWISE.search(said):
        return
    soon, later = _SOON.search(said), NEXT_WEEK.search(said) or _WEEKDAY.search(said)
    words = later or soon
    if words is not None and day > today + timedelta(days=14 if later else 7):
        raise ToolFailed(
            f'They said "{words[0]}", and {_full(day)} is too far off for that. Today is '
            f"{_full(today)}. Send the date they meant. Nothing was changed."
        )


def other_week(day: date, today: date, said: str) -> date | None:
    """Said on a weekend, "next week" is the week starting now or the one after. The Monday of
    the one `day` isn't in; None when it's clear."""
    if today.weekday() < 5 or not NEXT_WEEK.search(said) or _OTHERWISE.search(said):
        return None
    first = today + timedelta(days=7 - today.weekday())
    second = first + timedelta(days=7)
    if first <= day < second:
        return second
    return first if second <= day < second + timedelta(days=7) else None


def more_days(day: date, also: Sequence[object]) -> list[date]:
    """The other days of an event on several: in order, each once, without `day`."""
    found = set()
    for each in also:
        try:
            found.add(date.fromisoformat(str(each).strip()))
        except ValueError as exc:
            raise ToolFailed(f"'{each}' in also_on isn't a date (YYYY-MM-DD).") from exc
    found.discard(day)
    if len(found) >= MAX_DAYS:
        raise ToolFailed(f"One card takes {MAX_DAYS} days at most. Ask which ones to start with.")
    return sorted(found)


def days_words(days: Sequence[date]) -> str:
    """ "Tue 29 Dec, Wed 30 Dec and Fri 01 Jan"."""
    each = [f"{d:%a %d %b}" for d in days]
    return each[0] if len(each) == 1 else f"{', '.join(each[:-1])} and {each[-1]}"
