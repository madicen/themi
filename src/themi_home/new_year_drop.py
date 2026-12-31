"""NY1: the ball drop on New Year's Eve (Themi New Year Plan), as sums over the clock: whose
midnight a moment is, the evening's drops, and where the ball is at any time.

No database and no clock of its own: `NewYear` (`new_year.py`) gives it the settings, what the
grown-ups have said and the time. The page works the same sums out for itself between answers
(`static/new-year.js`): change both together (tests/unit/test_new_year_page.py checks them
against each other).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from typing import Literal
from zoneinfo import ZoneInfo

CHILDREN, MIDNIGHT = "children", "midnight"
OPENS_BEFORE = timedelta(minutes=1)  # NY2: the ball drop is on the wall this long before the fall
WAITS_FOR = timedelta(hours=1)  # NY4: for a grown-up's word, then it's let go
MIDNIGHT_SHOW = timedelta(minutes=2)
NIGHT_STOPS = 6  # NY6


@dataclass(frozen=True)
class City:
    name: str
    zone: str
    short: str = ""  # on the night screen's line

    @property
    def on_line(self) -> str:
        return self.short or self.name


# From the first midnight to the last. Where two share one, the first here is named.
CITIES = (
    City("Kiritimati", "Pacific/Kiritimati"),
    City("the Chatham Islands", "Pacific/Chatham", "Chatham"),
    City("Auckland", "Pacific/Auckland"),
    City("Suva", "Pacific/Fiji"),
    City("Sydney", "Australia/Sydney"),
    City("Adelaide", "Australia/Adelaide"),
    City("Brisbane", "Australia/Brisbane"),
    City("Darwin", "Australia/Darwin"),
    City("Tokyo", "Asia/Tokyo"),
    City("Singapore", "Asia/Singapore"),
    City("Beijing", "Asia/Shanghai"),
    City("Bangkok", "Asia/Bangkok"),
    City("Yangon", "Asia/Yangon"),
    City("Dhaka", "Asia/Dhaka"),
    City("Kathmandu", "Asia/Kathmandu"),
    City("Mumbai", "Asia/Kolkata"),
    City("Karachi", "Asia/Karachi"),
    City("Kabul", "Asia/Kabul"),
    City("Dubai", "Asia/Dubai"),
    City("Tehran", "Asia/Tehran"),
    City("Nairobi", "Africa/Nairobi"),
    City("Cairo", "Africa/Cairo"),
    City("Paris", "Europe/Paris"),
    City("London", "Europe/London"),
    City("Cape Verde", "Atlantic/Cape_Verde"),
    City("Nuuk", "America/Nuuk"),
    City("Rio de Janeiro", "America/Sao_Paulo", "Rio"),
    City("Buenos Aires", "America/Argentina/Buenos_Aires"),
    City("St. John's", "America/St_Johns"),
    City("San Juan", "America/Puerto_Rico"),
    City("New York", "America/New_York"),
    City("Chicago", "America/Chicago"),
    City("Denver", "America/Denver"),
    City("Los Angeles", "America/Los_Angeles"),
    City("Anchorage", "America/Anchorage"),
    City("Honolulu", "Pacific/Honolulu"),
)


def midnight(year: int, tz: ZoneInfo) -> datetime:
    """When January 1 begins there, after that year's December 31 (in UTC)."""
    return datetime(year + 1, 1, 1, tzinfo=tz).astimezone(UTC)


@cache
def midnights(year: int) -> tuple[tuple[datetime, City], ...]:
    """Each different midnight and the city it's named for, the first to the last."""
    found: dict[datetime, City] = {}
    for city in CITIES:
        found.setdefault(midnight(year, ZoneInfo(city.zone)), city)
    return tuple(sorted(found.items(), key=lambda m: m[0]))


def whose(at: datetime, year: int, home: ZoneInfo) -> City | None:
    """The city whose January 1 begins on that very minute; None when there's none, or when
    it's midnight at home too."""
    minute = at.astimezone(UTC).replace(second=0, microsecond=0)
    if minute == midnight(year, home):
        return None
    return dict(midnights(year)).get(minute)


@dataclass(frozen=True)
class Plan:
    """What the household set."""

    early: bool = True
    at: time = time(19)
    fall: timedelta = timedelta(minutes=1)
    whose: bool = True
    midnight: bool = True
    show: timedelta = timedelta(minutes=5)
    waits: bool = False  # NY4: for a grown-up's word


@dataclass(frozen=True)
class Word:
    """NY4: what the grown-ups have said about tonight's children's drop."""

    held: datetime | None = None  # when it lands now, after a hold
    lands: datetime | None = None  # sent down, or down by the clock: this is settled
    off: bool = False


