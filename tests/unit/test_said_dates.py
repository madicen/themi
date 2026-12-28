"""F114f: a date that can't be the one they said."""

from __future__ import annotations

from datetime import date

import pytest

from themi.core.tools import ToolFailed
from themi_google.said_dates import check, more_days, other_week

SUNDAY = date(2026, 12, 27)


@pytest.mark.parametrize(
    ("day", "said"),
    [
        (date(2028, 1, 3), "Each weekday next week I have PHP at AMAE from 9:30 to 3:30"),
        (date(2028, 1, 4), "Put the dentist on my calendar"),  # no such year said
        (date(2028, 1, 4), "It's this year's recital"),
        (date(2027, 1, 20), "dentist next week"),
        (date(2027, 1, 20), "dentist on Friday at 3"),
        (date(2027, 1, 20), "dentist tomorrow at 3"),
    ],
)
def test_refused(day: date, said: str) -> None:
    with pytest.raises(ToolFailed, match="Today is Sunday 27 December 2026"):
        check(day, SUNDAY, said)


@pytest.mark.parametrize(
    ("day", "said"),
    [
        (date(2028, 1, 3), "the wedding is 3 January 2028"),
        (date(2028, 1, 3), "the wedding is January 3rd '28"),
        (date(2028, 3, 3), "the passport runs out in two years"),
        (date(2027, 1, 8), "dentist next week"),  # over New Year
        (date(2027, 1, 1), "dentist on Friday at 3"),
        (date(2027, 1, 20), "dentist on Wednesday the 20th"),
        (date(2027, 2, 7), "They called today: it's in six weeks"),
        (date(2027, 3, 4), "They called today: the recital is March 4"),
    ],
)
def test_allowed(day: date, said: str) -> None:
    check(day, SUNDAY, said)


def test_the_year_can_be_in_the_message_before() -> None:
    check(date(2028, 1, 3), SUNDAY, "yes, that one", "The wedding is 3 January 2028")


def test_next_week_said_at_the_weekend_is_either_week() -> None:
    said = "Each weekday next week I have PHP"
    assert other_week(date(2026, 12, 28), SUNDAY, said) == date(2027, 1, 4)
    assert other_week(date(2027, 1, 5), SUNDAY, said) == date(2026, 12, 28)
    assert other_week(date(2027, 1, 5), date(2026, 12, 30), said) is None  # a Wednesday
    assert other_week(date(2026, 12, 28), SUNDAY, "PHP tomorrow") is None


def test_more_days() -> None:
    day = date(2026, 12, 28)
    assert more_days(day, ["2026-12-30", "2026-12-28", "2026-12-29", "2026-12-30"]) == [
        date(2026, 12, 29),
        date(2026, 12, 30),
    ]
    with pytest.raises(ToolFailed, match="isn't a date"):
        more_days(day, ["Tuesday"])
    with pytest.raises(ToolFailed, match="at most"):
        more_days(day, [f"2027-01-{n:02d}" for n in range(1, 20)])
