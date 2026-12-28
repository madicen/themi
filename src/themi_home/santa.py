"""SN1: Santa on Christmas Eve (Themi Santa Plan): where he is, worked out from the time
(`santa_route`), and "where's Santa?" in chat.

Everything about him is fixed text from here: no model decides or words where he is, nothing is
looked up, and nothing leaves the house. He's shown on December 24 and 25 and no other day.

What Themi never says about him: whether he's real, or that anything he brings is earned (no
list, no watching, nothing about sleep or behaviour).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar
from zoneinfo import ZoneInfo

from pydantic import field_validator

from themi import clock
from themi.accounts.household import HouseholdSettings
from themi.accounts.setting import setting
from themi.channels.kinds import MessageKind
from themi.core.tools import ToolContext, tool
from themi.localtime import time_words
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi_home import home_groups, keys
from themi_home.groups import CHILDREN
from themi_home.santa_route import POLE, Way, Where, Word, route, way, where

if TYPE_CHECKING:
    from themi.core.services import Services

NAME = "santa"
EARLIEST, LATEST = time(20), time(2)  # when he may reach a home: 8 pm to 2 am
OTHER_DAYS = "Santa sets off on December 24. Ask me that day and I'll say where he is."


class SantaHousehold(HouseholdSettings):
    module: ClassVar[str] = NAME
    row_title: ClassVar[str] = "Santa"
    arrival: str = setting(
        "23:45", "He reaches us around", "From 8 pm to 2 am, on Christmas Eve.", widget="time"
    )
    up_at: str = setting(
        "07:00", "Grown-ups are up around", "What the wall says on Christmas morning.",
        widget="time",
    )  # fmt: skip

    wait_for_word: bool = setting(
        True, "Wait for a grown-up's word",
        "He circles nearby until one of you sends him on, and the wall says he's been only when "
        "one of you has said so.",
    )  # fmt: skip

    presents_hidden: bool = setting(  # SN5
        True, "Keep presents off the wall",
        "From December 1 to 25 the wall says a parcel is due, or here, and never which shop it's "
        "from. Your chats and the website still say.",
    )  # fmt: skip

    def said(self) -> str:
        return f"He reaches us around {time_words(time.fromisoformat(self.arrival))}"

    @field_validator("arrival", "up_at")
    @classmethod
    def _time(cls, value: str) -> str:
        try:
            parsed = time.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(f"'{value}' isn't a time like 23:45") from exc
        return f"{parsed:%H:%M}"

    @field_validator("arrival")
    @classmethod
    def _at_night(cls, value: str) -> str:
        if LATEST < time.fromisoformat(value) < EARLIEST:
            raise ValueError("he comes between 8 pm and 2 am")
        return value


class Santa:
    """Where he is, for chat, the wall and a child who asks (`keys.santa`)."""

    def __init__(self, services: Services) -> None:
        from themi_home.santa_side import SantaSide

        self.services = services
        self.side = SantaSide(self)  # SN3

    # ----- the night --------------------------------------------------------------------

    def zone(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def today(self) -> date:
        return clock.now().astimezone(self.zone()).date()

    def is_on(self) -> bool:
        """December 24 and 25, in the family's time."""
        day = self.today()
        return day.month == 12 and day.day in (24, 25)

    def hides_presents(self) -> bool:
        """SN5: December 1 to 25, unless they've turned it off."""
        day = self.today()
        return day.month == 12 and day.day <= 25 and self.settings().presents_hidden

    def settings(self) -> SantaHousehold:
        return self.services.store.household(SantaHousehold)

    def arrival(self) -> time:
        return time.fromisoformat(self.settings().arrival)

    def word(self) -> Word:
        """What the grown-ups have said about tonight."""
        return self.side.word()

    def night(self, now: datetime | None = None, word: Word | None = None) -> Way:
        """His whole night as it stands (or would, with that `word`)."""
        now = now or clock.now()
        travel = self.services.maybe(keys.travel)
        found = travel.home() if travel is not None else None
        spot = (found[1].lat, found[1].lon) if found else None
        visits = route(self.today().year, spot, self.arrival(), self.zone())
        return way(visits, word or self.word(), now)

    # ----- in words ---------------------------------------------------------------------

    def at(self, moment: datetime) -> str:
        """A stop's time as the family says it, to the nearest 5 minutes: "7:30 pm"."""
        near = moment.astimezone(self.zone()) + timedelta(minutes=2, seconds=30)
        return time_words(near.replace(minute=near.minute - near.minute % 5).time())

    def told(self) -> str:
        """ "Where's Santa?", answered."""
        if not self.is_on():
            return OTHER_DAYS
        now = clock.now()
        night = self.night(now)
        return self._told(night, where(night, now), now)

    def _told(self, night: Way, here: Where, now: datetime) -> str:
        ours = night.visits[night.home]
        setting_off = night.visits[0]
        reaches = "in a while" if night.late else f"around {self.at(ours.at)}"
        if now < setting_off.leaves:
            return (
                f"Santa's at {POLE}. He sets off around {self.at(setting_off.leaves)}, and he "
                f"reaches our house {reaches}."
            )
        if here.next is None:
            been = f"He's been to ours, around {self.at(night.been)}. " if night.been else ""
            return f"{been}Santa's been all the way round, and he's back at {POLE}."
        about = f", about {here.miles:,} miles from us" if here.miles else ""
        place = here.words[0].lower() + here.words[1:]
        said = f"Santa's {place}{about}."
        if night.been is not None and here.last is not ours:
            return f"{said} He's been to ours, around {self.at(night.been)}."
        if here.circling or here.at is ours or here.last is ours:
            return said
        if here.next is ours:
            return f"{said} He reaches our house {reaches}."
        return (
            f"{said} Next is {here.next.name}, around {self.at(here.next.at)}. "
            f"He reaches our house {reaches}."
        )