@dataclass(frozen=True)
class Drop:
    kind: str
    year: int  # the December it's in
    at: datetime  # when it lands, or would if it's sent on time (UTC)
    fall: timedelta
    show: timedelta
    home: ZoneInfo
    names_city: bool = True
    waits: bool = False  # nobody has sent it down yet
    lets_go: datetime | None = None  # then it won't drop at all
    sent: bool = False

    @property
    def starts(self) -> datetime:
        return self.at - self.fall

    @property
    def ends(self) -> datetime:
        return self.at + self.show

    def lands(self, now: datetime) -> datetime:
        """When it lands as things stand: one that's waiting, if it were sent down now."""
        return max(self.at, now + self.fall) if self.waits else self.at

    def city(self, now: datetime) -> City | None:
        """Whose midnight it lands on."""
        if self.kind == MIDNIGHT or not self.names_city:
            return None
        return whose(self.lands(now), self.year, self.home)


Phase = Literal["before", "waiting", "falling", "landed", "over", "gone"]


@dataclass(frozen=True)
class State:
    phase: Phase
    left: timedelta  # until it lands; below zero after
    fallen: float  # how far down, 0 to 1

    @property
    def done(self) -> bool:
        return self.phase in ("over", "gone")


def state(drop: Drop, now: datetime) -> State:
    left = drop.at - now
    if now < drop.starts:
        return State("before", left, 0.0)
    if drop.waits:
        gone = drop.lets_go is not None and now >= drop.lets_go
        return State("gone" if gone else "waiting", drop.fall, 0.0)
    if now < drop.at:
        return State("falling", left, 1 - left / drop.fall)
    return State("landed" if now < drop.ends else "over", left, 1.0)


def drops(year: int, plan: Plan, home: ZoneInfo, word: Word | None = None) -> tuple[Drop, ...]:
    """The evening's drops, in order: the children's, midnight's, both or neither. Midnight's
    waits for nobody, so a children's one that nobody has sent is let go before it; and it
    isn't dropped on top of a children's one that's still being celebrated."""
    word = word or Word()
    ours = midnight(year, home)
    opens = ours - plan.fall - OPENS_BEFORE
    found: list[Drop] = []
    if plan.early and not word.off:
        set_for = datetime.combine(date(year, 12, 31), plan.at, home).astimezone(UTC)
        at = word.lands or word.held or set_for
        waits = plan.waits and word.lands is None
        latest = opens if plan.midnight else ours - plan.fall
        starts = at - plan.fall
        if not waits or starts < latest:
            found.append(
                Drop(
                    CHILDREN, year, at, plan.fall, plan.show, home, plan.whose, waits,
                    min(starts + WAITS_FOR, latest) if waits else None, word.lands is not None,
                )
            )  # fmt: skip
    if plan.midnight and not any(not d.waits and d.ends > opens for d in found):
        found.append(Drop(MIDNIGHT, year, ours, plan.fall, MIDNIGHT_SHOW, home))
    return tuple(found)


# ----- NY6: the night screen's line -------------------------------------------------------------


@dataclass(frozen=True)
class LineStop:
    name: str
    at: int  # % along the line
    gone: bool  # it's the new year there
    near: bool  # ours, and the ones either side of now: a phone names only these
    side: str  # which way its name runs: "start", "middle" or "end"


@dataclass(frozen=True)
class NightLine:
    """The night screen's sentence, and the dot between the nearest midnights."""

    says: str
    stops: tuple[LineStop, ...]
    dot: float


def _next_is(name: str) -> str:
    return f"{name} is next." if name.endswith("s") else f"{name}'s next."


def night_line(year: int, home: ZoneInfo, now: datetime) -> NightLine:
    ours = midnight(year, home)
    stops = [(at, city) for at, city in midnights(year) if at != ours]
    all_stops: list[tuple[datetime, City | None]] = sorted(
        [*stops, (ours, None)], key=lambda s: s[0]
    )
    i = sum(1 for at, _ in all_stops if at <= now) - 1  # the last there
    first = max(min(i - 1, len(all_stops) - NIGHT_STOPS), 0)
    shown = all_stops[first : first + NIGHT_STOPS]
    step = 100 / (len(shown) - 1)
    along = 0.0
    if 0 <= i < len(all_stops) - 1:
        along = (now - all_stops[i][0]) / (all_stops[i + 1][0] - all_stops[i][0])
    line = tuple(
        LineStop(
            city.on_line if city else "Us", round(k * step), first + k <= i,
            city is None or first + k in (i, i + 1),
            "start" if k == 0 else "end" if k == len(shown) - 1 else "middle",
        )
        for k, (_, city) in enumerate(shown)
    )  # fmt: skip
    if now >= ours:
        says = f"It's {year + 1} here."
    else:
        last = all_stops[i][1] if i >= 0 else None
        ahead = all_stops[i + 1][1]
        coming = _next_is(ahead.name) if ahead else "We're next."
        coming = coming[0].upper() + coming[1:]
        says = f"It's {year + 1} in {last.name}. {coming}" if last else coming
    return NightLine(says, line, round(max((i - first + along) * step, 0), 1))
