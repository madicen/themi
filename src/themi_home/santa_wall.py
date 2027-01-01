"""SN2: Santa on the wall: his card on Christmas Eve, and the tracker a tap on it opens.

The card is a strip under Themi's note, there from the wall's morning on December 24 and drawn
again with each poll. For the tracker the server gives the page his night once (`page_way`) and
`static/santa-globe.js` works out each moment from it, so every frame agrees and nothing is
asked for as he moves.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.localtime import time_words
from themi_home import keys
from themi_home.santa_route import POLE, Way, Where, where

if TYPE_CHECKING:
    from themi_home.santa import Santa

SMALL_HOURS = time(4)  # after this, with no word that he's been, he's off the wall
NIGHT_STOPS = 5
MORNING_FOR = timedelta(hours=1)  # after the grown-ups are up


@dataclass(frozen=True)
class NightStop:
    name: str
    at: int  # % along the line
    gone: bool  # he's been there
    near: bool  # ours, and the one or two he's near: a phone names only these
    side: str  # which way its name runs: "start", "middle" or "end"


@dataclass(frozen=True)
class NightLine:
    """SN4: the night screen's one sentence, and the red dot between the nearest stops."""

    says: str
    stops: tuple[NightStop, ...]
    dot: float


@dataclass(frozen=True)
class Morning:
    """SN4: Christmas morning, once he's been."""

    day: str
    came: str  # "Around 12:10 am, after a while circling Denver."
    now: str  # "It's 5:52 am. The grown-ups are up around 7 am."
    story: str = ""  # SY2: where "A story" goes


@dataclass(frozen=True)
class SantaCard:
    place: str  # "Between New York and Chicago"
    next: str  # "Next: Chicago, around 10 pm", or ""
    ours: str  # "Our house, around", or all there is to say: "Our house, in a while"
    ours_at: str  # "11:45 pm", or ""
    night: NightLine  # SN4: what the night screen shows instead


@dataclass(frozen=True)
class Tracker:
    day: str
    place: str
    way: str
    last: int  # the slider's minutes, from when he leaves the pole
    now: int
    starts: str
    ends: str


def _ms(moment: datetime) -> int:
    return round(moment.timestamp() * 1000)


def night_line(night: Way, now: datetime) -> NightLine:
    """The stop behind him and the ones ahead, evenly apart, with him between them."""
    here = where(night, now)
    visits = night.visits
    i = visits.index(here.last)
    first = max(min(i - 1, len(visits) - NIGHT_STOPS), 0)
    shown = visits[first : first + NIGHT_STOPS]
    step = 100 / (len(shown) - 1)
    along = 0.0
    if here.at is None and here.next is not None:
        along = (now - here.last.leaves) / (here.next.at - here.last.leaves)
    near = {here.last.name, here.next.name} if along and here.next else {here.last.name}
    stops = tuple(
        NightStop(
            "Us" if v.home else "North Pole" if v.name == POLE else v.name,
            round(k * step), first + k <= i,
            v.name in near or v.home,
            "start" if k == 0 else "end" if k == len(shown) - 1 else "middle",
        )
        for k, v in enumerate(shown)
    )  # fmt: skip
    place = here.words
    return NightLine(f"Santa's {place[0].lower()}{place[1:]}.", stops,
                     round((i - first + along) * step, 1))  # fmt: skip


