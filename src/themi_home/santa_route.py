"""SN1: where Santa is on Christmas Eve, worked out from the time alone (Themi Santa Plan,
"Where Santa is"): no network, no database, and no clock of its own.

He sets off from the North Pole and reaches each stop around its own midnight as December 25
begins, travelling west; stops that share a midnight are 20 minutes apart. Home goes in at the
time the family set. Between stops he follows the great circle, in proportion to the time gone.

`Word` is what the grown-ups have said (SN3): held, he circles the last stop before home until
he's sent on, then takes 20 minutes, and the later stops move by as much. The tracker's page
does `where`'s sums again (`static/santa-globe.js`, `where`): change both together.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

APART = timedelta(minutes=20)  # stops that share a midnight
STAYS = timedelta(minutes=10)  # at each stop
NEAR_ARRIVAL = timedelta(minutes=30)  # a stop this near his arrival at home is left out
SENT_ON = timedelta(minutes=20)  # from the last stop, once he's sent on
FROM_POLE = timedelta(hours=1)  # the way there from the pole, and back
MILES = 3958.8  # the Earth's radius
POLE = "the North Pole"
OURS = "our house"


@dataclass(frozen=True)
class Stop:
    name: str
    lat: float
    lon: float
    zone: str


STOPS = (
    Stop("Kiritimati", 1.9, -157.4, "Pacific/Kiritimati"),
    Stop("Auckland", -36.8, 174.8, "Pacific/Auckland"),
    Stop("Sydney", -33.9, 151.2, "Australia/Sydney"),
    Stop("Tokyo", 35.7, 139.7, "Asia/Tokyo"),
    Stop("Manila", 14.6, 121.0, "Asia/Manila"),
    Stop("Bangkok", 13.8, 100.5, "Asia/Bangkok"),
    Stop("Kathmandu", 27.7, 85.3, "Asia/Kathmandu"),
    Stop("Mumbai", 19.1, 72.9, "Asia/Kolkata"),
    Stop("Dubai", 25.2, 55.3, "Asia/Dubai"),
    Stop("Nairobi", -1.3, 36.8, "Africa/Nairobi"),
    Stop("Athens", 38.0, 23.7, "Europe/Athens"),
    Stop("Paris", 48.9, 2.3, "Europe/Paris"),
    Stop("London", 51.5, -0.1, "Europe/London"),
    Stop("Reykjavík", 64.1, -21.9, "Atlantic/Reykjavik"),
    Stop("Nuuk", 64.2, -51.7, "America/Nuuk"),
    Stop("St. John's", 47.6, -52.7, "America/St_Johns"),
    Stop("Halifax", 44.6, -63.6, "America/Halifax"),
    Stop("New York", 40.7, -74.0, "America/New_York"),
    Stop("Chicago", 41.9, -87.6, "America/Chicago"),
    Stop("Denver", 39.7, -105.0, "America/Denver"),
    Stop("Honolulu", 21.3, -157.9, "Pacific/Honolulu"),
)


@dataclass(frozen=True)
class Visit:
    """One place on his way: when he reaches it and when he leaves. `known`: whether its
    place on the map is (home's isn't when no address is saved)."""

    name: str
    lat: float
    lon: float
    at: datetime
    leaves: datetime
    home: bool = False
    known: bool = True


@dataclass(frozen=True)
class Word:
    """What the grown-ups have said. `waits`: from the time he'd arrive he circles until he's
    sent on, and he hasn't been until someone says so."""

    waits: bool = False
    held_at: datetime | None = None
    sent_at: datetime | None = None
    been_at: datetime | None = None


