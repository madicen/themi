"""NY1: the ball drop on New Year's Eve (Themi New Year Plan): midnight's, and an early one for
the children at whatever time the grown-ups pick. The sums are `new_year_drop`'s.

Everything about it is fixed text from here: no model decides or words when it drops, nothing is
looked up, and nothing leaves the house. It's there on December 31 and January 1 and no other day.

What Themi never does with it: say something untrue about the time (it names a city only when
it's midnight there), give the early one away on the wall, or tie it to bedtime, behaviour or
chores.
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
from themi_home.new_year_drop import CHILDREN as EARLY
from themi_home.new_year_drop import MIDNIGHT, Drop, Plan, Word, drops, state

if TYPE_CHECKING:
    from themi.core.services import Services

NAME = "new_year"
LOOKS = {"bright": "Bright", "soft": "Soft and slow", "none": "None"}
SOUNDS = {"pops": "Quiet pops", "silent": "Silent"}
SHOWS = {2: "2 minutes", 5: "5 minutes", 10: "10 minutes"}
REALLY = {"whose": "Say whose midnight it is", "ask": "Say to ask one of you"}  # NY7
FALLS = {1: "1 minute", 2: "2 minutes", 5: "5 minutes", 10: "10 minutes"}


class NewYearHousehold(HouseholdSettings):
    module: ClassVar[str] = NAME
    row_title: ClassVar[str] = "New Year's Eve"
    early_drop: bool = setting(
        True, "An early drop for the children", "The wall counts down to your time as New Year."
    )
    drops_at: str = setting(
        "19:00", "The ball drops at", "Any time on December 31.", widget="time"
    )  # fmt: skip
    falls_over: int = setting(1, "Comes down over", choices=FALLS)
    says_whose: bool = setting(
        True, "Say whose midnight it is", "When a city's midnight matches your time."
    )
    hide_clock: bool = setting(  # NY5
        True, "Hide the wall's clock",
        "From an hour before the children's drop until the wall's bedtime.",
    )  # fmt: skip
    wait_for_word: bool = setting(  # NY4
        True, "Wait for a grown-up's word",
        "The children's ball stays at the top until one of you sends it down.",
    )  # fmt: skip
    asked_really: str = setting(  # NY7
        "whose", "If a child asks whether it's really midnight", "At the wall, from school age.",
        choices=REALLY,
    )  # fmt: skip
    # NY3
    fireworks: str = setting("bright", "Fireworks", choices=LOOKS)
    sound: str = setting(
        "pops",
        "Sound",
        "From the wall, as loud as its alerts. Midnight's is always silent.",
        choices=SOUNDS,
    )
    fireworks_for: int = setting(5, "Fireworks for", choices=SHOWS)
    midnight_drop: bool = setting(True, "Drop again at midnight", "Dimmer, and always silent.")
    up_at: str = setting(  # NY6
        "08:00", "Grown-ups are up around", "What the wall says on New Year's morning.",
        widget="time",
    )  # fmt: skip

    def up(self) -> time:
        return time.fromisoformat(self.up_at)

    def said(self) -> str:
        if self.early_drop:
            return f"The ball drops at {time_words(time.fromisoformat(self.drops_at))}"
        return "The ball drops at midnight" if self.midnight_drop else "No ball drop"

    @field_validator("drops_at", "up_at")
    @classmethod
    def _time(cls, value: str) -> str:
        try:
            parsed = time.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(f"'{value}' isn't a time like 19:00") from exc
        return f"{parsed:%H:%M}"

    @field_validator("falls_over")
    @classmethod
    def _over(cls, value: int) -> int:
        if value not in FALLS:
            raise ValueError("it comes down over 1, 2, 5 or 10 minutes")
        return value

    def plan(self) -> Plan:
        return Plan(
            early=self.early_drop,
            at=time.fromisoformat(self.drops_at),
            fall=timedelta(minutes=self.falls_over),
            whose=self.says_whose,
            midnight=self.midnight_drop,
            show=timedelta(minutes=self.fireworks_for),
            waits=self.wait_for_word,
        )


def how_long(left: timedelta) -> str:
    """ "42 minutes", "5 hours and 2 minutes": the whole ones, as the wall counts them."""
    minutes = max(left // timedelta(minutes=1), 1)
    hours, rest = divmod(minutes, 60)
    parts = [f"{n} {what}{'' if n == 1 else 's'}" for n, what in ((hours, "hour"), (rest, "minute"))
             if n]  # fmt: skip
    return " and ".join(parts)


class NewYear:
    """The evening's drops, for chat, the wall and a child who asks (`keys.new_year`)."""

    def __init__(self, services: Services) -> None:
        from themi_home.new_year_side import NewYearSide

        self.services = services
        self.side = NewYearSide(self)  # NY4

    # ----- the evening ------------------------------------------------------------------

    def zone(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def today(self) -> date:
        return clock.now().astimezone(self.zone()).date()

    def year(self) -> int | None:
        """The December this night began in: on December 31 and January 1, else None."""
        day = self.today()
        if (day.month, day.day) == (12, 31):
            return day.year
        return day.year - 1 if (day.month, day.day) == (1, 1) else None

    def settings(self) -> NewYearHousehold:
        return self.services.store.household(NewYearHousehold)

    def word(self) -> Word:
        """What the grown-ups have said about tonight."""
        return self.side.word()

    def drops(self, plan: Plan | None = None, word: Word | None = None) -> tuple[Drop, ...]:
        """Tonight's, as they stand (or would, with that `plan` or `word`); none on any other
        day."""
        year = self.year()
        if year is None:
            return ()
        return drops(year, plan or self.settings().plan(), self.zone(), word or self.word())

    def children_here(self) -> list[str]:
        """What the children who are with us go by."""
        children = self.services.maybe(keys.children)
        if children is None:
            return []
        return [c.called for c in children.children() if children.with_us(c.id)]

    # ----- in words ---------------------------------------------------------------------

    def at(self, moment: datetime) -> str:
        return time_words(moment.astimezone(self.zone()).time())

    def told(self) -> str:
        """ "When does the ball drop?", answered."""
        settings, now = self.settings(), clock.now()
        if not settings.early_drop and not settings.midnight_drop:
            return "No ball drops this New Year's Eve: both are off in Themi's settings."
        if self.today().month != 12 or self.year() is None:
            return self._other_days(settings)
        found = self.drops()
        said = [s for drop in found if (s := self._says(drop, now, len(found) > 1))]
        return " ".join(said) or "There's no more ball drop tonight."

    def told_child(self) -> str:
        """The same, to a child: how long it is, as the wall says it, and never the time."""
        now, found = clock.now(), self.drops()
        if any(d.kind == EARLY and state(d, now).phase == "over" for d in found):
            return "It's come down already. Happy New Year!"  # NY7: and none's still to come
        drop = next((d for d in found if not state(d, now).done), None)
        if self.year() is None or drop is None:
            return "The ball drops on New Year's Eve."
        here = state(drop, now)
        if here.phase == "waiting":
            return "It's waiting at the top for a grown-up to send it down."
        if here.phase == "landed":
            return "It's just come down. Happy New Year!"
        return f"In {how_long(here.left)}."

    def _other_days(self, settings: NewYearHousehold) -> str:
        early = time_words(time.fromisoformat(settings.drops_at))
        when = (
            f"at {early} for the children, and again at midnight"
            if settings.early_drop and settings.midnight_drop
            else f"at {early} for the children" if settings.early_drop
            else "at midnight"
        )  # fmt: skip
        return f"The ball drops on December 31, {when}."

    def _says(self, drop: Drop, now: datetime, both: bool) -> str:
        here = state(drop, now)
        if drop.kind == MIDNIGHT:
            again = " again" if both else ""
            if here.phase in ("landed", "over"):
                return "The ball came down at midnight."
            return f"The ball drops{again} at midnight, in {how_long(here.left)}."
        if here.phase == "waiting":
            return "The children's ball is waiting at the top for one of you to send it down."
        if here.phase == "gone":
            return "Nobody sent the children's ball down, so it was let go."
        if here.phase in ("landed", "over"):
            return f"The children's ball came down at {self.at(drop.at)}."
        city = drop.city(now)
        whose = f" That's midnight in {city.name}." if city else ""
        return f"The children's ball drops at {self.at(drop.at)}, in {how_long(here.left)}.{whose}"


@tool(
    "when_ball_drops",
    "When the New Year's Eve ball drops on the wall, the children's early one and midnight's, and "
    "whose midnight the early one is ('when does the ball drop?', 'how long till the ball "
    "drop?'). Themi says its answer to them itself; add nothing about the time.",
    {},
)
async def when_ball_drops(ctx: ToolContext, args: dict[str, Any]) -> str:
    new_year = ctx.services.get(keys.new_year)
    new_year.side.private.keep(ctx.member, ctx.request_text)  # NY4: it says the real time
    said = new_year.told_child() if ctx.member.is_child else new_year.told()
    ctx.replies.append(said)
    ctx.asked.append(said)  # word for word: no model words it
    return said


class NewYearModule(Module):
    """NY1: the ball drop on New Year's Eve."""

    name = NAME
    title = "New Year's Eve"
    group = CHILDREN
    icon = icons.FIREWORK
    summary = "A ball drop on the wall, at midnight and at an earlier time for the children."
    outside = STAYS_HOME
    sample = (
        Said("When does the ball drop?", me=True),
        Said(
            "The children's ball drops at 7 pm, in 42 minutes. That's midnight in Rio de Janeiro. "
            "The ball drops again at midnight, in 5 hours and 42 minutes."
        ),
    )
    aliases = ("new year", "new year's eve", "ball drop", "fireworks", "countdown")
    cost = "Free"
    optional = ("children", "children_school", "children_tween", "wall")
    household = NewYearHousehold
    tool_groups = (home_groups.NEW_YEAR,)
    # NY4
    actions = ("new_year_side",)
    own_screen_only = ("new_year_side",)
    migrations = Path(__file__).parent / "new_year_schema"
    ownership = own.tables(
        {
            "new_year_nights": own.HOUSEHOLD,
            "new_year_private": own.local(),
            "new_year_asked": own.HOUSEHOLD,  # NY7
        }
    )
    message_kinds = (
        MessageKind("new_year_word", "neither", timing="at_once", as_written=True, private=True),
        MessageKind("new_year_asked", "receptivity", as_written=True, private=True),  # NY7
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.new_year_side import BUTTON, ball_drop
        from themi_home.new_year_wall import NewYearWall
        from themi_home.web.new_year_wall_pages import ball_part, morning_part, wall_part

        new_year = ctx.provide(NewYear(ctx.services))
        ctx.tool(when_ball_drops)
        side = new_year.side  # NY4
        side.install()
        ctx.tool(ball_drop)
        ctx.button(BUTTON, side.on_button)
        ctx.periodic("new_year.word", timedelta(seconds=15), side.watch)
        on_wall = NewYearWall(new_year)  # NY2
        ctx.wall(wall_part(on_wall))
        ctx.wall(ball_part(on_wall))
        ctx.wall(morning_part(on_wall))  # NY6
        children = ctx.services.maybe(keys.children)
        school = ctx.services.maybe(keys.school_jobs)
        if children is not None and school is not None and school.talk is not None:  # NY7
            from themi_home.new_year_children import NewYearChildren

            NewYearChildren(new_year, children, school.talk, on_wall.hides_clock).install()
