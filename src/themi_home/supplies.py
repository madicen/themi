"""VA4: what a device has left, and how fast it goes: will it last the trip?

A module with something that runs out (the feeders' food, the litter box's sani-solution
and granules) keeps one reading a day in its own table and offers `Supply`s through
`Services.supply_sources`. Trips only asks; it never reads those tables.

The rate is the median day's use over the last 14 days, leaving out refill days (a level
that went up). Under 7 days of history it isn't sure, and says so: a guess is said as a
guess.
"""

from __future__ import annotations

import itertools
import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

HISTORY = 14  # days of readings the rate is worked out from
SURE_AFTER = 7  # days of use it takes to be sure of the rate
KEEP = 60  # days of readings kept
MARGIN = 1.2  # what's left must cover the days with this much to spare


@dataclass(frozen=True)
class Supply:
    device: str  # its name, as people call it ("the cat feeder")
    what: str  # "food", "sani-solution", "granules"
    left: float | None  # in `unit`; None when the device only says a word
    unit: str  # "%" or "cleans"
    per_day: float | None  # how much goes in a day; None when it can't be told
    sure: bool  # the rate comes from a week or more of readings
    word: str = ""  # what the device says when it gives no number ("running low")

    def runs_out(self, today: date) -> date | None:
        if self.left is None or not self.per_day:
            return None
        return today + timedelta(days=math.floor(self.left / self.per_day))

    def lasts(self, today: date, until: date) -> bool | None:
        """Whether it lasts through `until` with some to spare; None when it can't be
        told."""
        if self.left is None or self.per_day is None:
            return None
        days = (until - today).days + 1
        return self.left >= self.per_day * days * MARGIN

    def left_words(self) -> str:
        if self.left is None:
            return self.word or "no level reported"
        if self.unit == "%":
            return f"about {round(self.left)}% left"
        n = round(self.left)
        return f"about {n} clean{'' if n == 1 else 's'} left"

    def rate_words(self) -> str:
        if self.per_day is None:
            return ""
        n = self.per_day
        amount = f"{round(n)}%" if self.unit == "%" else f"{_number(n)}"
        guess = "" if self.sure else " (a guess)"
        return f"{amount} a day{guess}"

    def words(self, today: date) -> str:
        """'The CatGenie: about 9 cleans left at 3 a day, so it would run out Saturday.'"""
        line = f"{self.device[:1].upper()}{self.device[1:]}: {self.left_words()}"
        if (rate := self.rate_words()) and (out := self.runs_out(today)) is not None:
            if out <= today:
                day = "today"
            elif out < today + timedelta(days=7):
                day = f"{out:%A}"
            else:
                day = f"{out:%A} {out.day} {out:%b}"
            line += f" at {rate}, so it would run out {day}"
        return line + "."


def _number(n: float) -> str:
    return str(round(n)) if abs(n - round(n)) < 0.05 else f"{n:.1f}"


def daily_use(
    readings: Sequence[tuple[date, float]], *, counts_up: bool
) -> tuple[float | None, int]:
    """(the median day's use, how many days of use it's from) over the last `HISTORY` days.
    `counts_up`: a running count (cleans done), else a level going down. A day the level
    went up (a refill) or the count went down (a reset) is left out."""
    if len(readings) < 2:
        return None, 0
    readings = sorted(readings)[-(HISTORY + 1) :]
    uses: list[float] = []
    for (day0, v0), (day1, v1) in itertools.pairwise(readings):
        gap = (day1 - day0).days
        if gap <= 0:
            continue
        used = (v1 - v0) if counts_up else (v0 - v1)
        if used < 0:
            continue
        uses += [used / gap] * gap
    if not uses:
        return None, 0
    return statistics.median(uses), len(uses)