@tool(
    "where_is_santa",
    "Where Santa is right now on Christmas Eve, when they ask ('where's Santa?', 'has Santa "
    "left yet?', 'when does Santa get to us?'). Any other day it says when he sets off. Themi "
    "says its answer to them itself; add nothing about where he is.",
    {},
)
async def where_is_santa(ctx: ToolContext, args: dict[str, Any]) -> str:
    said = ctx.services.get(keys.santa).told()
    ctx.replies.append(said)
    ctx.asked.append(said)  # word for word: no model words it
    return said


class SantaModule(Module):
    """SN1: Santa on Christmas Eve."""

    name = NAME
    title = "Santa"
    group = CHILDREN
    icon = icons.SANTA
    summary = "Where Santa is on Christmas Eve, and when he reaches your house."
    outside = STAYS_HOME
    sample = (
        Said("Where's Santa?", me=True),
        Said(
            "Santa's in Nuuk, about 2,550 miles from us. Next is St. John's, around 7:30 pm, "
            "and our house around 11:45 pm."
        ),
    )
    aliases = ("christmas", "christmas eve", "father christmas", "santa tracker", "presents")
    cost = "Free"
    optional = (
        "children", "children_school", "children_tween", "travel", "parcels", "wall",
    )  # fmt: skip
    household = SantaHousehold
    actions = ("santa_side",)
    own_screen_only = ("santa_side",)  # CH4
    migrations = Path(__file__).parent / "santa_schema"
    ownership = own.tables(
        {
            "santa_jobs": own.HOUSEHOLD,
            "santa_nights": own.HOUSEHOLD,
            "santa_children": own.HOUSEHOLD,  # SN6
            "santa_private": own.local(),
        }
    )
    message_kinds = (  # SN3
        MessageKind(
            "santa_side", "receptivity", held_by=("burnout",), as_written=True, private=True
        ),
        MessageKind(
            "santa_word", "neither", timing="at_once", silent=True, as_written=True, private=True
        ),
    )
    tool_groups = (home_groups.SANTA,)

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.santa_side import BUTTON, santa_job, santa_jobs, santa_night
        from themi_home.santa_wall import SantaWall
        from themi_home.web.santa_wall_pages import morning_part, wall_part

        santa = ctx.provide(Santa(ctx.services))
        ctx.tool(where_is_santa)
        parcels = ctx.services.maybe(keys.deliveries)
        if parcels is not None:  # SN5
            parcels.wall_may_name.append(lambda: not santa.hides_presents())
        on_wall = SantaWall(santa)
        ctx.wall(wall_part(on_wall))  # SN2
        ctx.wall(morning_part(on_wall))  # SN4
        side = santa.side  # SN3
        side.install()
        ctx.tool(santa_night)
        ctx.tool(santa_job)
        ctx.tool(santa_jobs)
        children = ctx.services.maybe(keys.children)
        if children is not None:  # SN6
            from themi_home.santa_children import SantaChildren, santa_child
            from themi_home.web import santa_pages

            ctx.provide(SantaChildren(santa, children)).install()
            ctx.tool(santa_child)
            ctx.web(santa_pages.routes)
        ctx.button(BUTTON, side.on_button)
        ctx.periodic("santa.evening", timedelta(minutes=5), side.evening)
        ctx.periodic("santa.word", timedelta(minutes=1), side.ask)
