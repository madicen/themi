"""What the wall shows (WL2): everything on the home screen, gathered from Themi's own data.

The Themi Wall Plan's "What the family sees". A shared screen guests can see, so:

- Never email, personal lists, energy, praise counts or settings. Tasks set aside from
  shared displays (`off_displays`) and snoozed ones stay off.
- Something not done yesterday is "from yesterday", never "late"; no points, no scores.

Columns: one per person, with the household's shared things in "Together" between them.
A person's column has the routine for the part of the day it is now, their chores due by
today, and the top of their to-do list in the wall's order (F18d: due or overdue first,
important before the rest, then the soonest). Together has chores either of you can do
and the family's to-dos (tasks on both lists).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from itertools import groupby
from typing import TYPE_CHECKING, Any, ClassVar, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from themi import clock, region
from themi.accounts import Member
from themi.accounts.at_home import at_home
from themi.accounts.household import HouseholdSettings
from themi.accounts.setting import PageHeading, setting
from themi.accounts.together import together
from themi.localtime import (
    household_day,
    latest_rollover,
    member_day,
    member_day_start,
    time_words,
    to_utc_iso,
)
from themi.modules.groups import HOUSE_HEADING
from themi.modules.wall import WallButton, WallCard
from themi.standard.item_emoji import emoji_for
from themi_google import parcel_words
from themi_google.deliveries import Parcel
from themi_google.food_orders import FOOD as FOOD_KIND
from themi_home import keys, wall_focus, wall_talk
from themi_home.leftovers import plural_verb
from themi_home.wall_alerts import (
    LOOKING,
    AlertAnswers,
    WallAlert,
    food_alerts,
    heard,
    kitchen_alerts,
    leave_alert,
    parcel_alerts,
    ranked,
)
from themi_home.wall_columns import TOGETHER, TOGETHER_TONE, Place, WallColumns, key_of
from themi_home.wall_lists import CardRow, WallLists

if TYPE_CHECKING:
    from themi.core.calendar_view import Entry
    from themi.core.services import Services
    from themi.drawing.layout import Timeline
    from themi.standard.routines import Routine, Routines
    from themi.standard.tasks import Task
    from themi_cozyla.cozyla_routines import MovedTask

# F60f (bug #265): the most to-dos a column is sent. The frame shows what fits and counts the
# rest into "+N more" (wall-fit.js, F58c); the old 3 (and 5) left half a column empty.
TODOS_SHOWN = 12
FAMILY_TODOS_SHOWN = 12
# WL9c: a tick stays in place, struck through, this long (so a wrong tap can be undone
# there), then folds into its section's "✓ 3 done"
FOLD_AFTER = timedelta(minutes=10)
SMALL_ITEMS = 4
CARD_ROWS = 6  # F69b: a card's items, two columns of three
EVENING_BEFORE_QUIET = timedelta(hours=1)  # as routines' own evening (R1a)
IMPORTANCE = {"high": 0, "normal": 1, "low": 2}
COOKING = re.compile(r"\bcook", re.IGNORECASE)  # a list of dishes ("Things to cook")
DAY_STARTS = 8  # the timeline's earliest start, unless an event is earlier
DAY_STOPS = 21  # F85: where Today ends, unless an event is later (the day card's `DAY_ENDS`)
EVENING_STARTS = time(17)  # F52b: when nobody has an evening routine, as routines' default
MISSING_SHOWN = timedelta(days=3)  # PD5: the note after Not there stays this long

# F52b: the wall's look, as the Wall module's page offers it, and what the page is told:
# "light", "dark", or "auto" (the frame's own dark theme decides, in wall.js).
Look = Literal["Follow the frame", "Light", "Dark", "Dark in the evening"]
AlertSounds = Literal["On", "Kitchen only", "Off"]  # WA4
LastChance = Literal["Off", "1 am", "2 am", "3 am", "4 am"]  # F65m
# F85: Today's card, its hours when nothing is earlier or later
TodayStarts = Literal[
    "5 am", "6 am", "7 am", "8 am", "9 am", "10 am", "11 am", "noon"
]  # fmt: skip
TodayStops = Literal[
    "3 pm", "4 pm", "5 pm", "6 pm", "7 pm", "8 pm", "9 pm", "10 pm", "11 pm", "midnight"
]  # fmt: skip
LAST_CALL_TICKED = timedelta(minutes=10)  # F96: how long one ticked at night still shows
SHORT_VERSION = "{part}, the short version"
REST_KEPT = "The rest is kept."  # BO4: under a column with less on it; never why
LAST_CHANCE = "Last chance"  # F65m: the strip of yesterday's leftovers, after midnight
THEME_COLOR = {"light": "#e8ece6", "dark": "#111317"}
MIN_BLOCK = 1.5  # % of the hours: the narrowest event drawn (a 5-minute one is still seen)
WEEK_EVENTS = 3
TOMORROW_SHOWN = 4
STRIP_FROM = 4  # F77c: from this many people, Together is a strip and the people wrap
ROW_MOST = 4  # F77c: the most columns in a row on the portrait frame
STRIP_ITEMS = 3  # F77c: Together's open items on its strip
COMPACT_FROM = 6  # F77c: from this many people, landscape's one row has compact heads
RAILS_FROM = 4  # F78c: from this many people, the planner's long stretches go in rails
RAIL_HOURS = 4  # F78c: an event this long or longer is a long stretch


@dataclass(frozen=True)
class WallItem:
    key: str  # "task-12", "step-5-2026-11-19": what a tap (WL4) names
    title: str
    sub: str = ""
    done: bool = False
    # WL4: a tap ticks it (or unticks it). A chore's round, once done, can't be undone.
    tappable: bool = True
    asking: bool = False  # "Who did it?" is showing under it
    emoji: str = ""  # F55d (idea #245): the item's emoji, as the tasks picture has it
    # KL4: on a done Together chore, today's "she helped" initials, and whether a long
    # press may add hers (a child in the Little stage)
    helped: tuple[str, ...] = ()
    helpable: bool = False
    # F103e: a task moved to a later routine, saying where: its id, for the line's Undo
    undo: str = ""


@dataclass(frozen=True)
class WallPerson:
    """Someone a Together item can be ticked for."""

    id: int
    name: str
    tone: str


@dataclass(frozen=True)
class WallSection:
    title: str
    items: tuple[WallItem, ...] = ()
    empty: str = ""  # said when there's nothing ("Nothing set for this evening")
    more: int = 0  # WL9c: how many more past the top few ("+2 more")
    folded: int = 0  # WL9c: ticked over FOLD_AFTER ago, folded into "✓ 3 done"
    sub: str = ""  # F65m: under its heading ("from Friday")
    kind: str = ""  # F70f: "chores" or "todos", where a held task of that kind can be dropped


@dataclass(frozen=True)
class WallColumn:
    key: str  # "m3", or "together"
    name: str
    initial: str
    tone: str  # the colour's class: "p0", "p1", ... or "family"
    summary: str
    sections: tuple[WallSection, ...]
    member_id: int | None = None
    focus: str = ""  # F60e: "Body double · 12 min left" while a session's going for them
    child: bool = False  # KS2: a School age child's column (`member_id` is hers)
    part: str = ""  # AR7: whose column it is, when a module brought it (`WallPart.name`)
    rest: str = ""  # BO4: a line at the foot when some of it isn't shown
    offer: WallOffer | None = None  # BO10: "Up for something?", while they rest


@dataclass(frozen=True)
class WallOffer:
    """BO10: "Up for something?" at the top of a resting person's column: the burnout
    module's card (`burnout_offers.Offer`, with its words), and the thing offered as a wall
    item, with no "since" or due date."""

    card: Any
    item: WallItem | None = None

    @property
    def done(self) -> bool:
        return bool(self.card.done)


@dataclass(frozen=True)
class TogetherStrip:
    """F77c: Together as a strip across the frame: its column (head, tone, sections for the
    drop targets), its first open items, and how many more."""

    column: WallColumn
    items: tuple[WallItem, ...]
    more: int

    @property
    def kinds(self) -> tuple[str, ...]:
        """The kinds a held task can be dropped as, for the strip's hidden drop lists."""
        return tuple(dict.fromkeys(s.kind for s in self.column.sections if s.kind))