@dataclass(frozen=True)
class Way:
    """His night as it stands: the visits, and from `since` the one he stays at (circling the
    last stop before home, or at our house until someone says he's been)."""

    visits: tuple[Visit, ...]
    stays: int | None = None
    since: datetime | None = None
    been: datetime | None = None  # when he came to ours, once he's known to have been
    waited: bool = False  # he circled before he came
    late: bool = False  # asked to wait, and nobody has sent him on: no time to give

    @property
    def home(self) -> int:
        return next(i for i, v in enumerate(self.visits) if v.home)

    def here_since(self, now: datetime) -> bool:
        """Whether he's staying where `stays` says by now."""
        return self.stays is not None and self.since is not None and now >= self.since


@dataclass(frozen=True)
class Where:
    """`at`: the visit he's at, or `None` between `last` and `next`."""

    lat: float
    lon: float
    last: Visit
    at: Visit | None
    next: Visit | None
    circling: bool = False
    miles: int | None = None  # from home, to the nearest 50; None when home isn't known

    @property
    def words(self) -> str:
        """ "In Nuuk", "Between Nuuk and St. John's", "Circling Denver"."""
        if self.circling:
            return f"Circling {self.last.name}"
        if self.at is None:
            assert self.next is not None
            return f"Between {self.last.name} and {self.next.name}"
        return f"{'At' if self.at.home or self.at.name == POLE else 'In'} {self.at.name}"


# ----- the globe ------------------------------------------------------------------------


def _vector(lat: float, lon: float) -> tuple[float, float, float]:
    a, b = math.radians(lat), math.radians(lon)
    return math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a)


def _angle(a: tuple[float, float], b: tuple[float, float]) -> float:
    dot = sum(p * q for p, q in zip(_vector(*a), _vector(*b), strict=True))
    return math.acos(max(-1.0, min(1.0, dot)))


def along(a: tuple[float, float], b: tuple[float, float], share: float) -> tuple[float, float]:
    """The point `share` of the great circle's way from a to b."""
    angle = _angle(a, b)
    if angle < 1e-6:
        return b
    p, q = _vector(*a), _vector(*b)
    k, m = math.sin((1 - share) * angle), math.sin(share * angle)
    x, y, z = ((k * u + m * v) / math.sin(angle) for u, v in zip(p, q, strict=True))
    return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def miles_apart(a: tuple[float, float], b: tuple[float, float]) -> int:
    """To the nearest 50."""
    return round(_angle(a, b) * MILES / 50) * 50


# ----- the route ------------------------------------------------------------------------


def arrives(year: int, arrival: time, tz: ZoneInfo) -> datetime:
    """When he's due at ours: on the 24th, or the 25th for a time after midnight."""
    day = date(year, 12, 24 if arrival.hour >= 12 else 25)
    return datetime.combine(day, arrival, tz).astimezone(UTC)


def route(
    year: int, home: tuple[float, float] | None, arrival: time, tz: ZoneInfo
) -> tuple[Visit, ...]:
    """Everywhere he goes that night, in order, with home at its time. Stops on home's own
    time, or within 30 minutes of his arrival, are left out."""
    eve = date(year, 12, 25)
    ours = arrives(year, arrival, tz)
    offset = datetime.combine(eve, time(0), tz).utcoffset()
    timed: list[tuple[datetime, Stop]] = []
    shared: dict[datetime, int] = {}
    for stop in STOPS:  # east to west
        local = datetime.combine(eve, time(0), ZoneInfo(stop.zone))
        midnight = local.astimezone(UTC)
        nth = shared.get(midnight, 0)
        shared[midnight] = nth + 1
        at = midnight + nth * APART
        if local.utcoffset() != offset and abs(at - ours) > NEAR_ARRIVAL:
            timed.append((at, stop))
    timed.sort(key=lambda t: t[0])
    before = [s for at, s in timed if at < ours]
    after = [s for at, s in timed if at > ours]
    if home is None:  # somewhere on his way, so that the way has a shape
        ends = [(s.lat, s.lon) for s in (*before[-1:], *after[:1])]
        spot = along(ends[0], ends[-1], 0.5) if len(ends) > 1 else ends[0]
    else:
        spot = home
    visits = [Visit(s.name, s.lat, s.lon, at, at + STAYS) for at, s in timed]
    visits.append(Visit(OURS, *spot, ours, ours + STAYS, home=True, known=home is not None))
    visits.sort(key=lambda v: v.at)
    first, last = visits[0].at, visits[-1].leaves
    start = Visit(POLE, 90.0, 0.0, first - timedelta(days=1), first - FROM_POLE)
    end = Visit(POLE, 90.0, 0.0, last + FROM_POLE, last + timedelta(days=2))
    return (start, *visits, end)


