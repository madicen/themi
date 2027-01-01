"""NY2: the ball drop on the wall (Themi New Year Plan): the banner on December 31, and the
countdown and the ball, opened from it or by itself a minute before the ball starts down.

What the page gets says how long is left and never what time that is: the early drop's real time
isn't on a frame, in its words or in its data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from themi import clock
from themi.core.wording import and_list
from themi.localtime import time_words
from themi_home import keys
from themi_home.new_year import NewYear
from themi_home.new_year_drop import (
    CHILDREN,
    MIDNIGHT,
    OPENS_BEFORE,
    Drop,
    NightLine,
    night_line,
    state,
)

HEADS_UP = timedelta(minutes=5)  # how long before it opens the page is told when
SMALL_HOURS = time(1)  # when the night line goes, and the morning may come
MORNING_FOR = timedelta(hours=1)  # after the grown-ups are up
AGAIN = timedelta(minutes=1)  # Fireworks again
POPS = ("pop-1", "pop-2", "pop-3")  # tools/make_pops.py
LONGEST = 46  # letters the sign has room for


@dataclass(frozen=True)
class Banner:
    title: str
    whose: str  # "Midnight in Rio de Janeiro"
    lead: str  # "In", or ""
    left: str  # "42 min"


@dataclass(frozen=True)
class NewYearCard:
    banner: Banner | None
    night: NightLine | None = None  # NY6: the night screen's


@dataclass(frozen=True)
class Morning:
    """NY6: January 1, once a ball has dropped."""

    day: str  # "Friday, January 1"
    year: int
    now: str  # "It's 6:20 am. The grown-ups are up around 8 am."
    again: bool  # Fireworks again
    story: str = ""  # SY2: where "A story" goes


@dataclass(frozen=True)
class BallDrop:
    """The ball drop as its template and its script take it."""

    id: str  # one a drop: closed on a frame, it doesn't open itself there again
    title: str
    whose: str
    happy: str  # "Happy New Year, Wren!"
    year: int
    night: bool  # midnight's, in its night colours
    data: str  # for new-year.js, as JSON
    look: str = "bright"  # NY3: the fireworks': or "soft", or "none"
    pops: tuple[str, ...] = ()  # their sounds, under static/audio/pops; none when it's silent
    volume: float = 1.0


@dataclass(frozen=True)
class OpensIn:
    """Not yet: when the page should ask again."""

    ms: int


def _ms(left: timedelta) -> int:
    return round(left / timedelta(milliseconds=1))


def short_left(left: timedelta) -> str:
    """ "42 min", "5 h 42": the whole minutes, as the countdown a tap opens says them."""
    minutes = max(left // timedelta(minutes=1), 1)
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest}" if rest else f"{hours} h"


class NewYearWall:
    def __init__(self, new_year: NewYear) -> None:
        self.new_year = new_year
        self.services = new_year.services

    # ----- which drop --------------------------------------------------------------------

    def _on_the_banner(self) -> Drop | None:
        """The one the banner counts to, all day: the children's, or midnight's in a home with
        no early one. After the children's there's none: a countdown to midnight would tell a
        child the first was early."""
        found = self.new_year.drops()
        early = next((d for d in found if d.kind == CHILDREN), None)
        if early is not None or self.new_year.word().off:
            return early
        return next((d for d in found if d.kind == MIDNIGHT), None)

    def _opened(self, now: datetime) -> Drop | None:
        """The one that has opened itself."""
        for drop in self.new_year.drops():
            if drop.starts - OPENS_BEFORE <= now and not state(drop, now).done:
                return drop
        return None

    def showing(self) -> Drop | None:
        """What a tap on the banner opens, and what an open page asks after."""
        now = clock.now()
        opened = self._opened(now)
        if opened is not None:
            return opened
        drop = self._on_the_banner()
        return drop if drop is not None and not state(drop, now).done else None

    # ----- the banner --------------------------------------------------------------------

    def cards(self) -> tuple[NewYearCard, ...]:
        now = clock.now()
        banner, night = self._banner(now), self._night(now)
        return (NewYearCard(banner, night),) if banner or night else ()

    def _night(self, now: datetime) -> NightLine | None:
        """NY6: from the wall's bedtime on December 31 until 1 am: where the new year has got
        to. Nothing in a home with neither drop."""
        from themi_home.wall_view import WallView

        here, chosen = now.astimezone(self.new_year.zone()), self.new_year.settings()
        year = self.new_year.year()
        if year is None or not (chosen.early_drop or chosen.midnight_drop):
            return None
        tonight = here.hour >= 12 if here.month == 12 else here.time() < SMALL_HOURS
        if not tonight or not WallView(self.services).is_night():
            return None
        return night_line(year, self.new_year.zone(), now)

    def _banner(self, now: datetime) -> Banner | None:
        from themi_home.wall_view import WallView

        drop = self._on_the_banner()
        if drop is None:
            return None
        here = state(drop, now)
        wakes = WallView(self.services).morning()
        if here.done or now < datetime.combine(
            date(drop.year, 12, 31), wakes, self.new_year.zone()
        ):
            return None
        if here.phase == "landed":
            return Banner("Happy New Year!", self.whose(drop, now), "", "Now")
        lead, left = ("In", short_left(here.left)) if here.phase == "before" else ("", "Now")
        if here.phase == "waiting":
            left = "Nearly time"
        return Banner("The ball drops tonight", self.whose(drop, now), lead, left)

    def whose(self, drop: Drop, now: datetime) -> str:
        if drop.kind == MIDNIGHT:
            return "Midnight, here at home"
        city = drop.city(now)
        return f"Midnight in {city.name}" if city else "Our own midnight"

    # ----- NY5: the wall's clock ----------------------------------------------------------

    def hides_clock(self, now: datetime) -> bool:
        """From an hour before the children's drop until the wall's bedtime that evening. A hold
        doesn't move it: a clock that came back would say the time."""
        from themi_home.wall_view import WallView

        start = self.new_year.side.clock_hides_from()
        if start is None:
            return False
        zone, bed = self.new_year.zone(), WallView(self.services).bedtime()
        night = start.astimezone(zone).date() + timedelta(days=1 if bed.hour < 12 else 0)
        return start <= now < datetime.combine(night, bed, zone)

    # ----- the ball drop ------------------------------------------------------------------

    def view(self) -> BallDrop | None:
        drop = self.showing()
        return self._ball_drop(drop, clock.now()) if drop else None

    def layer(self, now: datetime) -> BallDrop | OpensIn | None:
        """It opens itself a minute before the ball starts down; a little before that, the page
        is told how long until it does, since it only asks once a minute."""
        drop = self._opened(now)
        if drop is not None:
            return self._ball_drop(drop, now)
        waits = [d.starts - OPENS_BEFORE - now for d in self.new_year.drops()
                 if not state(d, now).done]  # fmt: skip
        soon = min((w for w in waits if w > timedelta(0)), default=None)
        return OpensIn(_ms(soon)) if soon is not None and soon <= HEADS_UP else None

    def _ball_drop(self, drop: Drop, now: datetime) -> BallDrop:
        from themi_home.wall_view import WallView

        chosen = self.new_year.settings()
        night = drop.kind == MIDNIGHT  # soft and silent, whatever's chosen (NY6)
        return BallDrop(
            id=self._id(drop),
            title="New Year's Eve",
            whose=self.whose(drop, now),
            happy=self.happy(drop),
            year=drop.year + 1,
            night=night,
            data=self.for_page(drop, now),
            look="soft" if night and chosen.fireworks != "none" else chosen.fireworks,
            pops=POPS if chosen.sound == "pops" and not night else (),
            volume=WallView(self.services).alert_volume(),
        )

    def _id(self, drop: Drop) -> str:
        """A second children's one the same night has its own: a frame that closed the first
        still opens it."""
        again = int(self.new_year.side.row().get("again") or 0) if drop.kind == CHILDREN else 0
        return f"{drop.year}-{drop.kind}" + (f"-{again + 1}" if again else "")

    def happy(self, drop: Drop) -> str:
        """What the sign says at zero: with the children's names, for theirs."""
        names = self.new_year.children_here() if drop.kind == CHILDREN else []
        said = f"Happy New Year, {and_list(names)}!" if names else "Happy New Year!"
        return said if len(said) <= LONGEST else "Happy New Year, everyone!"

    # ----- NY6: New Year's morning ----------------------------------------------------------

    def morning(self, now: datetime) -> Morning | None:
        """On January 1, when a ball has dropped: from the small hours, once the wall has gone
        quiet, till it's closed or an hour after the grown-ups are up."""
        from themi_home.wall_view import WallView

        here, year = now.astimezone(self.new_year.zone()), self.new_year.year()
        if year is None or here.month == 12 or self.new_year.side.row().get("closed_at"):
            return None
        bed = WallView(self.services).bedtime()
        quiet = max(SMALL_HOURS, bed) if bed.hour < 12 else SMALL_HOURS
        up = datetime.combine(here.date(), self.new_year.settings().up(), here.tzinfo)
        if here.time() < quiet or now >= up + MORNING_FOR:
            return None
        landed = bool(self.new_year.side.row().get("landed_first"))
        if not landed and not any(state(d, now).phase == "over" for d in self.new_year.drops()):
            return None
        says = f"It's {time_words(here.time())}."
        if now < up:
            says += f" The grown-ups are up around {time_words(up.time())}."
        kept = says.replace(" am", "\u00a0am").replace(" pm", "\u00a0pm")  # on one line
        again = self.new_year.settings().fireworks != "none"
        stories = self.services.maybe(keys.stories)
        story = stories.button(early=now < up) if stories is not None else ""
        return Morning(f"{here:%A}, {here:%B} {here.day}", year + 1, kept, again, story)

    def again(self) -> BallDrop | None:
        """Fireworks again: a minute of them, from a dark sky and silent, while the morning's
        there."""
        morning = self.morning(clock.now())
        if morning is None or not morning.again:
            return None
        id = f"{morning.year - 1}-again"
        data = {"id": id, "phase": "landed", "left": 0, "fall": 60000, "show": _ms(AGAIN),
                "waits": False, "whose": ""}  # fmt: skip
        return BallDrop(
            id=id, title="New Year's Day", whose="", happy="Happy New Year!", year=morning.year,
            night=False, data=json.dumps(data), look=self.new_year.settings().fireworks,
        )  # fmt: skip

    def for_page(self, drop: Drop, now: datetime) -> str:
        """The drop for new-year.js, as JSON: how long is left, never what time that is."""
        here = state(drop, now)
        return json.dumps(
            {
                "id": self._id(drop),
                "phase": here.phase,
                "left": _ms(here.left),
                "fall": _ms(drop.fall),
                "show": _ms(drop.show),
                "waits": drop.waits,
                "whose": self.whose(drop, now),
            }
        )

    def ball(self) -> str | None:
        """The drop as it stands, for a page that has it open."""
        drop = self.showing()
        return self.for_page(drop, clock.now()) if drop else None