class SantaWall:
    def __init__(self, santa: Santa) -> None:
        self.santa = santa
        self.services = santa.services

    # ----- when --------------------------------------------------------------------------

    def _eve(self) -> tuple[datetime, datetime, datetime] | None:
        """The wall's morning on the 24th, its bedtime that night, and the small hours'
        end (SN4: a child who's up early finds "He's been" or nothing of him); None unless
        it's between the first and the last."""
        from themi_home.wall_view import WallView

        view, now = WallView(self.services), clock.now()
        tz = self.santa.zone()
        today = self.santa.today()
        eve = today if today.day == 24 else today - timedelta(days=1)
        if (eve.month, eve.day) != (12, 24):
            return None
        wakes, bed = view.morning(), view.bedtime()
        starts = datetime.combine(eve, wakes, tz)
        ends = datetime.combine(eve + timedelta(days=1), min(wakes, SMALL_HOURS), tz)
        beds = datetime.combine(eve if bed > wakes else eve + timedelta(days=1), bed, tz)
        return (starts, beds, ends) if starts <= now < ends else None

    # ----- the card ----------------------------------------------------------------------

    def cards(self) -> tuple[SantaCard, ...]:
        """One on Christmas Eve, or none. After the wall's bedtime it's still there for a
        touch that wakes the wall, until he's been."""
        eve = self._eve()
        now = clock.now()
        if eve is None:
            return ()
        night = self.santa.night(now)
        if now >= eve[1] and night.been is not None:
            return ()
        here = where(night, now)
        ours = night.visits[night.home]
        coming = ""
        ahead = None if here.circling or here.at is ours else here.next
        if ahead is not None and not ahead.home and ahead.name != POLE:
            coming = f"Next: {ahead.name}, around {self.santa.at(ahead.at)}"
        said, at = self._ours(night, here, now)
        return (SantaCard(here.words, coming, said, at, night_line(night, now)),)

    def _ours(self, night: Way, here: Where, now: datetime) -> tuple[str, str]:
        """The words, and the time that's drawn large after them, if there is one."""
        ours = night.visits[night.home]
        if night.been is not None:
            return "He's been to ours, around", self.santa.at(night.been)
        if night.late or here.circling:
            return "Our house, in a while", ""
        if night.here_since(now):
            return "He's at our house", ""
        return "Our house, around", self.santa.at(ours.at)

    # ----- Christmas morning (SN4) -------------------------------------------------------

    def morning(self, now: datetime) -> Morning | None:
        """On December 25, once he's been: till it's closed, or an hour after the grown-ups
        are up."""
        day = now.astimezone(self.santa.zone())
        if (day.month, day.day) != (12, 25) or self.santa.side.row().get("closed_at"):
            return None
        up = datetime.combine(
            day.date(), time.fromisoformat(self.santa.settings().up_at), day.tzinfo
        )
        night = self.santa.night(now)
        if night.been is None or now >= up + MORNING_FOR:
            return None
        came = f"Around {self.santa.at(night.been)}"
        if night.waited:
            came += f", after a while circling {night.visits[night.home - 1].name}"
        says = f"It's {time_words(day.time())}."
        if now < up:
            says += f" The grown-ups are up around {time_words(up.time())}."
        kept = says.replace(" am", "\u00a0am").replace(" pm", "\u00a0pm")  # on one line
        stories = self.services.maybe(keys.stories)
        story = stories.button(early=now < up) if stories is not None else ""
        return Morning(f"{day:%A}, {day:%B} {day.day}", f"{came}.", kept, story)

    # ----- the tracker -------------------------------------------------------------------

    def tracker(self) -> Tracker | None:
        """On the 24th, and on the 25th once he's been; None on any other day."""
        now = clock.now()
        if not self.santa.is_on():
            return None
        night = self.santa.night(now)
        if self._eve() is None and self.santa.today().day == 25 and night.been is None:
            return None
        first, last = night.visits[0].leaves, night.visits[-1].at
        day = now.astimezone(self.santa.zone())
        minutes = round((now - first) / timedelta(minutes=1))
        whole = round((last - first) / timedelta(minutes=1))
        return Tracker(
            f"{day:%A}, {day:%B} {day.day}",
            where(night, now).words,
            self.page_way(night),
            whole,
            min(max(minutes, 0), whole),
            f"{self.santa.at(first)}, {POLE}",
            f"{self.santa.at(last)}, {POLE}",
        )

    def way(self) -> str | None:
        found = self.tracker()
        return found.way if found else None

    def page_way(self, night: Way) -> str:
        """His night for the page, as JSON: what `where` needs, and nothing a grown-up said."""
        stays = night.stays
        visits: list[dict[str, Any]] = []
        for v in night.visits:
            visits.append({
                "name": v.name, "lat": round(v.lat, 2), "lon": round(v.lon, 2), "at": _ms(v.at),
                "leaves": _ms(v.leaves), "home": v.home, "pole": v.name == POLE,
            })  # fmt: skip
        return json.dumps(
            {
                "visits": visits,
                "stays": stays,
                "since": _ms(night.since) if stays is not None and night.since else None,
                "known": night.visits[night.home].known,
                "zone": self.santa.zone().key,
                "now": _ms(clock.now()),
            }
        )