def way(visits: tuple[Visit, ...], word: Word, now: datetime) -> Way:
    """The route as the grown-ups' word leaves it at `now`."""
    ours = next(i for i, v in enumerate(visits) if v.home)
    due, last = visits[ours].at, visits[ours - 1]
    answered = word.sent_at or word.been_at
    circled = word.held_at is not None or (word.waits and answered is not None and answered >= due)
    if word.been_at is None and word.sent_at is None:
        since = None
        if word.held_at is not None:
            since = max(last.at, word.held_at)
        elif word.waits:
            since = due
        if since is not None:
            return Way(visits, ours - 1, since, late=word.held_at is not None)
    come = due
    if circled and word.sent_at is not None:
        come = max(due, word.sent_at + SENT_ON)
    if word.been_at is not None and (word.sent_at is None or word.been_at < come):
        come = word.been_at if circled else min(word.been_at, due)
    moved = _moved(visits, ours, come, circled)
    if word.been_at is None and word.waits:  # here, till someone says he's been
        return Way(moved, ours, come, waited=circled)
    been = come if word.been_at is not None or now >= come else None
    return Way(moved, been=been, waited=circled)


def _moved(
    visits: tuple[Visit, ...], ours: int, come: datetime, circled: bool
) -> tuple[Visit, ...]:
    """Home at `come`, and the later stops moved by as much when it's later than he was due."""
    by = max(come - visits[ours].at, timedelta(0))
    before = [v for v in visits[:ours] if v.at < come]
    if circled and before:  # he leaves the stop he circled 20 minutes before
        before[-1] = replace(before[-1], leaves=max(before[-1].at, come - SENT_ON))
    elif before and before[-1].leaves > come:
        before[-1] = replace(before[-1], leaves=come)
    home = replace(visits[ours], at=come, leaves=come + STAYS)
    later = [replace(v, at=v.at + by, leaves=v.leaves + by) for v in visits[ours + 1 :]]
    return (*before, home, *later)


def where(night: Way, now: datetime) -> Where:
    """Where he is at `now`. The page does the same sums (`static/santa-globe.js`)."""
    visits = night.visits
    ours = visits[night.home]
    if night.stays is not None and night.here_since(now):
        here = visits[night.stays]
        ahead = visits[night.stays + 1] if night.stays + 1 < len(visits) else None
        return _where(here.lat, here.lon, here, here, ahead, ours, circling=not here.home)
    i = max((k for k, v in enumerate(visits) if v.at <= now), default=0)
    here = visits[i]
    ahead = visits[i + 1] if i + 1 < len(visits) else None
    if now <= here.leaves or ahead is None:
        return _where(here.lat, here.lon, here, here, ahead, ours)
    share = (now - here.leaves) / (ahead.at - here.leaves)
    lat, lon = along((here.lat, here.lon), (ahead.lat, ahead.lon), share)
    return _where(lat, lon, here, None, ahead, ours)


def _where(
    lat: float, lon: float, last: Visit, at: Visit | None, ahead: Visit | None, ours: Visit,
    *, circling: bool = False,
) -> Where:  # fmt: skip
    miles = None
    if ours.known and not (at is not None and at.home):
        miles = miles_apart((lat, lon), (ours.lat, ours.lon)) or None
    return Where(lat, lon, last, at, ahead, circling, miles)