def row_sizes(count: int) -> list[int]:
    """F77c: `count` columns in rows of up to ROW_MOST, balanced, the first rows the fuller:
    5 is 3 + 2, 6 is 3 + 3, 7 is 4 + 3."""
    if count <= 0:
        return []
    rows = -(-count // ROW_MOST)
    per = -(-count // rows)
    sizes = []
    while count > 0:
        sizes.append(min(per, count))
        count -= per
    return sizes


@dataclass(frozen=True)
class WallWeather:
    icon: str  # a data URI
    high: str  # "54°"
    low: str
    alert: str = ""  # an NWS alert in force ("Winter Storm Warning")


@dataclass(frozen=True)
class SmallList:
    name: str
    items: tuple[str, ...]
    more: int = 0
    # WL5b: what a tap opens: "groceries" (its List view), or "dishes" (each item its Dish
    # view, by `ids`), or "list" (F59e: a household list's List view, `ids` its one id)
    opens: str = ""
    ids: tuple[int, ...] = ()
    count: int = 0  # WL9b: everything on it, for the card's "2 items" / "4 ideas"
    tone: str = ""  # WL9b: the household's colour, on a card that opens something
    key: str = ""  # F69a: "groceries" or "list:<id>", as the family's choices name it
    pinned: bool = False  # F69a: pinned first
    rows: tuple[CardRow, ...] = ()  # F69b: the items on the card, up to CARD_ROWS
    left: int = 0  # F69b: how many are still to do

    @property
    def view(self) -> str:
        """What a tap on its head opens (F77d: the lists bar's buttons too)."""
        if self.opens == "groceries":
            return "/wall/view/list/groceries"
        if self.opens == "dishes":
            return "/wall/view/dishes"
        if self.opens == "list":
            return f"/wall/view/list/list/{self.ids[0] if self.ids else ''}"
        return ""

    @property
    def first_items(self) -> str:
        """F77d: the open items, for the lists bar's first button to show (ellipsed)."""
        return ", ".join(r.name for r in self.rows if not r.done)


@dataclass(frozen=True)
class WallNote:
    text: str
    why: str  # for the Note view
    key: str  # "task-12", "alert-Wind Advisory"
    task_id: int | None = None
    both: bool = False  # a chore either of you can do
    assignee: int | None = None
    later: bool = False  # FR4: Later tonight beside Got it


@dataclass(frozen=True)
class WallEvent:
    """One event as the wall shows it: its row ("m3", or "family"), its colour's class, and
    its title ("Busy", or their own words for it, for someone who keeps their calendar's
    details to themselves: `private`)."""

    row: str
    tone: str
    title: str
    start: datetime  # local
    end: datetime
    all_day: bool = False
    # WL5a: where it came from, for its view: whose reading, the calendar and the event
    member_id: int = 0
    calendar_id: str = ""
    event_id: str = ""
    place: str = ""  # "" unless its details are shown
    video: bool = False
    notes: str = ""  # WL7: its notes, "" unless its details are shown (the Event view only)
    private: bool = False  # its details aren't shown
    # F104a: the calendar's own record of it (its source, what it's a copy of). Its title is
    # there even when `private`: never for a page
    entry: Entry | None = field(default=None, repr=False, compare=False)

    @property
    def ref(self) -> str:
        """The Event view's query string."""
        from urllib.parse import urlencode

        return urlencode(
            {"day": self.start.date().isoformat(), "m": self.member_id,
             "c": self.calendar_id, "e": self.event_id}
        )  # fmt: skip


@dataclass(frozen=True)
class Block:
    title: str
    when: str  # "6:30-8:30 pm", with an en dash
    x: float  # % along the hours
    width: float
    lane: int  # stacked in its row: this lane of `lanes`
    lanes: int
    past: bool
    ref: str = ""  # WL5a: the Event view's query string


@dataclass(frozen=True)
class TimelineRow:
    key: str
    name: str
    tone: str
    blocks: tuple[Block, ...]


@dataclass(frozen=True)
class TrackBlock:
    """F77a: an event on Today's shared track, with whose it is: its row's key, name, initial
    ("" for Family, drawn as the house) and colour."""

    title: str
    when: str
    x: float
    width: float
    lane: int
    row: str
    name: str
    initial: str
    tone: str
    ref: str = ""

    @property
    def label(self) -> str:
        return f"{self.name}: {self.title}, {self.when}"


@dataclass(frozen=True)
class PlanBlock:
    """F78c: an event in the big household's planner: in a person's rail (a long stretch) or
    in the one shared column, with whose it is and its place side by side (`col` of `cols`,
    only where events overlap)."""

    title: str
    when: str
    x: float  # top, % down the day
    width: float  # height, % of the day
    col: int
    cols: int
    row: str
    name: str
    initial: str  # "" for Family, drawn as the house
    tone: str
    past: bool = False
    ref: str = ""

    @property
    def label(self) -> str:
        return f"{self.name}: {self.title}, {self.when}"


@dataclass(frozen=True)
class PlanRail:
    """F78c: one person's rail: their long stretches (work, school, a shift)."""

    key: str
    name: str
    initial: str
    tone: str
    blocks: tuple[PlanBlock, ...]


@dataclass(frozen=True)
class Tick:
    label: str
    x: float


@dataclass(frozen=True)
class Chip:
    title: str
    tone: str
    ref: str = ""  # F104b: the Event view's query string, for an all-day event's


@dataclass(frozen=True)
class AgendaItem:
    """WL12: one of today's timed events as the phone lists it."""

    when: str  # the block's "6:30-8:30 pm" (an en dash)
    title: str  # "Busy" for a private one, as on the timeline
    tone: str
    name: str  # whose row: "Erin", "Family"
    past: bool
    ref: str
    x: float  # % along the hours, for the order and the now line


@dataclass(frozen=True)
class TrackLine:
    """F77a (Michael, 4 Dec, from the mock-up): the rest of today on one track, from the top of
    the hour to the day's end (F85: to the last event's). Every row's events that haven't
    ended, in their row's colour; ones that overlap stacked in lanes, the track a line per
    lane."""

    start: datetime
    end: datetime
    ticks: tuple[Tick, ...]
    now: float
    blocks: tuple[TrackBlock, ...]
    lanes: int  # the most at once: the track is that many lines tall


@dataclass(frozen=True)
class TodayLine:
    """Today's timeline (WL3): the day card's rules laid sideways."""

    start: datetime
    end: datetime
    ticks: tuple[Tick, ...]
    rows: tuple[TimelineRow, ...]
    all_day: tuple[Chip, ...]
    now: float  # % along the hours, held inside them
    tomorrow: tuple[Chip, ...]
    # WL5a: today's, with a now line (a Day view's other days have none, nor NY5's hidden clock)
    live: bool = True
    track: TrackLine | None = None  # F77a: the home screen's; None for a Day view's line
    # F78c: with RAILS_FROM people or more, the planner's long stretches in rails and the rest
    # in one shared column; None below that (a column per person, as `rows`)
    rails: tuple[PlanRail, ...] | None = None
    shared: tuple[PlanBlock, ...] | None = None

    @property
    def agenda(self) -> tuple[AgendaItem, ...]:
        """WL12: today's timed events top to bottom, everyone's, for the phone's Today: the
        timeline's own blocks, so private ones are "Busy" there too."""
        items = [
            AgendaItem(b.when, b.title, row.tone, row.name, b.past, b.ref, b.x)
            for row in self.rows
            for b in row.blocks
        ]
        return tuple(sorted(items, key=lambda i: (i.x, i.name)))

    @property
    def now_after(self) -> int:
        """WL12: how many of `agenda` come before the now line (those already started)."""
        return sum(1 for i in self.agenda if i.x <= self.now or i.past)


@dataclass(frozen=True)
class WeekCalendar:
    """F55f (idea #239): a calendar with an event in the week ahead, as a chip a tap turns
    off there (`off`) and on again."""

    key: str  # its calendar id
    name: str  # "Erin's Work"
    tone: str
    off: bool = False


@dataclass(frozen=True)
class WeekDay:
    weekday: str  # "Fri"
    date: str  # "20"
    iso: str  # WL5a: for its Day view
    events: tuple[Chip, ...]
    more: int = 0


class WallSettings(HouseholdSettings):
    """WL6: when the wall goes quiet for the night. It wakes at the first morning routine.
    WL8: whether Themi's note mentions parcels due today (off for present season).
    WA4: the leave and kitchen alerts, and their sounds.
    F52b: light or dark, or as the frame is set, or dark from the evening routine.
    F65m: until when, after midnight, yesterday's leftovers stay as a last chance.
    F85: the hours Today's card shows, and whether it ends with the day's last event."""

    module: ClassVar[str] = "wall"
    row_heading: ClassVar[PageHeading | None] = HOUSE_HEADING  # the household's, not a day's

    def said(self) -> str:
        quiet = time_words(time.fromisoformat(self.bedtime))
        return f"Quiet from {quiet}, {self.look[:1].lower()}{self.look[1:]}"

    bedtime: str = setting("23:00", "The wall goes quiet for the night at", widget="time")
    deliveries: bool = setting(
        True,
        "Parcels due today in Themi's note",
        "Off for present season, when a parcel may be a surprise.",
    )
    # WA4: the big countdowns (Themi Wall Alerts Plan) and their trills
    leave_alerts: bool = Field(
        True,
        title="Countdown to out the door",
        description="A countdown to out the door when it's time to get ready for a drive.",
    )
    kitchen_alerts: bool = Field(
        True, title="Countdown to the cook timer", description="A countdown to the next cook timer."
    )
    parcel_alerts: bool = Field(  # PD4
        True,
        title="Tell the wall when a parcel is delivered",
        description=(
            "Themi at the front door when a parcel is delivered, with Got it and Not there."
        ),
    )
    alert_sounds: AlertSounds = Field(
        "On",
        title="Sounds with alerts",
        description="Themi's short trills when an alert comes and changes. Half as loud at night.",
    )
    look: Look = Field(
        "Follow the frame",
        title="Light or dark",
        description="Follow the frame uses the frame's own dark theme. Dark in the evening "
        "goes dark when the evening routine starts and light again at the first morning one.",
    )
    today_starts: TodayStarts = Field(
        "8 am",
        title="Today starts at",
        description="Until this time, Today on the wall starts here. After it, Today starts at "
        "the current hour. An earlier event still shows.",
    )
    today_stops: TodayStops = Field(
        "9 pm",
        title="Today stops at",
        description="Where Today on the wall ends, when it isn't fitted to the day's events. "
        "A later event still shows.",
    )
    today_fits: bool = Field(
        True,
        title="Fit Today to the day's events",
        description="Fit Today to the day's events: it ends with the last one, so there's no "
        "blank space after it. Off, it runs to the stop time.",
    )
    last_chance_until: LastChance = Field(
        "Off",
        title="Last chance, until",
        description="After midnight, yesterday's unfinished routine steps and chores stay on "
        "the wall until this hour, so they can still be ticked.",
    )
    app_dim: int = setting(  # AP7
        30,
        "The Themi app's screen at night",
        "While the wall is quiet for the night. A touch brings it back, and an alert does too.",
        choices={100: "as bright as by day", 30: "dimmer", 10: "dim", 1: "as dim as it goes"},
        ge=1,
        le=100,
    )
    # The buttons at the top; Settings has its own below, and a module's own is in its settings
    top_buttons: str = setting(
        "words",
        "Buttons at the top of the wall",
        "The Stories button has its own switch, in the settings for Stories.",
        choices={"words": "With words, when there's room", "icons": "Icons only"},
    )
    talk_button: bool = setting(
        True,
        "Talk to Themi at the top of the wall",
        "Its button also shows when Themi has a message for someone.",
    )
    focus_button: bool = setting(True, "Body double at the top of the wall")
    my_themi: bool = setting(  # AP5
        True,
        "Settings at the top of the wall",
        "Open your own Themi on the frame for a few minutes, once you say so on your phone.",
    )
    visit_minutes: int = setting(
        3,
        "Your own Themi on the wall closes",
        "After this long without a touch.",
        choices={2: "after 2 minutes", 3: "after 3 minutes", 5: "after 5 minutes"},
        ge=2,
        le=5,
    )
    skip_empty_lists: bool = Field(  # F69a
        True,
        title="Hide empty lists",
        description="A list with nothing on it has no card at the foot of the wall until "
        "something goes on it. Groceries always shows.",
    )

    @field_validator("bedtime")
    @classmethod
    def _bedtime(cls, value: str) -> str:
        try:
            hour, minute = (int(part) for part in value.strip().split(":")[:2])
            return f"{time(hour, minute):%H:%M}"
        except ValueError as exc:
            raise ValueError(f"'{value}' isn't a time like 23:00") from exc


@dataclass(frozen=True)
class NightView:
    """WL6: the dim screen from bedtime to the first morning routine."""

    low: str  # "49° tonight", or ""
    last_call: tuple[LastCall, ...] = ()  # F96

    def by_person(self) -> list[tuple[Member, list[WallItem]]]:
        """F105: the last call as its columns; no one with nothing left is there."""
        return [
            (calls[0].member, [c.item for c in calls])
            for calls in (list(g) for _, g in groupby(self.last_call, lambda c: c.member.id))
        ]


@dataclass(frozen=True)
class LastCall:
    """F96: an evening routine's step still open at bedtime, on the night screen."""

    item: WallItem
    member: Member


@dataclass(frozen=True)
class WallScreen:
    now: datetime  # local
    weekday: str  # "Thursday, November 19"
    time: str  # "7:42"
    meridiem: str  # "PM"
    weather: WallWeather | None
    note: WallNote | None
    columns: tuple[WallColumn, ...]
    smalls: tuple[SmallList, ...] = field(default=())
    today: TodayLine | None = None  # WL3: None when there's no calendar
    week: tuple[WeekDay, ...] = ()
    week_calendars: tuple[WeekCalendar, ...] = ()  # F55f: none with fewer than two
    people: tuple[WallPerson, ...] = ()  # WL4: "Who did it?"
    night: NightView | None = None  # WL6: None by day
    look: str = "light"  # F52b: "light", "dark" or "auto"
    focus: bool = False  # F60e: the body double is here, so the top bar offers it
    alerts: tuple[WallAlert, ...] = ()  # WA1: the big countdowns, at most two
    alert_volume: float = 1.0  # WA4: half at night
    app_dim: int = 100  # AP7: how bright the Themi app's screen is at night, of 100
    my_themi: bool = False  # AP5: the top bar offers Settings
    talk: bool = True  # and Talk to Themi
    top_icons: bool = False  # its buttons show only their icons
    buttons: tuple[WallButton, ...] = ()  # the ones modules bring
    parts: frozenset[str] = frozenset()  # the modules' parts on this wall, by name
    talk_new: int = 0  # CH3: how many of Themi's messages wait in Talk, for everyone together
    clock_hidden: bool = False  # NY5: a module's part asked for that; the weekday's there instead
    short_day: str = ""  # F73a (bug #317): "Thu 19 Nov", the phone's slim top
    # AR7: what modules bring (`themi.modules.wall`): the cards at the top of Together, and
    # the layers over the whole wall. A card or layer with nothing to show now is here too
    # (`shown` empty): its place on the page is what the next poll fills.
    cards: tuple[WallCard, ...] = ()
    layers: tuple[WallCard, ...] = ()

    @property
    def day_name(self) -> str:
        return f"{self.now:%A}"

    @property
    def day_date(self) -> str:
        return f"{self.now:%B} {self.now.day}"

    @property
    def people_count(self) -> int:
        return sum(1 for c in self.columns if c.member_id is not None)

    def has(self, name: str) -> bool:
        """SN2: whether that module's part is on this wall: for a file only it needs."""
        return name in self.parts

    @property
    def strip_cards(self) -> tuple[WallCard, ...]:
        """AR9b: the cards that have something to show, in a row of their own over Together's
        strip, which has no room for them."""
        if self.together_strip is None:
            return ()
        return tuple(card for card in self.together_cards if card.shown)

    @property
    def together_cards(self) -> tuple[WallCard, ...]:
        return tuple(card for card in self.cards if not card.under_note)

    @property
    def notices(self) -> tuple[WallCard, ...]:
        """The cards under Themi's note. One with nothing to show is here too: its place on
        the page is what the next poll fills."""
        return tuple(card for card in self.cards if card.under_note)

    @property
    def together_strip(self) -> TogetherStrip | None:
        """F77c: with STRIP_FROM people or more, Together leaves the columns for a strip."""
        if self.people_count < STRIP_FROM:
            return None
        together = next((c for c in self.columns if c.member_id is None), None)
        if together is None:
            return None
        open_items = [i for s in together.sections for i in s.items if not i.done]
        more = len(open_items) - STRIP_ITEMS + sum(s.more for s in together.sections)
        return TogetherStrip(together, tuple(open_items[:STRIP_ITEMS]), max(0, more))

    @property
    def column_rows(self) -> tuple[tuple[WallColumn, ...], ...]:
        """F77c: the columns as the portrait frame lays them: one row of everyone and Together
        up to STRIP_FROM - 1 people; from then, the people alone in rows of up to ROW_MOST."""
        if self.together_strip is None:
            return (self.columns,)
        people = [c for c in self.columns if c.member_id is not None]
        rows, at = [], 0
        for size in row_sizes(len(people)):
            rows.append(tuple(people[at : at + size]))
            at += size
        return tuple(rows)

    @property
    def lists_bar(self) -> bool:
        """F77d: with the people in two rows (portrait), the lists carousel is a one-line bar."""
        return len(self.column_rows) > 1

    @property
    def compact_heads(self) -> bool:
        """F77c: landscape keeps one row; from COMPACT_FROM people its heads are compact."""
        return self.people_count >= COMPACT_FROM


class WallView:
    def __init__(self, services: Services, *, own_phone: bool = False) -> None:
        """`own_phone`: it's drawn for a grown-up signed in on theirs, not for a frame."""
        self.services = services
        self.own_phone = own_phone
        self._places: list[Place] | None = None
        self._week: list[tuple[date, list[WallEvent]]] | None = None

    # ----- the whole screen -------------------------------------------------------------

    def screen(self, ask: str = "", asked: Mapping[str, Any] | None = None) -> WallScreen:
        """The whole screen; `ask`: the Together item whose "Who did it?" is showing;
        `asked`: what a tap asked of a module's card, by its name (the baby card's question,
        F91)."""
        now = self.now()
        layers, quiet = self.layers()
        settings = self.services.store.household(WallSettings)
        return WallScreen(
            now=now,
            weekday=f"{now:%A}, {now:%B} {now.day}",
            clock_hidden=self.clock_hidden(),
            short_day=f"{now:%a} {now.day} {now:%b}",
            time=region.clock(now, minutes=True, half=False),
            meridiem="" if region.current().hours24 else "AM" if now.hour < 12 else "PM",
            weather=self.weather(),
            note=self.note(),
            columns=self.columns(ask),
            smalls=self.smalls(),
            today=self.today_line(),
            week=self.week(),
            week_calendars=self.week_calendars(),
            people=tuple(WallPerson(m.id, m.name, self.tone_of(m)) for m in self.people()),
            night=self.night(),
            look=self.look(),
            focus=settings.focus_button and wall_focus.body_double(self.services) is not None,
            app_dim=settings.app_dim,
            my_themi=settings.my_themi,
            talk=settings.talk_button,
            top_icons=settings.top_buttons == "icons",
            buttons=self.buttons(),
            parts=frozenset(p.name for p in self.services.wall_parts),
            talk_new=sum(self.talk_new(m) for m in self.people()),
            alerts=() if quiet else self.alerts(),
            alert_volume=self.alert_volume(),
            cards=self.cards(asked or {}),
            layers=layers,
        )

    def talk_new(self, member: Member) -> int:
        """CH3: Themi's messages waiting for them in Talk. The count alone: the wall is shared."""
        chat = self.services.maybe(wall_talk.WallChat)
        return chat.unseen(member.id) if chat is not None else 0

    def clock_hidden(self) -> bool:
        """NY5: whether a module's part hides the wall's clock now. Never on a grown-up's own
        phone. The night screen has its own, which stays."""
        now = clock.now()
        return not self.own_phone and any(
            part.hides_clock is not None and part.hides_clock(now)
            for part in self.services.wall_parts
        )

    # ----- AR7: what modules bring ------------------------------------------------------

    def cards(self, asked: Mapping[str, Any]) -> tuple[WallCard, ...]:
        parts = sorted(self.services.wall_parts, key=lambda p: p.order)
        return tuple(
            WallCard(
                p.name, p.template, p.card(asked.get(p.name)), p.at_night, p.on_phone, p.under_note
            )
            for p in parts
            if p.card is not None
        )

    def buttons(self) -> tuple[WallButton, ...]:
        parts = sorted(self.services.wall_parts, key=lambda p: p.order)
        found = (p.button() for p in parts if p.button is not None)
        return tuple(b for b in found if b is not None)

    def layers(self) -> tuple[tuple[WallCard, ...], bool]:
        """The layers, and whether one that's showing holds the alerts (the away screen)."""
        now = clock.now()
        found, quiet = [], False
        for part in self.services.wall_parts:
            if part.layer is None:
                continue
            layer = part.layer(now)
            found.append(WallCard(part.name, part.template, layer.shown if layer else None))
            quiet = quiet or (layer is not None and not layer.alerts)
        return tuple(found), quiet

    # ----- WA1: the alerts -------------------------------------------------------------

    def alerts(self) -> tuple[WallAlert, ...]:
        """The big countdowns (Themi Wall Alerts Plan): leaving from K4's heads-ups, and (WA3)
        the kitchen's timers; at most two, less what's been tapped away."""
        now, tz = clock.now(), self.tz()
        settings = self.services.store.household(WallSettings)
        found: list[WallAlert] = []
        travel = self.services.maybe(keys.travel) if settings.leave_alerts else None
        people = {m.id: m for m in self.people()}
        for leaving in travel.leavings(now) if travel is not None else []:
            whose = [people[i] for i in leaving.member_ids if i in people]
            tone = self.tone_of(whose[0]) if len(whose) == 1 else self.together_tone()
            calendar = ""
            if leaving.calendar_id:  # F70c (bug #306): the calendar's colour, and its name
                calendar, tone = self.calendar_look(
                    leaving.calendar_id, whose[0] if whose else None
                )
            alert = leave_alert(leaving, now, tz, tone, calendar)
            if alert is not None:
                found.append(alert)
        if settings.kitchen_alerts:
            found += self.kitchen(now, tz)
        found += self.parcel_alerts(now, tz, settings)
        for part in self.services.wall_parts:  # AR7: the fridge's door, her reminders
            if part.alerts is not None:
                found += part.alerts(self)
        kept = AlertAnswers(self.services.store.db).apply(found)
        return tuple(heard(a, settings.alert_sounds) for a in ranked(kept))

    def kitchen(self, now: datetime, tz: ZoneInfo) -> list[WallAlert]:
        """WA3: the cook timers; F73b (idea #316): and the oven's own, set on the range, in
        the together colour (nobody set it through Themi)."""
        rows = self.kitchen_rows()
        if not rows:
            return []
        tones = {m.id: self.tone_of(m) for m in self.people()}
        return kitchen_alerts(rows, now, tz, tones)

    def kitchen_mark(self) -> str:
        """F84: changes when a kitchen timer comes, goes, moves or goes off."""
        if not self.services.store.household(WallSettings).kitchen_alerts:
            return ""
        return " ".join(
            f"{r.get('source', 'cook')}-{r['id']}-{r['ends_at']}-{bool(r['fired_at'])}"
            for r in self.kitchen_rows()
        )

    def kitchen_rows(self) -> list[dict[str, Any]]:
        rows = [
            row
            for part in self.services.wall_parts
            if part.timers is not None
            for row in part.timers(self)
        ]
        return sorted(rows, key=lambda r: (r["ends_at"], r["id"]))

    def parcel_alerts(self, now: datetime, tz: ZoneInfo, settings: WallSettings) -> list[WallAlert]:
        """PD4: the doorstep alert. A parcel shows from its delivery until a tap or bedtime;
        one delivered after bedtime shows at the next wake, without a sound."""
        deliveries = self.services.maybe(keys.deliveries)
        if deliveries is None or not settings.parcel_alerts or self.is_night():
            return []
        local = now.astimezone(tz)
        bed = datetime.combine(local.date(), self.bedtime(), tz)
        since = bed if bed <= now else bed - timedelta(days=1)  # the last bedtime
        wake = datetime.combine(local.date(), self.morning(), tz)
        looking = [
            p
            for p in deliveries.for_wall(deliveries.parcels())  # SN5
            if p.missing_at is not None and now - p.missing_at < LOOKING
        ]
        told = {m.id: m.name for m in self.people()}
        woke = wake if wake <= now else wake - timedelta(days=1)  # FD2: the last wake
        food_looking = [
            p
            for p in deliveries.parcels(kind=FOOD_KIND)
            if p.missing_at is not None and now - p.missing_at < LOOKING
        ]
        return [
            *food_alerts(deliveries.food_at_the_door(woke, now), food_looking, now, tz, told=told),
            *parcel_alerts(
                deliveries.for_wall(deliveries.at_the_door(since, now)),
                looking,
                now,
                tz,
                wake=wake,
                told=told,
            ),
        ]

    def alert_volume(self) -> float:
        """WA4: the trills at half volume at night."""
        return 0.5 if self.is_night() else 1.0

    # ----- WL6: the night -------------------------------------------------------------

    def bedtime(self) -> time:
        hour, minute = self.services.store.household(WallSettings).bedtime.split(":")
        return time(int(hour), int(minute))

    def morning(self) -> time:
        """When the wall wakes: the first morning routine anyone has (8 am by default)."""
        routines = self.services.maybe(keys.routines)
        starts = [r.starts for m in self.people() for r in (routines.of(m) if routines else [])]
        return min(starts, default=time(DAY_STARTS))

    def is_night(self) -> bool:
        at, bed, wake = self.now().time(), self.bedtime(), self.morning()
        if bed > wake:  # 11 pm to 8 am, across midnight
            return at >= bed or at < wake
        return bed <= at < wake  # a bedtime after midnight

    # ----- F52b: the look ---------------------------------------------------------------

    def evening(self) -> time:
        """When the evening routine starts: the earliest anyone's is (5 pm by default)."""
        routines = self.services.maybe(keys.routines)
        starts = [
            r.starts
            for m in self.people()
            for r in (routines.of(m) if routines else [])
            if "evening" in r.name.lower()
        ]
        return min(starts, default=EVENING_STARTS)

    def look(self) -> str:
        chosen = self.services.store.household(WallSettings).look
        if chosen == "Light":
            return "light"
        if chosen == "Dark":
            return "dark"
        if chosen == "Dark in the evening":
            at = self.now().time()
            dark = self.is_night() or at >= self.evening() or at < self.morning()
            return "dark" if dark else "light"
        return "auto"

    def night(self) -> NightView | None:
        if not self.is_night():
            return None
        weather = self.weather()
        return NightView(f"{weather.low} tonight" if weather else "", self.last_call())

    def last_call(self) -> tuple[LastCall, ...]:
        """F96 (Michael): the evening routines' steps still open once the wall goes quiet for
        the night, all of them (F105), person by person; a tick is for that evening.
        Until midnight, or with the last chance on (F65m) until its hour. One ticked here
        stays a few minutes, so a slip can be undone. Someone resting has their short version
        (BO6b, F110), as on their column: a medicine step stays."""
        routines, day = self.services.maybe(keys.routines), self._last_call_day()
        if routines is None or day is None or not self.is_night():
            return ()
        since = max(self._night_began(), self.now() - LAST_CALL_TICKED)
        found: list[LastCall] = []
        for member in self.people():
            evenings = [r for r in routines.of(member) if _is_evening(r)]
            for step in (s for r in evenings for s in routines.today_items(r, day)):
                at = routines.ticked_at(step, day)
                if at is None or at >= since:
                    key = f"step-{step.id}-{day.isoformat()}"
                    found.append(LastCall(WallItem(key, step.title, done=at is not None), member))
        return tuple(found)

    def _last_call_day(self) -> date | None:
        """The evening the night screen's steps are from: today's until midnight, then
        yesterday's while the last chance holds it."""
        now = self.now()
        return self.last_chance_day() if now.time() < self.morning() else now.date()

    def _night_began(self) -> datetime:
        now, bed = self.now(), self.bedtime()
        began = datetime.combine(now.date(), bed, now.tzinfo)
        return began if began <= now else began - timedelta(days=1)

    def tz(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def now(self) -> datetime:
        return clock.now().astimezone(self.tz())

    def places(self) -> list[Place]:
        """F53: the columns in the wall's order, each with its colour (as chosen on Wall
        frames, else the defaults)."""
        if self._places is None:
            members = self.services.store.list_members()
            self._places = WallColumns(self.services.store.db).layout(members)
        return self._places

    def people(self) -> list[Member]:
        """The household, in the wall's order (F53)."""
        return [p.member for p in self.places() if p.member is not None]

    def together_tone(self) -> str:
        return next((p.tone for p in self.places() if p.member is None), TOGETHER_TONE)

    def timeline_rows(self) -> list[tuple[str, str, str]]:
        """The timeline's rows: each person in the wall's order, then Family."""
        rows = [(key_of(m), m.name, self.tone_of(m)) for m in self.people()]
        return [*rows, ("family", at_home(self.services.store, "Family"), self.together_tone())]

    # ----- F59c (idea #255): each person's day, and their chart's limit -------------------

    def day_of(self, member: Member) -> date:
        """The day it is for this person: still the day before until their rollover (F34j)."""
        return member_day(member, self.now(), self.tz())

    def household_day(self) -> date:
        """The household's day: the latest rollover among the people on the wall, so nothing
        of the day closes before everyone's day has ended."""
        return household_day(self.people(), self.now(), self.tz())  # F65l: as the chores do

    def since(self, member: Member | None) -> datetime:
        """When the day began for this person, or (None) for the household."""
        if member is None:
            day = self.household_day()
            hour = latest_rollover(self.people())
            return datetime(day.year, day.month, day.day, hour, tzinfo=self.tz())
        return member_day_start(member, self.day_of(member), self.tz())

    def order(self, member: Member) -> dict[int, int]:
        """F64i (idea #274): their own order, dragged on their page: task id -> rank."""
        rows = self.services.store.db.query(
            "SELECT task_id, rank FROM wall_task_order WHERE member_id = ?", (member.id,)
        )
        return {int(r["task_id"]): int(r["rank"]) for r in rows}

    def ordered(self, tasks: Iterable[Task], member: Member, today: date) -> list[Task]:
        """F64i: the ones they've put in order first, in that order; then the wall's own."""
        mine = self.order(member)
        return sorted(
            tasks,
            key=lambda t: (0, mine[t.id], *task_rank(t, today)) if t.id in mine
            else (1, 0, *task_rank(t, today)),
        )  # fmt: skip

    def set_order(self, member: Member, task_ids: list[int]) -> None:
        """F64i: these tasks, in this order, ahead of the rest."""
        db = self.services.store.db
        for rank, task_id in enumerate(task_ids):
            db.execute(
                "DELETE FROM wall_task_order WHERE member_id = ? AND task_id = ?",
                (member.id, task_id),
            )
            db.execute(
                "INSERT INTO wall_task_order (member_id, task_id, rank) VALUES (?, ?, ?)",
                (member.id, task_id, rank),
            )

    def family_order(self) -> dict[int, int]:
        """F65j (bug #275): the family's order for the shared list: task id -> rank."""
        rows = self.services.store.db.query("SELECT task_id, rank FROM wall_family_order")
        return {int(r["task_id"]): int(r["rank"]) for r in rows}

    def family_ordered(self, tasks: Iterable[Task], today: date) -> list[Task]:
        """F65j: the shared ones dragged into order first, in that order; then the wall's."""
        ours = self.family_order()
        return sorted(
            tasks,
            key=lambda t: (0, ours[t.id], *task_rank(t, today)) if t.id in ours
            else (1, 0, *task_rank(t, today)),
        )  # fmt: skip

    def set_family_order(self, task_ids: list[int]) -> None:
        """F65j: these shared tasks, in this order, ahead of the rest."""
        db = self.services.store.db
        for rank, task_id in enumerate(task_ids):
            db.execute(
                "INSERT OR REPLACE INTO wall_family_order (task_id, rank) VALUES (?, ?)",
                (task_id, rank),
            )

    def to_family_end(self, task_id: int) -> None:
        """F65j: a task just put on the shared list goes after the ones in order."""
        db = self.services.store.db
        last = db.scalar("SELECT MAX(rank) FROM wall_family_order")
        db.execute(
            "INSERT OR REPLACE INTO wall_family_order (task_id, rank) VALUES (?, ?)",
            (task_id, (last if last is not None else -1) + 1),
        )

    def held(self, task: Task, member: Member) -> bool:
        """A chore waiting its turn on this person's chart (their limit, C2d): not on the
        wall, as it isn't on the chart. An important one always shows."""
        queue = self.services.maybe(keys.chart_queue)
        return queue is not None and task.importance != "high" and queue.held(task, member)

    def tone_of(self, member: Member) -> str:
        """F53: the colour class a person is drawn in."""
        return next((p.tone for p in self.places() if p.member and p.member.id == member.id), "p0")

    # ----- BO4: someone resting ---------------------------------------------------------

    def resting(self) -> set[int]:
        """Who's in burnout mode: less is shown of theirs, and the wall never says why."""
        burnout = self.services.maybe(keys.burnout)
        return burnout.resting() if burnout is not None else set()

    def less_shown(self) -> set[int]:
        burnout = self.services.maybe(keys.burnout)
        return burnout.less_shown() if burnout is not None else set()

    def _kept_shared(self, task: Task, today: date) -> bool:
        """Whether Together still shows this while someone's resting: today's, or what
        can't slip."""
        burnout = self.services.maybe(keys.burnout)
        return burnout is None or task.due_on == today or burnout.sorter.cant_slip(task)

    # ----- the columns ------------------------------------------------------------------

    def columns(self, ask: str = "") -> tuple[WallColumn, ...]:
        people = self.people()
        tasks = self.open_tasks(people)
        late = self.last_chance_day()
        columns = []
        for place in self.places():
            if (member := place.member) is not None:
                done = self.done_tasks(people, self.since(member))
                column = self._person(member, place.tone, tasks, done, self.day_of(member))
                columns.append(self._with_last_chance(column, member, late))
                continue
            done = self.done_tasks(people, self.since(None))
            together = self._together(
                tasks, done, self.household_day(), {m.id: m.name for m in people}
            )
            together = self._with_last_chance(together, None, late)
            together = self._with_helped(together)  # KL4
            if ask:
                together = _asking(together, ask)
            columns.append(replace(together, tone=place.tone))
        for part in self.services.wall_parts:  # AR7: a school age child's
            if part.columns is not None:
                columns += [replace(c, part=part.name) for c in part.columns(self)]
        return tuple(columns)

    def _with_helped(self, together: WallColumn) -> WallColumn:
        """KL4: who helped with a done Together chore, as the modules say."""
        for part in self.services.wall_parts:
            if part.helped is not None:
                together = _helped(together, part.helped)
        return together

    # ----- F65m: the last chance ----------------------------------------------------------

    def last_chance_day(self) -> date | None:
        """Yesterday, from midnight until the wall's last-chance hour; None otherwise."""
        chosen = self.services.store.household(WallSettings).last_chance_until
        hour = 0 if chosen == "Off" else int(chosen.split()[0])
        now = self.now()
        return now.date() - timedelta(days=1) if now.hour < hour else None

    def _with_last_chance(
        self, column: WallColumn, member: Member | None, day: date | None
    ) -> WallColumn:
        """The column with yesterday's leftovers first, as a "Last chance" strip: the steps
        left of yesterday's evening routines (F106), and the chores whose round ended
        yesterday undone (for someone whose day has rolled over; until then they're still
        their Chores). Someone resting has only their routine's short version (F110)."""
        resting = self.resting()
        if day is None:
            return column
        theirs_held = member is not None and member.id in resting
        showing = {i.key for s in column.sections for i in s.items}
        items: list[WallItem] = []
        routines = self.services.maybe(keys.routines)
        if member is not None and routines is not None:
            items += [
                WallItem(f"step-{i.id}-{day.isoformat()}", i.title, emoji=self.step_emoji(i.title))
                for routine in _last_routines(routines, member)
                for i in routines.today_items(routine, day)
                if not routines.ticked(i, day)
            ]
        board = self.services.maybe(keys.taskboard)
        rolled = (self.day_of(member) if member is not None else self.household_day()) > day
        if board is not None and rolled and not theirs_held:
            items += [
                WallItem(f"late-{t.id}-{day.isoformat()}", t.title, emoji=self.emoji_of(t))
                for t in board.missed_on(day)
                if not t.off_displays
                and not (resting and not self._kept_shared(t, self.household_day()))
                and (
                    is_for_both(t)
                    if member is None
                    else t.assignee == member.id and not is_for_both(t)
                )
            ]
        items = [i for i in items if i.key not in showing]
        if not items:
            return column
        strip = WallSection(LAST_CHANCE, tuple(items), sub=f"from {day:%A}")
        return replace(column, sections=(strip, *column.sections))

    def find(self, key: str) -> tuple[WallColumn, WallItem] | None:
        """WL4: an item showing on the wall now, and its column. Only what's shown can be
        tapped."""
        for column in self.columns():
            for section in column.sections:
                for item in section.items:
                    if item.key == key:
                        return column, item
        return None

    def done_tasks(
        self, people: list[Member], start: datetime | None = None
    ) -> list[tuple[Task, int | None, datetime]]:
        """Tasks (or a chore's round) done today, each once, with who did it and when: they
        stay on the wall, ticked, until FOLD_AFTER and then folded, until the day ends.
        `start`: when the day began (F59c: a person's rollover); the household's if None."""
        board = self.services.maybe(keys.taskboard)
        if board is None:
            return []
        now = self.now()
        start = start or self.since(None)
        seen: dict[int, tuple[Task, int | None, datetime]] = {}
        for member in people:
            for done in board.done_between(member, start, now + timedelta(seconds=1)):
                if not done.task.off_displays:
                    seen.setdefault(done.task.id, (done.task, done.by, done.at))
        return list(seen.values())

    def open_tasks(self, people: list[Member]) -> list[Task]:
        board = self.services.maybe(keys.taskboard)
        if board is None:
            return []
        seen: dict[int, Task] = {}
        for member in people:
            for task in board.open_for(member):
                if task.status == "open" and not task.off_displays:
                    seen.setdefault(task.id, task)
        return list(seen.values())

    def _person(
        self,
        member: Member,
        tone: str,
        tasks: list[Task],
        done: list[tuple[Task, int | None, datetime]],
        today: date,
    ) -> WallColumn:
        burnout = self.services.maybe(keys.burnout)
        resting = burnout is not None and member.id in burnout.resting()
        less = burnout is not None and member.id in burnout.less_shown()  # BO7: or easing back
        every = len(tasks)
        if burnout is not None and less:
            still = burnout.still_shown(member)
            tasks = [t for t in tasks if t.id in still or t.assignee != member.id or is_for_both(t)]
        left_out = len(tasks) < every
        sections: list[WallSection] = []
        short = burnout is not None and member.id in burnout.short_routines()
        routine_section = self.short_routine(member) if short else self._routine(member)
        if routine_section is not None:
            sections.append(routine_section)
        mine = [t for t in tasks if t.assignee == member.id and not is_for_both(t)]
        chores = self.ordered(  # F64i: in their own order, where they've set one
            (
                t
                for t in mine
                if t.repeats
                and t.due_on is not None
                and t.due_on <= today
                and not self.held(t, member)
            ),
            member,
            today,
        )
        todos = self.ordered((t for t in mine if not t.repeats), member, today)
        shown = {t.id for t in chores} | {t.id for t in todos[:TODOS_SHOWN]}
        offer = self.offer(member) if resting else None
        if offer is not None and offer.done:  # BO10: it's on the card
            shown.add(offer.card.task.id)
        finished = [
            (t, at)
            for t, _, at in done
            if t.assignee == member.id and not is_for_both(t) and t.id not in shown
        ]
        recent, folded = self._fold(finished)
        sections.append(
            WallSection(
                "Chores",
                tuple(self.task_item(t, today) for t in chores)
                + tuple(done_item(t, emoji=self.emoji_of(t)) for t in recent if t.repeats),
                folded=sum(1 for t in folded if t.repeats),
                kind="chores",
            )
        )
        sections.append(
            WallSection(
                "To-do",
                tuple(self.task_item(t, today) for t in todos[:TODOS_SHOWN])
                + (self.moved_items(member) if not resting else ())
                + tuple(done_item(t, emoji=self.emoji_of(t)) for t in recent if not t.repeats),
                empty="Nothing on the list" if not resting else "",
                more=max(0, len(todos) - TODOS_SHOWN),
                folded=sum(1 for t in folded if not t.repeats),
                kind="todos",
            )
        )
        count = self.done_today(member) if not resting else 0
        return WallColumn(
            key=f"m{member.id}",
            name=member.name,
            initial=member.name[:1].upper(),
            tone=tone,
            summary=f"{count} done {self.today_word()}" if count else self.part_word(),
            # F70f: an empty Chores stays, drawn only as a place to drop a held chore
            sections=tuple(s for s in sections if s.items or s.empty or s.folded or s.kind),
            member_id=member.id,
            focus=wall_focus.chip(self.services, member),
            rest=REST_KEPT if resting or left_out else "",
            offer=offer,
        )

    def offer(self, member: Member) -> WallOffer | None:
        """BO10: the card for someone resting, None with nothing to offer or no module."""
        burnout = self.services.maybe(keys.burnout)
        card = burnout.offers.card(member) if burnout is not None else None
        if card is None:
            return None
        task = card.task
        item = (
            WallItem(
                f"task-{task.id}", task.title, card.short, done=card.done, emoji=self.emoji_of(task)
            )
            if task is not None
            else None
        )
        return WallOffer(card, item)

    def _fold(self, finished: list[tuple[Task, datetime]]) -> tuple[list[Task], list[Task]]:
        """WL9c: what was ticked in the last FOLD_AFTER (shown, struck through), and what
        folds into its section's count."""
        now = self.now()
        recent = [t for t, at in finished if now - at < FOLD_AFTER]
        return recent, [t for t, at in finished if now - at >= FOLD_AFTER]

    def _together(
        self,
        tasks: list[Task],
        done: list[tuple[Task, int | None, datetime]],
        today: date,
        names: dict[int, str],
    ) -> WallColumn:
        shared = [t for t in tasks if is_for_both(t)]
        resting = bool(self.resting())
        both = [t for t in shared if not resting or self._kept_shared(t, today)]
        less = any(t.due_on is None or t.due_on <= today for t in shared if t not in both)
        either = self.family_ordered(  # F65j: the family's own order first
            (t for t in both if t.repeats and t.due_on is not None and t.due_on <= today), today
        )
        family = self.family_ordered((t for t in both if not t.repeats), today)
        shown = {t.id for t in either} | {t.id for t in family[:FAMILY_TODOS_SHOWN]}
        ours = [(t, at) for t, _, at in done if is_for_both(t) and t.id not in shown]
        recent, folded = self._fold(ours)
        who = {t.id: by for t, by, _ in done}
        finished = [
            (
                t,
                done_item(
                    t,
                    f"{names[by]} did it" if (by := who[t.id]) in names else "",
                    emoji=self.emoji_of(t),
                ),
            )
            for t in recent
        ]
        return WallColumn(
            key=TOGETHER,
            name="Together",
            initial="",
            tone="family",
            summary=self.part_word(),
            sections=(
                WallSection(
                    together(self.services.store).heading,
                    tuple(self.task_item(t, today) for t in either)
                    + tuple(item for t, item in finished if t.repeats),
                    folded=sum(1 for t in folded if t.repeats),
                    kind="chores",
                ),
                WallSection(
                    at_home(self.services.store, "Family to-do"),
                    tuple(self.task_item(t, today) for t in family[:FAMILY_TODOS_SHOWN])
                    + self.moved_items(None)
                    + tuple(item for t, item in finished if not t.repeats),
                    empty="Nothing on the list" if not less else "",
                    more=max(0, len(family) - FAMILY_TODOS_SHOWN),
                    folded=sum(1 for t in folded if not t.repeats),
                    kind="todos",
                ),
            ),
            rest=REST_KEPT if less else "",
        )

    def moved_items(self, member: Member | None) -> tuple[WallItem, ...]:
        """F103e (bug #361): in the place of a task just moved to a later routine, where it
        went, for an hour: theirs, or the family's (None)."""
        routines = self.services.maybe(keys.wall_routines)
        if routines is None:
            return ()
        return tuple(
            WallItem(
                f"moved-{m.task.id}",
                m.task.title,
                _moved_to(m, m.task.assignee),
                tappable=False,
                emoji=self.emoji_of(m.task),
                undo=str(m.task.id),
            )
            for m in routines.moved_lately()
            if (
                is_for_both(m.task)
                if member is None
                else m.task.assignee == member.id and not is_for_both(m.task)
            )
        )

    def day_mark(self) -> str:
        """F103e: changes when a task or a routine does, so an open wall can ask for it every
        few seconds and draw itself again only then."""
        kept = (self.services.maybe(keys.taskboard), self.services.maybe(keys.routines))
        rests = "".join(f"-r{i}" for i in sorted(self.less_shown()))  # BO4: drawn again then too
        return "-".join(k.mark() for k in kept if k is not None) + rests

    def task_item(self, task: Task, today: date) -> WallItem:
        burnout = self.services.maybe(keys.burnout)
        short = burnout.short_for(task) if burnout is not None else ""  # BO6b
        board = self.services.maybe(keys.taskboard)
        few = board.few(task) if board is not None else ""  # HH6: whose, of some of the house
        return WallItem(
            f"task-{task.id}",
            task.title,
            " · ".join(p for p in (few, short or since(task.due_on, today)) if p),
            emoji=self.emoji_of(task),
        )

    def emoji_of(self, task: Task) -> str:
        """F55d (idea #245): a family-chosen icon's emoji, else the title's fit or the one
        picked for it (F98), as the tasks picture (F43b), or none."""
        board = self.services.maybe(keys.taskboard)
        icon = board.icon_of(task) if board is not None else ""
        return emoji_for(self.services, task.title, icon)

    def step_emoji(self, title: str) -> str:
        """F55d: a routine step's emoji, from its title only (F43b: the wall keeps an icon
        per routine, not per step)."""
        return emoji_for(self.services, title)

    def done_today(self, member: Member) -> int:
        board = self.services.maybe(keys.taskboard)
        routines = self.services.maybe(keys.routines)
        now = self.now()
        start = self.since(member)  # F59c: from their rollover
        count = len(board.done_between(member, start, now + timedelta(seconds=1))) if board else 0
        if routines is not None:
            day = routines.today(member)
            count += sum(
                1
                for routine in routines.of(member)
                for item in routines.today_items(routine, day)
                if routines.ticked(item, day)
            )
        return count

    # ----- routines ---------------------------------------------------------------------

    def _routine(self, member: Member) -> WallSection | None:
        routines = self.services.maybe(keys.routines)
        if routines is None:
            return None
        day = routines.today(member)
        routine = current_routine(routines, member, self.now())
        heading = f"{routine.name} routine" if routine is not None else ""
        if routine is None:
            # F55c (bug #244): the one that ended last today stays while a step is open,
            # until the next starts (or the night view takes over).
            routine = last_routine(routines, member, self.now())
            if routine is None or all(
                routines.ticked(item, day) for item in routines.today_items(routine, day)
            ):
                return None
            heading = f"{routine.name} routine, still open"
        items = tuple(
            WallItem(
                f"step-{item.id}-{day.isoformat()}",
                item.title,
                done=routines.ticked(item, day),
                emoji=self.step_emoji(item.title),
            )
            for item in routines.today_items(routine, day)
        )
        part = routine.name.lower()
        return WallSection(heading, items, empty=f"Nothing set for this {part}")

    def short_routine(self, member: Member) -> WallSection | None:
        """BO6b: while they rest, the steps kept of the routine going on now, if any. F114g:
        the one that ended last stays while a step of it is open, as in `_routine`."""
        routines = self.services.maybe(keys.routines)
        if routines is None:
            return None
        now = self.now()
        routine = current_routine(routines, member, now) or last_routine(routines, member, now)
        section = self._routine(member)
        if routine is None or section is None or not section.items:
            return None
        return replace(section, title=SHORT_VERSION.format(part=routine.name))

    def part_word(self) -> str:
        hour = self.now().hour
        return "This morning" if hour < 12 else "This afternoon" if hour < 17 else "This evening"

    def today_word(self) -> str:
        return "tonight" if self.now().hour >= 17 else "today"

    # ----- the top: weather and the note --------------------------------------------------

    def weather(self) -> WallWeather | None:
        from themi.drawing.svg import icon
        from themi.standard.day_card import CardHour, day_icon, degrees

        weather = self.services.maybe(keys.weather)
        forecast = weather.latest() if weather is not None else None
        if weather is None or forecast is None:
            return None
        now = self.now()
        today = forecast.day(now.date())
        if today is None:
            return None
        hours = [
            CardHour(h.at, h.temp, h.chance, h.code)
            for h in forecast.hours
            if h.at.astimezone(now.tzinfo).date() == now.date()
        ]
        start = now.replace(hour=7, minute=0, second=0, microsecond=0)
        units = weather.settings.units
        alerts = [a for a in weather.latest_alerts() if a.starts <= now and _in_force(a, now)]
        return WallWeather(
            icon=icon(day_icon(hours, start, start.replace(hour=21))),
            high=degrees(today.high, units),
            low=degrees(today.low, units),
            alert=alerts[0].event if alerts else "",
        )

    def note(self) -> WallNote | None:
        """At most one line, worded as an offer (the plan's "Themi's note"): a weather alert
        first, then a parcel that came today (WL8), then a chore still open from before
        today, one either of you can do first, then a parcel due today. One put off from the
        wall ("Later tonight", "Got it") waits until then (WL5b)."""
        weather = self.services.maybe(keys.weather)
        now = self.now()
        quiet = self._quiet()
        if weather is not None:
            for alert in weather.latest_alerts():
                key = f"alert-{alert.event}"
                if alert.starts <= now and _in_force(alert, now) and key not in quiet:
                    until = (
                        f" until {clock_words(alert.ends.astimezone(now.tzinfo))}"
                        if alert.ends
                        else ""
                    )
                    return WallNote(
                        f"{alert.event}{until}. Worth a look before heading out.",
                        "The National Weather Service has it in force here now.",
                        key,
                    )
        today = now.date()
        trouble, food, came, moved, due = self._deliveries(today, quiet)
        for parcel_note in (trouble, food, came, moved):  # PT6a: a problem first, after weather
            if parcel_note is not None:
                return parcel_note
        fridge = self._fridge_note(self.household_day(), quiet)  # FR4
        if fridge is not None:
            return fridge
        chore = self._chore_note(self.household_day(), quiet)  # F59c
        return chore if chore is not None else due

    def _fridge_note(self, today: date, quiet: set[str]) -> WallNote | None:
        """FR4: the household's own fridge item best or ready today, after parcels and
        before chores. Keyed by item and day, so Got it and Later quiet just that."""
        leftovers = self.services.maybe(keys.leftovers)
        if leftovers is None:
            return None
        for item, due in leftovers.wall_items(today):
            key = f"fridge-{item.id}-{today.isoformat()}"
            if key in quiet:
                continue
            where = leftovers.where(item)
            place = "" if where == "the fridge" else f" ({where.removeprefix('the ')})"
            if due == "best":
                text = f"The {item.what}{place} is best used today."
                why = "It was noted in the fridge list as best by today."
            else:
                text = f"The {item.what}{place} is ready today."
                why = "It was noted in the fridge list as ready today."
            if plural_verb(item.what) == "are":
                text = text.replace(" is ", " are ", 1)
            return WallNote(text, why, key, later=True)
        return None

    def _deliveries(self, today: date, quiet: set[str]) -> tuple[WallNote | None, ...]:
        """WL8, PT6a: notes for parcels: one with a problem, a food order on its way (FD3),
        those that came today, one moved to a later day, and those still due today. Only the
        shop's name: the wall is shared, and a parcel can be a present. One parcel gets its
        own words (a window, a signature, when and where it came); several get one line."""
        deliveries = self.services.maybe(keys.deliveries)
        if deliveries is None or not self.services.store.household(WallSettings).deliveries:
            return None, None, None, None, None
        tz = deliveries.tz()
        news = deliveries.for_wall(deliveries.news(today))  # PT2: a line per parcel; SN5

        def note(text: str, why: str, key: str) -> WallNote | None:
            return None if key in quiet else WallNote(text, why, key)

        def named(parcels: list[Parcel]) -> str:
            return ",".join(p.shop or str(p.id) for p in parcels)

        def key_of(p: Parcel) -> str:
            return f"parcel-{p.id}-{p.status}-{p.expected_day}-{p.window_start}-{p.problem}"

        missing = [  # PD5: Not there on the doorstep alert, for three days
            p
            for p in deliveries.for_wall(deliveries.parcels())
            if p.missing_at is not None
            and p.collected_at is None
            and clock.now() - p.missing_at < MISSING_SHOWN
        ]
        for p in missing:
            if n := note(
                parcel_words.missing(p),
                "Someone tapped Not there on the wall.",
                f"parcel-{p.id}-missing",
            ):
                return n, None, None, None, None
        troubles = [p for p in news if p.status == "problem"]
        trouble = next(
            (
                n
                for p in troubles
                if (n := note(parcel_words.problem(p, today), parcel_words.why(p, "so"), key_of(p)))
            ),
            None,
        )
        on_today = [p for p in news if p.expected_day == today]
        came_list = [  # PD4: one already found or missing says nothing more here
            p
            for p in on_today
            if p.status == "delivered" and p.collected_at is None and p.missing_at is None
        ]
        due_list = [p for p in on_today if p.status in ("on_the_way", "out_for_delivery")]
        moved = next(
            (
                n
                for p in news
                if p.moved_from == today
                and p.expected_day is not None
                and p.expected_day > today
                and p.status != "problem"
                and (n := note(parcel_words.moved(p, today), parcel_words.why(p, "so"), key_of(p)))
            ),
            None,
        )
        came = due = None
        if len(came_list) == 1:
            [p] = came_list
            came = note(
                parcel_words.came(p, tz),
                parcel_words.why(p, "it was delivered today"),
                key_of(p),
            )
        elif came_list:
            came = note(
                parcel_words.several(came_list, "came today. They may be at the door."),
                "Shipping emails or the carriers say they were delivered today.",
                f"delivery-came-{today.isoformat()}-{named(came_list)}",
            )
        if len(due_list) == 1:
            [p] = due_list
            due = note(parcel_words.due(p), parcel_words.why(p, "it's expected today"), key_of(p))
        elif due_list:
            due = note(
                parcel_words.several(due_list, "are due today."),
                "Shipping emails or the carriers say they're expected today.",
                f"delivery-due-{today.isoformat()}-{named(due_list)}",
            )
        food = next(  # FD3: a food order on its way, the soonest
            (
                n
                for p in deliveries.food_on_the_way(clock.now())
                if (
                    n := note(
                        parcel_words.food_on_the_way(p),
                        parcel_words.food_why(p),
                        f"food-{p.id}-{p.window_start}"
                        + ("-out" if p.status == "out_for_delivery" else ""),
                    )
                )
            ),
            None,
        )
        return trouble, food, came, moved, due

    def _chore_note(self, today: date, quiet: set[str]) -> WallNote | None:
        people = {m.id: m for m in self.people()}
        resting = self.resting()
        waiting = sorted(
            (
                t
                for t in self.open_tasks(self.people())
                if t.repeats
                # BO4: never one of theirs, nor a shared one that keeps
                and not (t.assignee in resting and not is_for_both(t))
                and not (resting and not self._kept_shared(t, today))
                and t.due_on is not None
                and t.due_on < today
                and f"task-{t.id}" not in quiet
                # F59c: one waiting its turn on a chart isn't nudged about
                and not (t.assignee in people and self.held(t, people[t.assignee]))
            ),
            # either of you first: an offer suits a shared screen best
            key=lambda t: (not is_for_both(t), IMPORTANCE.get(t.importance, 1), t.due_on, t.id),
        )
        if not waiting:
            return None
        task = waiting[0]
        assert task.due_on is not None
        when = "yesterday" if task.due_on == today - timedelta(days=1) else "earlier"
        names = {m.id: m.name for m in self.people()}
        if is_for_both(task):
            text = f"{task.title} is still waiting from {when}. Whoever has a moment could do it."
            whose = self.services.get(keys.taskboard).together(task).any_of_you
        else:
            text = f"{task.title} is still waiting from {when}, whenever there's a moment."
            whose = names.get(task.assignee or 0, "")
        why = (
            f"{task.title} was due {when if when == 'yesterday' else f'on {task.due_on:%A}'} "
            f"and is still open ({whose})."
        )
        return WallNote(text, why, f"task-{task.id}", task.id, is_for_both(task), task.assignee)

    def _quiet(self) -> set[str]:
        rows = self.services.store.db.query(
            "SELECT note_key FROM wall_note_quiet WHERE until > ?",
            (to_utc_iso(clock.now()),),
        )
        return {r["note_key"] for r in rows}

    def quiet(self, key: str, until: datetime) -> None:
        """WL5b: no note about this until then."""
        self.services.store.db.execute(
            "INSERT OR REPLACE INTO wall_note_quiet (note_key, until) VALUES (?, ?)",
            (key, to_utc_iso(until)),
        )

    # ----- the calendar: today's timeline and the week ahead (WL3) --------------------------

    def has_calendar(self) -> bool:
        reader = self.services.maybe(keys.calendars)
        return (
            reader is not None
            and reader.has_calendars()
            and self.services.maybe(keys.day_summary) is not None
        )

    def events(self, day: date, entries: Any = None) -> list[WallEvent]:
        """A day's events, each once: a person's own in their row, the family calendar's in
        Family's. Titles only from someone who shows theirs on the wall (HH4's switch,
        apart from whom they share them with); anyone else's events are "Busy", or what they
        chose to call them. Themi's copies of tasks are left out: those are tasks, not plans; so
        is a copy on the family calendar of an event that's here itself (F34f).
        `entries` (F59f): where each person's events come from, when not the kept ones
        (`range_events`)."""
        from themi.core.calendar_view import CalendarPreferences

        summary = self.services.maybe(keys.day_summary)
        if summary is None or not self.has_calendar():
            return []
        tz = self.tz()
        out: list[WallEvent] = []
        copies: dict[int, str] = {}  # place in `out`: the event it's a copy of
        seen: set[tuple[str, str]] = set()
        for member in self.people():
            prefs = self.services.store.preferences(member.id, CalendarPreferences)
            shares = prefs.wall_details
            for entry, whose in summary.events(
                member, day, tasks=False, scope="mine", entries=entries
            ):
                if entry.event_id and (entry.calendar_id, entry.event_id) in seen:
                    continue
                if not entry.on_wall:
                    continue
                seen.add((entry.calendar_id, entry.event_id))
                family = bool(whose)  # " (on the Madicen Family calendar)"
                shown = family or shares
                if entry.copy_of:
                    copies[len(out)] = entry.copy_of
                out.append(
                    WallEvent(
                        row="family" if family else f"m{member.id}",
                        tone=self.together_tone() if family else self.tone_of(member),
                        title=entry.shown if shown else prefs.private_as,
                        start=entry.starts_at.astimezone(tz),
                        end=entry.ends_at.astimezone(tz),
                        all_day=entry.all_day,
                        member_id=member.id,
                        calendar_id=entry.calendar_id,
                        event_id=entry.event_id,
                        place=entry.location if shown and not entry.video else "",
                        video=entry.video,
                        notes=entry.notes if shown else "",
                        private=not shown,
                        entry=entry,
                    )
                )
        originals = {e.event_id for e in out if e.event_id}
        # What its owner has the family calendar say of a private event is for everyone
        said = {of: out[n].title for n, of in copies.items()}
        return [
            replace(e, title=said[e.event_id]) if e.private and e.event_id in said else e
            for n, e in enumerate(out)
            if copies.get(n) not in originals
        ]

    async def range_events(self, first: date, last: date) -> dict[date, list[WallEvent]]:
        """F59f (idea #258): each day's events from `first` to `last` (the calendars turned
        off on the wall too: the screen leaves them out, and offers them back). Outside
        what's kept (last week to two weeks ahead) they're read from Google, held for a few
        minutes."""
        days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
        reader = self.services.maybe(keys.calendars)
        if reader is None or not self.has_calendar():
            return {d: [] for d in days}
        tz = self.tz()
        start = datetime(first.year, first.month, first.day, tzinfo=tz)
        end = datetime(last.year, last.month, last.day, tzinfo=tz) + timedelta(days=1)
        if reader.stored(start, end):
            return {d: self.events(d) for d in days}
        got = {
            m.id: await reader.entries_between(m, start, end)
            for m in self.services.store.list_members()
        }

        def source(owner: Member, since: datetime, until: datetime) -> list[Any]:
            return [e for e in got.get(owner.id, []) if e.ends_at > since and e.starts_at < until]

        return {d: self.events(d, source) for d in days}

    def today_line(self) -> TodayLine | None:
        if not self.has_calendar():
            return None
        now = self.now()
        rows = self.timeline_rows()
        tomorrow = self.events(now.date() + timedelta(days=1))
        settings = self.services.store.household(WallSettings)
        marks = not self.clock_hidden()
        return lay_out_today(
            now if marks else now.replace(hour=0, minute=0, second=0, microsecond=0),
            rows,
            self.events(now.date()),
            tomorrow,
            starts=_hour(settings.today_starts),
            stops=_hour(settings.today_stops),
            fit=settings.today_fits,
            marks=marks,
        )

    def _week_events(self) -> list[tuple[date, list[WallEvent]]]:
        """The seven days from tomorrow and each one's events, read once per screen."""
        if self._week is None:
            first = self.now().date() + timedelta(days=1)
            days = [first + timedelta(days=offset) for offset in range(7)]
            self._week = [(day, self.events(day)) for day in days]
        return self._week

    def week(self) -> tuple[WeekDay, ...]:
        """Seven days from tomorrow, up to three events each. F55f: without the calendars
        turned off for the week ahead."""
        if not self.has_calendar():
            return ()
        from themi_home.wall_calendars import WallCalendars

        hidden = WallCalendars(self.services.store.db).hidden()
        days = []
        for day, found in self._week_events():
            shown = [e for e in found if not e.calendar_id or e.calendar_id not in hidden]
            events = sorted(shown, key=lambda e: (not e.all_day, e.start))
            chips = tuple(Chip(e.title, e.tone) for e in events)
            days.append(
                WeekDay(
                    f"{day:%a}",
                    str(day.day),
                    day.isoformat(),
                    chips[:WEEK_EVENTS],
                    max(0, len(chips) - WEEK_EVENTS),
                )
            )
        return tuple(days)

    def week_calendars(self) -> tuple[WeekCalendar, ...]:
        """F55f (idea #239): each calendar with an event in the week ahead, turned off or
        not, in the wall's order of people, then the shared ones. None with fewer than two."""
        if not self.has_calendar():
            return ()
        return self.calendar_chips([events for _, events in self._week_events()])

    def calendar_chips(self, groups: list[list[WallEvent]]) -> tuple[WeekCalendar, ...]:
        """F55f's chips for these events' calendars (F59f: the calendar screen's too)."""
        from themi_home.wall_calendars import WallCalendars

        calendars = WallCalendars(self.services.store.db)
        known = calendars.known(self.people())
        hidden = calendars.hidden()
        people = {m.id: m for m in self.people()}
        order = {m.id: i for i, m in enumerate(self.people())}
        found: dict[str, tuple[tuple[int, str], WeekCalendar]] = {}
        for events in groups:
            for event in events:
                key = event.calendar_id
                if not key or key in found:
                    continue
                family = event.row == "family"
                name, tone = self._calendar_look(
                    known, key, people.get(event.member_id), family=family
                )
                rank = (len(order) if family else order.get(event.member_id, len(order)), name)
                found[key] = (rank, WeekCalendar(key, name, tone, key in hidden))
        if len(found) < 2:
            return ()
        return tuple(chip for _, chip in sorted(found.values(), key=lambda pair: pair[0]))

    def calendar_look(self, calendar_id: str, person: Member | None) -> tuple[str, str]:
        """F70c: a calendar's name and colour as its chip on the week ahead shows them: the
        family's (one more than one person reads) in Family's colour, else its person's.
        `person`: whose it is when Themi doesn't know the calendar by name."""
        from themi_home.wall_calendars import WallCalendars

        known = WallCalendars(self.services.store.db).known(self.people())
        this = known.get(calendar_id)
        family = this is not None and this.member_id is None
        if this is not None and this.member_id is not None:
            person = next((m for m in self.people() if m.id == this.member_id), person)
        return self._calendar_look(known, calendar_id, person, family=family)

    def _calendar_look(
        self, known: dict[str, Any], calendar_id: str, person: Member | None, *, family: bool
    ) -> tuple[str, str]:
        from themi_home.wall_calendars import label

        this = known.get(calendar_id)
        name = (
            this.name
            if this is not None
            else label(person.name, "", "")
            if person is not None
            else at_home(self.services.store, "Family")
        )
        tone = self.together_tone() if family or person is None else self.tone_of(person)
        return name, tone

    # ----- the small lists ------------------------------------------------------------

    def smalls(self) -> tuple[SmallList, ...]:
        """F69a: every list the family chose to show, pinned ones first, in their order."""
        found: list[SmallList] = []
        skip = self.services.store.household(WallSettings).skip_empty_lists
        tone = self.together_tone()
        lists = WallLists(self.services)
        since = clock.now() - FOLD_AFTER  # F69b: a tick stays on the card this long
        for chosen in lists.shown(self.people(), skip_empty=skip):
            rows = lists.card_rows(chosen, since)
            small = replace(
                _small(chosen.name, list(chosen.open_items)),
                key=chosen.key,
                pinned=chosen.pinned,
                tone=tone,
                rows=tuple(rows[:CARD_ROWS]),
                more=max(0, len(rows) - CARD_ROWS),
                left=chosen.count,
            )
            nl = chosen.named
            if nl is None:  # Groceries
                small = replace(small, opens="groceries")
            elif COOKING.search(nl.name):  # "Things to cook": each one a dish (WL5b)
                ids = tuple(i.id for i in nl.open_items[:SMALL_ITEMS])
                small = replace(small, opens="dishes", ids=ids)
            else:  # F59e (idea #254): any other household list opens, to tick things off
                small = replace(small, opens="list", ids=(nl.id,))
            found.append(small)
        return tuple(found)


# ----- helpers ------------------------------------------------------------------------


def is_for_both(task: Task) -> bool:
    return task.shared or task.either


def task_rank(task: Task, today: date) -> tuple[int, int, date, int]:
    """The wall's order (F18d): due or overdue first, then important, then the soonest."""
    due = task.due_on or date.max
    return (0 if due <= today else 1, IMPORTANCE.get(task.importance, 1), due, task.id)


def since(due: date | None, today: date) -> str:
    """A gentle word for something not done when it was due: never "late"."""
    if due is None or due >= today:
        return ""
    days = (today - due).days
    if days == 1:
        return "from yesterday"
    if days < 7:
        return f"from {due:%A}"
    return f"since {due:%b} {due.day}"


def current_routine(routines: Routines, member: Member, now: datetime) -> Routine | None:
    """The routine whose window holds `now` (local): the one that started last."""
    at = now.time()
    started = [r for r in routines.of(member) if r.starts <= at < _routine_end(r, member)]
    return max(started, key=lambda r: r.starts, default=None)


def last_routine(routines: Routines, member: Member, now: datetime) -> Routine | None:
    """F55c: the routine whose window ended last, earlier today (local)."""
    at = now.time()
    ended = [r for r in routines.of(member) if r.starts <= at and _routine_end(r, member) <= at]
    return max(ended, key=lambda r: _routine_end(r, member), default=None)


def _last_routines(routines: Routines, member: Member) -> list[Routine]:
    """F106: what a day's last chance is: their evening routines, or with none the last one."""
    each = routines.of(member)
    last = max(each, key=lambda r: _routine_end(r, member), default=None)
    return [r for r in each if _is_evening(r)] or ([last] if last is not None else [])


def _is_evening(routine: Routine) -> bool:
    return "evening" in routine.name.lower() or routine.starts >= EVENING_STARTS


def _routine_end(routine: Routine, member: Member) -> time:
    if routine.ends is not None:
        return routine.ends
    end = datetime.combine(date(2000, 1, 1), member.quiet_start) - EVENING_BEFORE_QUIET
    return time(23, 59, 59) if member.quiet_start < time(12) else end.time()


def _in_force(alert: object, now: datetime) -> bool:
    ends = getattr(alert, "ends", None)
    return ends is None or ends > now


def clock_words(at: datetime) -> str:
    return region.clock(at)


def _small(name: str, items: list[str]) -> SmallList:
    return SmallList(
        name, tuple(items[:SMALL_ITEMS]), max(0, len(items) - SMALL_ITEMS), count=len(items)
    )


def _hour(words: str) -> int:
    """F85: a setting's hour ("8 am", "noon", "9 pm") as 0 to 24; "midnight" is the day's end."""
    if words in ("noon", "midnight"):
        return 12 if words == "noon" else 24
    number, half = words.split()
    return int(number) % 12 + (12 if half == "pm" else 0)


def lay_out_today(
    now: datetime,
    rows: list[tuple[str, str, str]],
    events: list[WallEvent],
    tomorrow: list[WallEvent],
    *,
    live: bool = True,
    starts: int = DAY_STARTS,
    stops: int = DAY_STOPS,
    fit: bool = False,
    marks: bool = True,
) -> TodayLine:
    """Today's events on hours laid sideways, by the day card's rules (`themi.drawing.
    layout`): 8 am to 9 pm, stretched to take in an earlier or later event; a label every
    two hours on a long day; events that overlap stacked in their row. F85: `starts`, `stops`
    (hours, 24 for midnight) and `fit` are the home screen's track only. NY5: `marks` off, for
    a hidden clock: nothing says what time it is, and `now` is the day's beginning."""
    from themi.drawing.layout import Span, Timeline, columns, window
    from themi.standard.day_card import span_words

    timed = [e for e in events if not e.all_day]
    spans = [Span(f"{e.row}:{i}", e.start, e.end) for i, e in enumerate(timed)]
    morning = now.replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)
    start, end = window(morning, spans)
    line = Timeline(start, end, 0.0, 100.0)
    placed: list[TimelineRow] = []
    for key, name, tone in rows:
        mine = [(span, e) for span, e in zip(spans, timed, strict=True) if e.row == key]
        lanes = columns([span for span, _ in mine])
        blocks = []
        for span, e in sorted(mine, key=lambda pair: pair[1].start):
            x = line.y(e.start)
            lane, count = lanes[span.key]
            blocks.append(
                Block(
                    title=e.title,
                    when=span_words(e.start, e.end),
                    x=round(x, 2),
                    width=round(max(line.y(e.end) - x, MIN_BLOCK), 2),
                    lane=lane,
                    lanes=count,
                    past=live and e.end <= now,
                    ref=e.ref,
                )
            )
        placed.append(TimelineRow(key, name, tone, tuple(blocks)))
    track = None
    if live:
        hours = window(morning.replace(hour=starts), spans, until=stops)
        track = _track(now, *hours, rows, timed, fit=fit)
    rails, shared = _rails(now, line, rows, timed, live=live)
    return TodayLine(
        start=start,
        end=end,
        ticks=tuple(Tick(t.label, round(t.y, 2)) for t in line.ticks()),
        rows=tuple(placed),
        all_day=tuple(Chip(e.title, e.tone, e.ref) for e in events if e.all_day),
        now=round(line.y(now), 2),
        tomorrow=tuple(
            Chip(e.title, e.tone)
            for e in sorted(tomorrow, key=lambda e: (not e.all_day, e.start))[:TOMORROW_SHOWN]
        ),
        live=live and marks,
        track=track,
        rails=rails,
        shared=shared,
    )


def _rails(
    now: datetime,
    line: Timeline,
    rows: list[tuple[str, str, str]],
    timed: list[WallEvent],
    *,
    live: bool,
) -> tuple[tuple[PlanRail, ...] | None, tuple[PlanBlock, ...] | None]:
    """F78c: from RAILS_FROM people, events of RAIL_HOURS or longer go in their person's rail
    (in the wall's order, Family's last) and everything else shares one column, side by side
    only where events overlap (`columns`: ones that touch don't)."""
    from themi.drawing.layout import Span, columns
    from themi.standard.day_card import span_words

    if sum(1 for key, _, _ in rows if key != "family") < RAILS_FROM:
        return None, None
    who = {key: (name, tone) for key, name, tone in rows}
    mine = sorted((e for e in timed if e.row in who), key=lambda e: (e.start, e.end, e.row))

    def long(e: WallEvent) -> bool:
        return e.end - e.start >= timedelta(hours=RAIL_HOURS)

    def placed(events: list[WallEvent]) -> list[PlanBlock]:
        spans = [Span(str(i), e.start, e.end) for i, e in enumerate(events)]
        lanes = columns(spans)
        blocks = []
        for span, e in zip(spans, events, strict=True):
            name, tone = who[e.row]
            x = line.y(e.start)
            col, cols = lanes[span.key]
            blocks.append(
                PlanBlock(
                    title=e.title,
                    when=span_words(e.start, e.end),
                    x=round(x, 2),
                    width=round(max(line.y(e.end) - x, MIN_BLOCK), 2),
                    col=col,
                    cols=cols,
                    row=e.row,
                    name=name,
                    initial="" if e.row == "family" else name[:1].upper(),
                    tone=tone,
                    past=live and e.end <= now,
                    ref=e.ref,
                )
            )
        return blocks

    rails = []
    for key, name, tone in rows:
        stretches = [e for e in mine if e.row == key and long(e)]
        if stretches:
            initial = "" if key == "family" else name[:1].upper()
            rails.append(PlanRail(key, name, initial, tone, tuple(placed(stretches))))
    return tuple(rails), tuple(placed([e for e in mine if not long(e)]))


def _track(
    now: datetime,
    start: datetime,
    end: datetime,
    rows: list[tuple[str, str, str]],
    timed: list[WallEvent],
    *,
    fit: bool = False,
) -> TrackLine:
    """F77a: the rest of today on one track: from the top of the hour (or the day's start)
    to the day's end; events that have ended are left off, and one under way starts at the
    left edge. Events that overlap go in lanes (`columns`), the track a line per lane.
    F85: with `fit`, it ends with the last event left, on the hour; with none left, at `end`."""
    from themi.drawing.layout import Span, Timeline, columns, window
    from themi.standard.day_card import span_words

    who = {key: (name, tone) for key, name, tone in rows}
    if fit and (ahead := [e for e in timed if e.row in who and e.end > now and e.start < end]):
        # `until=0`: no stop time of its own, so the last event's end is the window's
        _, end = window(start, [Span("", e.start, e.end) for e in ahead], until=0)
    begins = min(max(start, now.replace(minute=0, second=0, microsecond=0)), end)
    if begins >= end:
        begins = end - timedelta(hours=1)
    line = Timeline(begins, end, 0.0, 100.0)
    left = sorted(
        (e for e in timed if e.row in who and e.end > now and e.start < end),
        key=lambda e: (e.start, e.end, e.row),
    )
    spans = [Span(str(i), max(e.start, begins), e.end) for i, e in enumerate(left)]
    lanes = columns(spans)
    blocks = []
    for span, e in zip(spans, left, strict=True):
        name, tone = who[e.row]
        x = line.y(span.start)
        blocks.append(
            TrackBlock(
                title=e.title,
                when=span_words(e.start, e.end),
                x=round(x, 2),
                width=round(max(line.y(e.end) - x, MIN_BLOCK), 2),
                lane=lanes[span.key][0],
                row=e.row,
                name=name,
                initial="" if e.row == "family" else name[:1].upper(),
                tone=tone,
                ref=e.ref,
            )
        )
    return TrackLine(
        start=begins,
        end=end,
        ticks=tuple(Tick(t.label, round(t.y, 2)) for t in line.ticks()),
        now=round(line.y(now), 2),
        blocks=tuple(blocks),
        lanes=max((b.lane + 1 for b in blocks), default=1),
    )


def _moved_to(moved: MovedTask, whose: int | None) -> str:
    """Where a moved task went: "this evening", or whose routine when it isn't theirs."""
    part = moved.part.lower()
    if whose != moved.member.id:
        return f"{moved.member.name}'s {part} routine"
    return f"this {part}" if moved.today else f"{part} routine"


def done_item(task: Task, sub: str = "", *, emoji: str = "") -> WallItem:
    """Ticked today: struck through. A one-off can be unticked; a chore's round can't."""
    return WallItem(
        f"task-{task.id}", task.title, sub, done=True, tappable=not task.repeats, emoji=emoji
    )


def _helped(together: WallColumn, whose: Callable[[int], tuple[str, ...] | None]) -> WallColumn:
    """The done chores with who helped on them. A chore `whose` answers None for can't have
    anyone put on it."""

    def one(item: WallItem) -> WallItem:
        if not item.done or not item.key.startswith("task-"):
            return item
        initials = whose(int(item.key.removeprefix("task-")))
        if initials is None:
            return item
        return replace(item, helped=(*item.helped, *initials), helpable=True)

    sections = tuple(replace(s, items=tuple(one(i) for i in s.items)) for s in together.sections)
    return replace(together, sections=sections)


def _asking(column: WallColumn, key: str) -> WallColumn:
    sections = tuple(
        replace(
            section,
            items=tuple(
                replace(i, asking=True) if i.key == key and not i.done else i for i in section.items
            ),
        )
        for section in column.sections
    )
    return replace(column, sections=sections)
