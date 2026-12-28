"""VA1: trips. Who goes, the dates, and whether the house is empty (the Themi Vacation Plan).

"We're away the 10th to the 13th" is one row in `trips`, with who goes and who stays in
`trip_people`. Everything else a trip does (away mode, getting ready, will it last, the
leaving check, coming home) works from the trip's phase on a day:

- planned: made, more than `ready_days` (3) before leaving. Themi says nothing about it.
- getting ready: from `ready_days` before leaving (or at once, for a trip made later).
- leaving: leaving day, before they leave (`leave_at`, or noon).
- away: from leaving until they're home (`home_at` on the day back, or 5 pm), or until
  someone says "we're back".
- landing: the day after they're home: a light day.
- back: over. cancelled: called off.

Days are household days (`themi.localtime.household_day`), from `themi.clock`, and come from
the words they used ("the 10th", "Thursday", "Dec 13"), worked out here, never by the model.
The tool says the days back, who goes, and whether the house will be empty.

Nothing else reads the trips tables; other modules ask the `Trips` service (`keys.trips`):
`away(member, now)`, `house_empty(now)`, `current(now)`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, ClassVar, Literal, Self
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from themi import clock
from themi.accounts import Member
from themi.accounts.household import HouseholdSettings
from themi.accounts.setting import setting
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi.localtime import household_day, time_words, to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi_home import home_groups, keys
from themi_home.groups import TRIPS
from themi_home.leftovers import day_from
from themi_home.trip_template import DEFAULT_TEMPLATE, parse_template

log = logging.getLogger(__name__)

Phase = Literal["planned", "getting_ready", "leaving", "away", "landing", "back", "cancelled"]
GETTING_THERE = ("", "drive", "fly", "other")
LEAVE_DEFAULT = time(12, 0)  # leaving with no time said: noon
HOME_DEFAULT = time(17, 0)  # home with no time said: 5 pm
READY_DAYS = 3
MAX_DAYS = 60  # a trip longer than this is most likely a mistake in the dates
BUTTON = "trip"
MONTHS = {
    m: i + 1
    for i, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        )
    )
    for m in names
}
ORDINAL = r"(\d{1,2})(?:st|nd|rd|th)?"
EVERYONE = frozenset({"", "we", "us", "both", "both of us", "everyone", "all", "all of us"})
ME = frozenset({"me", "i", "myself"})


SITTER_DEFAULT = (
    "Bird | Fresh water",
    "Bird | Top up seed",
    "Bird | Cover the cage at dusk",
    "Dog | Walk, morning and evening",
    "Dog | Food and fresh water",
    "Dog | Let out midday",
    "Cat | Feeders show food",
    "Cat | Fresh water",
    "Cat | Litter box clean",
)


class TripsSettings(HouseholdSettings):
    """VA1: how far ahead getting ready starts; VA3: what getting ready means."""

    module: ClassVar[str] = "trips"
    ready_days: int = Field(
        default=READY_DAYS,
        ge=0,
        le=14,
        title="Days to get ready",
        description="How many days before leaving the readiness list starts.",
    )
    template: tuple[str, ...] = Field(
        default=DEFAULT_TEMPLATE,
        title="Readiness list",
        description="The house jobs by day before leaving, and what each person packs.",
        json_schema_extra={"edited_on": "/trips/setup#jobs"},  # VA11: one line an item
    )

    sitter_list: tuple[str, ...] = Field(
        default=SITTER_DEFAULT,
        title="Pet-sitter checklist",
        description="What the sitter ticks on the wall each day, a list per animal.",
        json_schema_extra={"edited_on": "/trips/setup#sitter"},  # VA11: "Animal | item"
    )
    sitter_from: int = setting(
        8,
        "Sitter's day starts",
        "The hour the wall shows the pet-sitter checklist from.",
        choices={h: time_words(time(h)) for h in range(24)},
        ge=0,
        le=23,
    )
    sitter_until: int = setting(
        20,
        "Sitter's day ends",
        "The hour the checklist goes away; anything still open then is said.",
        choices={h: time_words(time(h)) if h < 24 else "midnight" for h in range(1, 25)},
        ge=1,
        le=24,
    )

    @model_validator(mode="after")
    def _sitter_hours(self) -> Self:
        if self.sitter_until <= self.sitter_from:
            raise ValueError("the sitter's day ends after it starts")
        return self

    @field_validator("sitter_list")
    @classmethod
    def _sitter_list(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        lines = []
        for line in value:
            if not line.strip():
                continue
            animal, _, what = (p.strip() for p in line.partition("|"))
            if not animal or not what:
                raise ValueError(f"'{line.strip()}' needs an animal and what to do: dog | walk")
            lines.append(f"{animal.capitalize()} | {' '.join(what.split())}")
        if len(set(lines)) < len(lines):
            raise ValueError("an item is on the list twice")
        return tuple(lines)

    @field_validator("template")
    @classmethod
    def _template(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        lines = tuple(" ".join(line.split()) for line in value if line.strip())
        try:
            parse_template(lines)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return lines


# ----- days ------------------------------------------------------------------------------


def trip_day(said: str, today: date) -> date | None:
    """The day their words name, on or after today: '' is none; 'the 10th' (this month, or
    next once it's gone), 'Dec 10', '10 December', 'December 10th', and everything
    `leftovers.day_from` takes ('Thursday', 'tomorrow', '2026-12-10'). Raises ValueError for
    anything else."""
    text = " ".join(said.lower().replace(",", " ").split())
    text = re.sub(r"^(?:on |from |until |till |to )?(?:the )?", "", text)
    if not text:
        return None
    if found := re.fullmatch(ORDINAL, text):
        return _next_day_of_month(int(found.group(1)), today)
    month_first = re.fullmatch(rf"([a-z]+)\.? (?:the )?{ORDINAL}(?: (\d{{4}}))?", text)
    day_first = re.fullmatch(rf"{ORDINAL}(?: of)? ([a-z]+)\.?(?: (\d{{4}}))?", text)
    if month_first and month_first.group(1) in MONTHS:
        month, day, year = MONTHS[month_first.group(1)], month_first.group(2), month_first.group(3)
        return _dated(int(day), month, year, today)
    if day_first and day_first.group(2) in MONTHS:
        month, day, year = MONTHS[day_first.group(2)], day_first.group(1), day_first.group(3)
        return _dated(int(day), month, year, today)
    return day_from(said, today)


def _next_day_of_month(day: int, today: date) -> date:
    year, month = today.year, today.month
    for _ in range(3):
        try:
            found = date(year, month, day)
        except ValueError:
            found = None
        if found is not None and found >= today:
            return found
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    raise ValueError(f"there's no day {day} in the next few months")


def _dated(day: int, month: int, year: str | None, today: date) -> date:
    try:
        found = date(int(year) if year else today.year, month, day)
    except ValueError as exc:
        raise ValueError(f"{day} isn't a day in that month") from exc
    if not year and found < today - timedelta(days=1):
        found = found.replace(year=found.year + 1)
    return found


def day_words(day: date, today: date, *, dated: bool = False) -> str:
    """'today', 'tomorrow', 'Thursday' within a week, else 'Thursday 10 Dec'. `dated`: the
    date always ('tomorrow, Thursday 10 Dec'), where the day itself is what's being said."""
    full = f"{day:%A} {day.day} {day:%b}"
    if day == today:
        return f"today, {full}" if dated else "today"
    if day == today + timedelta(days=1):
        return f"tomorrow, {full}" if dated else "tomorrow"
    if not dated and today < day < today + timedelta(days=7):
        return f"{day:%A}"
    return full


def parse_time(said: str) -> time | None:
    """'' is none; '9', '9am', '9:30', '14:00', '2 pm', 'noon'."""
    text = " ".join(said.lower().replace(".", "").split())
    if not text:
        return None
    if text in ("noon", "midday"):
        return time(12, 0)
    found = re.fullmatch(r"(\d{1,2})(?::(\d{2}))? ?(am|pm)?", text)
    if found is None:
        raise ValueError(f"'{said}' isn't a time like '9 am' or '14:30'")
    hour, minute, half = int(found.group(1)), int(found.group(2) or 0), found.group(3)
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        raise ValueError(f"'{said}' isn't a time of day")
    return time(hour, minute)


# ----- the trip --------------------------------------------------------------------------


@dataclass(frozen=True)
class Trip:
    id: int
    name: str
    leaves_on: date
    back_on: date
    leave_at: time | None
    home_at: time | None
    destination: str
    getting_there: str
    minder: str
    sitter: bool
    status: str
    made_by: int | None
    going: tuple[int, ...]
    staying: tuple[int, ...]
    started_at: datetime | None = None
    ended_at: datetime | None = None

    @property
    def empty_house(self) -> bool:
        return not self.staying

    @property
    def nights(self) -> int:
        return (self.back_on - self.leaves_on).days

    @property
    def days(self) -> int:
        return self.nights + 1

    @property
    def live(self) -> bool:
        return self.status == "planned"


def _trip(row: dict[str, Any], people: Sequence[dict[str, Any]]) -> Trip:
    def at(value: str | None) -> time | None:
        return time.fromisoformat(value) if value else None

    def moment(value: str | None) -> datetime | None:
        return datetime.fromisoformat(value) if value else None

    return Trip(
        id=row["id"],
        name=row["name"],
        leaves_on=date.fromisoformat(row["leaves_on"]),
        back_on=date.fromisoformat(row["back_on"]),
        leave_at=at(row["leave_at"]),
        home_at=at(row["home_at"]),
        destination=row["destination"],
        getting_there=row["getting_there"],
        minder=row["minder"],
        sitter=bool(row["sitter"]),
        status=row["status"],
        made_by=row["made_by"],
        going=tuple(p["member_id"] for p in people if p["role"] == "going"),
        staying=tuple(p["member_id"] for p in people if p["role"] == "staying"),
        started_at=moment(row["started_at"]),
        ended_at=moment(row["ended_at"]),
    )


TripHook = Callable[[Trip, datetime], Awaitable[None]]


class Trips:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        # VA2 on: what a trip does as its phase changes, each (trip, now); set by the parts
        # (away mode, getting ready, coming home) as they install.
        self.on_start: list[TripHook] = []
        self.on_end: list[TripHook] = []
        self.on_change: list[TripHook] = []  # made, dates or people changed, or cancelled
        self.on_tick: list[TripHook] = []
        # The morning message's lines (getting ready, VA3; home while away, VA8), each
        # (member, day) -> words or None.
        self.morning_lines: list[Callable[[Member, date], str | None]] = []
        # Lines show_trip adds after the trip itself (how getting ready is going), each
        # (trip, who asked) -> words or None.
        self.show_lines: list[Callable[[Trip, Member], str | None]] = []
        # VA8: the weather where they are while away: a line, "" for nothing worth saying,
        # or None when they aren't away (the home forecast is theirs)
        self.weather_lines: list[Callable[[Member, datetime], str | None]] = []
        # VA9: the wall's away screen (None: the usual wall)
        self.wall_screen: Callable[[datetime], Any] = lambda now: None

    def install(self) -> None:
        s = self.services
        s.provide(keys.trips, self)
        s.tools.register(plan_trip)
        s.tools.register(trip_update)
        s.tools.register(show_trip)
        s.button_handlers[BUTTON] = self.on_button

    # ----- time -------------------------------------------------------------------------

    def tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def today(self, now: datetime | None = None) -> date:
        return household_day(self.store.list_members(), now or clock.now(), self.tz())

    def ready_days(self) -> int:
        return self.store.household(TripsSettings).ready_days

    def leaves(self, trip: Trip) -> datetime:
        return datetime.combine(trip.leaves_on, trip.leave_at or LEAVE_DEFAULT, self.tz())

    def home(self, trip: Trip) -> datetime:
        return datetime.combine(trip.back_on, trip.home_at or HOME_DEFAULT, self.tz())

    def phase(self, trip: Trip, now: datetime | None = None) -> Phase:
        now = now or clock.now()
        today = self.today(now)
        if trip.status == "cancelled":
            return "cancelled"
        if trip.status == "ended" or now >= self.home(trip):
            ended = trip.ended_at or self.home(trip)
            landing = self.today(ended) + timedelta(days=1)
            return "landing" if today == landing else "back" if today > landing else "away"
        if now >= self.leaves(trip):
            return "away"
        if today == trip.leaves_on:
            return "leaving"
        if today >= trip.leaves_on - timedelta(days=self.ready_days()):
            return "getting_ready"
        return "planned"

    # ----- reading ----------------------------------------------------------------------

    def get(self, trip_id: int) -> Trip | None:
        row = self.db.one("SELECT * FROM trips WHERE id = ?", (trip_id,))
        if row is None:
            return None
        people = self.db.query("SELECT * FROM trip_people WHERE trip_id = ?", (trip_id,))
        return _trip(row, people)

    def all(self) -> list[Trip]:
        rows = self.db.query("SELECT id FROM trips ORDER BY leaves_on, id")
        return [t for r in rows if (t := self.get(r["id"])) is not None]

    def live(self, now: datetime | None = None) -> list[Trip]:
        """Trips not called off and not yet over (the landing day counts), soonest first."""
        now = now or clock.now()
        return [t for t in self.all() if self.phase(t, now) not in ("back", "cancelled")]

    def current(self, now: datetime | None = None) -> Trip | None:
        """The trip under way (or the next one coming up), or None."""
        found = self.live(now)
        return found[0] if found else None

    def away_trip(self, now: datetime | None = None) -> Trip | None:
        now = now or clock.now()
        return next((t for t in self.live(now) if self.phase(t, now) == "away"), None)

    def away(self, member: Member, now: datetime | None = None) -> Trip | None:
        """The trip this person is away on right now, or None."""
        trip = self.away_trip(now)
        return trip if trip is not None and member.id in trip.going else None

    def house_empty(self, now: datetime | None = None) -> bool:
        """Everyone's away: nobody's home to see to the house."""
        trip = self.away_trip(now)
        return trip is not None and trip.empty_house

    def morning_line(self, member: Member, day: date) -> str | None:
        """The trip's line in their morning message, or None."""
        lines = [line for source in self.morning_lines if (line := source(member, day))]
        return " ".join(lines) or None

    def weather_line(self, member: Member, start: datetime) -> str | None:
        """VA8: the morning's weather line while away ("" for none); None when at home."""
        for source in self.weather_lines:
            if (line := source(member, start)) is not None:
                return line
        return None

    # ----- VA9: the animals ---------------------------------------------------------------

    def animals(self) -> list[str]:
        """The household's animals, in the pet-sitter checklist's order."""
        lines = self.store.household(TripsSettings).sitter_list
        return list(dict.fromkeys(line.split("|")[0].strip() for line in lines))

    def set_animal(self, trip: Trip, said: str, *, home: bool) -> str | None:
        """Switch an animal's list on (home) or off (away) for this trip; its name, or None
        when the household has no such animal."""
        word = said.lower().strip().removeprefix("the ").rstrip("s")
        animal = next((a for a in self.animals() if a.lower() == word), None)
        if animal is None:
            return None
        self.db.execute(
            "INSERT INTO trip_animals (trip_id, animal, home) VALUES (?, ?, ?) "
            "ON CONFLICT (trip_id, animal) DO UPDATE SET home = excluded.home",
            (trip.id, animal, int(home)),
        )
        return animal

    def animals_home(self, trip: Trip) -> list[str]:
        off = {
            r["animal"]
            for r in self.db.query(
                "SELECT animal FROM trip_animals WHERE trip_id = ? AND home = 0", (trip.id,)
            )
        }
        return [a for a in self.animals() if a not in off]

    def names(self, ids: Sequence[int]) -> list[str]:
        members = {m.id: m.name for m in self.store.list_members()}
        return [members[i] for i in ids if i in members]

    # ----- changing ---------------------------------------------------------------------

    def make(
        self,
        by: Member,
        leaves_on: date,
        back_on: date,
        going: Sequence[Member],
        *,
        name: str = "",
        destination: str = "",
        getting_there: str = "",
        leave_at: time | None = None,
        home_at: time | None = None,
        minder: str = "",
    ) -> Trip:
        self._check_days(leaves_on, back_on)
        going_ids = {m.id for m in going}
        name = " ".join(name.split())[:60] or (
            f"the {place} trip" if (place := destination.split(",")[0].strip()) else "the trip"
        )
        trip_id = self.db.execute(
            "INSERT INTO trips (name, leaves_on, back_on, leave_at, home_at, destination, "
            "getting_there, minder, made_by, made_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                leaves_on.isoformat(),
                back_on.isoformat(),
                leave_at.strftime("%H:%M") if leave_at else None,
                home_at.strftime("%H:%M") if home_at else None,
                " ".join(destination.split())[:80],
                getting_there if getting_there in GETTING_THERE else "",
                " ".join(minder.split())[:120],
                by.id,
                to_utc_iso(clock.now()),
            ),
        )
        for member in self.store.list_members():
            role = "going" if member.id in going_ids else "staying"
            self.db.execute(
                "INSERT INTO trip_people (trip_id, member_id, role) VALUES (?, ?, ?)",
                (trip_id, member.id, role),
            )
        trip = self.get(trip_id)
        assert trip is not None
        return trip

    def change(self, trip: Trip, **values: Any) -> Trip:
        """Dates, times, place, how they get there, the minder, the sitter, its name."""
        allowed = {
            "leaves_on", "back_on", "leave_at", "home_at", "destination", "getting_there",
            "minder", "sitter", "name",
        }  # fmt: skip
        sets = {k: v for k, v in values.items() if k in allowed}
        leaves_on = sets.get("leaves_on", trip.leaves_on)
        back_on = sets.get("back_on", trip.back_on)
        self._check_days(leaves_on, back_on, made=False)
        stored: dict[str, Any] = {}
        for key, value in sets.items():
            if isinstance(value, date):
                stored[key] = value.isoformat()
            elif isinstance(value, time):
                stored[key] = value.strftime("%H:%M")
            elif isinstance(value, bool):
                stored[key] = int(value)
            else:
                stored[key] = value
        if stored:
            assignments = ", ".join(f"{k} = ?" for k in stored)
            self.db.execute(
                f"UPDATE trips SET {assignments} WHERE id = ?", (*stored.values(), trip.id)
            )
        changed = self.get(trip.id)
        assert changed is not None
        return changed

    def set_people(self, trip: Trip, going: Sequence[Member]) -> Trip:
        ids = {m.id for m in going}
        if not ids:
            raise ValueError("a trip needs someone going")
        for member in self.store.list_members():
            role = "going" if member.id in ids else "staying"
            self.db.execute(
                "INSERT INTO trip_people (trip_id, member_id, role) VALUES (?, ?, ?) "
                "ON CONFLICT (trip_id, member_id) DO UPDATE SET role = excluded.role",
                (trip.id, member.id, role),
            )
        changed = self.get(trip.id)
        assert changed is not None
        return changed

    def cancel(self, trip: Trip) -> Trip:
        self.db.execute("UPDATE trips SET status = 'cancelled' WHERE id = ?", (trip.id,))
        changed = self.get(trip.id)
        assert changed is not None
        return changed

    def end(self, trip: Trip, now: datetime | None = None) -> Trip:
        """They're home ("we're back", or their home time came)."""
        now = now or clock.now()
        self.db.execute(
            "UPDATE trips SET status = 'ended', ended_at = ? WHERE id = ? AND status = 'planned'",
            (to_utc_iso(now), trip.id),
        )
        changed = self.get(trip.id)
        assert changed is not None
        return changed

    def overlapping(self, leaves_on: date, back_on: date, but: int | None = None) -> list[Trip]:
        return [
            t
            for t in self.live()
            if t.id != but and t.leaves_on <= back_on and leaves_on <= t.back_on
        ]

    def _check_days(self, leaves_on: date, back_on: date, *, made: bool = True) -> None:
        if back_on < leaves_on:
            raise ValueError("the day back is before the day they leave")
        if (back_on - leaves_on).days > MAX_DAYS:
            raise ValueError(f"that's more than {MAX_DAYS} days away")
        if made and back_on < self.today():
            raise ValueError("that trip is already over")

    # ----- once per trip ----------------------------------------------------------------

    def done_once(self, trip: Trip, key: str) -> bool:
        """Mark `key` done for the trip. True the first time, False if it was done already."""
        return bool(
            self.db.update(
                "INSERT OR IGNORE INTO trip_done (trip_id, key, at) VALUES (?, ?, ?)",
                (trip.id, key, to_utc_iso(clock.now())),
            )
        )

    def was_done(self, trip: Trip, key: str) -> bool:
        return (
            self.db.one("SELECT 1 FROM trip_done WHERE trip_id = ? AND key = ?", (trip.id, key))
            is not None
        )

    def forget(self, trip: Trip, key: str) -> None:
        self.db.execute("DELETE FROM trip_done WHERE trip_id = ? AND key = ?", (trip.id, key))

    # ----- the clock ---------------------------------------------------------------------

    async def tick(self) -> None:
        """Every 10 minutes: start trips whose leaving time came, end those whose home time
        came, and let each part do what's due (the morning's checks, the leaving check)."""
        now = clock.now()
        for trip in self.live(now):
            phase = self.phase(trip, now)
            if phase == "away" and trip.started_at is None:
                self.db.execute(
                    "UPDATE trips SET started_at = ? WHERE id = ?", (to_utc_iso(now), trip.id)
                )
                trip = self.get(trip.id) or trip
                await self._each(self.on_start, trip, now)
            if trip.live and now >= self.home(trip):
                trip = self.end(trip, now)
            if trip.status == "ended" and self.done_once(trip, "ended"):
                await self._each(self.on_end, trip, now)
            await self._each(self.on_tick, trip, now)

    async def changed(self, trip: Trip) -> None:
        await self._each(self.on_change, trip, clock.now())

    async def back_now(self, trip: Trip) -> Trip:
        """ "We're back": the trip ends now, and everything for coming home happens."""
        now = clock.now()
        if trip.started_at is None:
            self.db.execute(
                "UPDATE trips SET started_at = ? WHERE id = ?", (to_utc_iso(now), trip.id)
            )
        trip = self.end(trip, now)
        if self.done_once(trip, "ended"):
            await self._each(self.on_end, trip, now)
        return trip

    async def _each(self, hooks: list[TripHook], trip: Trip, now: datetime) -> None:
        for hook in hooks:
            try:
                await hook(trip, now)
            except Exception:
                name = getattr(hook, "__name__", hook)
                log.exception("A trip's %s failed for trip %s", name, trip.id)

    # ----- words ------------------------------------------------------------------------

    def describe(self, trip: Trip, now: datetime | None = None) -> str:
        today = self.today(now)
        going = _and(self.names(trip.going))
        staying = self.names(trip.staying)
        where = f" to {trip.destination}" if trip.destination else ""
        by = {"drive": ", driving", "fly": ", flying"}.get(trip.getting_there, "")
        leave = f" (leaving {time_words(trip.leave_at)})" if trip.leave_at else ""
        home = f" (home about {time_words(trip.home_at)})" if trip.home_at else ""
        lines = [
            f"{trip.name[:1].upper()}{trip.name[1:]}{where}{by}: "
            f"{day_words(trip.leaves_on, today, dated=True)}{leave} to "
            f"{day_words(trip.back_on, today, dated=True)}"
            f"{home}, {trip.nights} night{'s' if trip.nights != 1 else ''}.",
            f"Going: {going}. "
            + (
                f"Staying home: {_and(staying)}." if staying else "Nobody's home while you're away."
            ),
        ]
        if trip.minder:
            lines.append(f"Checking on the house: {trip.minder}.")
        if trip.sitter:  # report #3: said as saved, so a reply can't claim one that isn't
            home = [a.lower() for a in self.animals_home(trip)]
            lines.append(f"A pet sitter's coming for the {_and(home)}." if home
                         else "A pet sitter's coming.")  # fmt: skip
        elif trip.empty_house and self.animals():
            lines.append("No pet sitter.")
        if trip.status == "cancelled":
            lines.append("It's called off.")
        return "\n".join(lines)

    # ----- /trip ------------------------------------------------------------------------

    async def command(self, member: Member, text: str) -> None:
        trip = self.current()
        if trip is None:
            await self.services.outbox.send(
                member,
                'No trip planned. Say something like "we\'re away the 10th to the 13th".',
                priority=Priority.REPLY,
                kind="trip",
            )
            return
        await self.services.outbox.send(
            member,
            self.describe(trip),
            priority=Priority.REPLY,
            kind="trip",
            buttons=[Button("Call it off", BUTTON, {"trip": trip.id, "action": "cancel"})],
        )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        trip = self.get(int(payload.get("trip") or 0))
        action = str(payload.get("action") or "")
        if trip is None or not trip.live:
            await self.services.outbox.send(
                event.member, "That trip isn't planned any more.", priority=Priority.REPLY,
                kind="trip",
            )  # fmt: skip
            return
        if action == "cancel":
            await self.services.outbox.send(
                event.member,
                f"Call off {trip.name}? Its readiness list goes too.",
                priority=Priority.REPLY,
                kind="trip",
                buttons=[Button("Yes, call it off", BUTTON, {"trip": trip.id, "action": "sure"})],
            )
        elif action == "sure":
            trip = self.cancel(trip)
            await self.changed(trip)
            await self.services.outbox.send(
                event.member, f"Called off {trip.name}.", priority=Priority.REPLY, kind="trip"
            )


NOBODY_HOME = " Nobody's home right now: is there anyone nearby who could look?"


def nobody_home(services: Services) -> bool:
    """VA2: for a module deciding whether something can wait: everyone's away on a trip,
    so nobody's home to see to it."""
    trips = services.maybe(keys.trips)
    return trips is not None and trips.house_empty()


def _and(parts: Sequence[str]) -> str:
    parts = list(parts)
    if len(parts) <= 1:
        return "".join(parts) or "nobody"
    return ", ".join(parts[:-1]) + f" and {parts[-1]}"


# ----- tools -----------------------------------------------------------------------------


def _trips(ctx: ToolContext) -> Trips:
    found = ctx.services.maybe(keys.trips)
    assert found is not None
    return found


def members_named(ctx: ToolContext, names: Sequence[str]) -> list[Member]:
    """The members their words name: 'me', a name, or 'we' / 'both' / nothing for everyone."""
    members = ctx.services.store.list_members()
    said = [" ".join(str(n).lower().split()) for n in names]
    if not said or all(n in EVERYONE for n in said):
        return members
    found: list[Member] = []
    for name in said:
        if name in EVERYONE:
            return members
        if name in ME:
            match = [ctx.member]
        else:
            match = [
                m for m in members if m.name.lower() == name or m.name.lower().startswith(name)
            ]
        if not match:
            known = _and([m.name for m in members])
            raise ToolFailed(f"Nobody here is called '{name}'. The household: {known}.")
        found += [m for m in match if m not in found]
    return found


def _day(trips: Trips, said: str, what: str) -> date | None:
    try:
        return trip_day(said, trips.today())
    except ValueError as exc:
        raise ToolFailed(f"Not saved: {what} '{said}': {exc}.") from exc


def _time(said: str, what: str) -> time | None:
    try:
        return parse_time(said)
    except ValueError as exc:
        raise ToolFailed(f"Not saved: {what}: {exc}.") from exc


PLAN_DESCRIPTION = (
    "Plan a trip away from home ('we're away the 10th to the 13th', 'I'm in Denver next Monday to "
    "Wednesday'): the household's vacation mode. Themi gets the house ready beforehand, keeps "
    "quiet about home chores while they're away, and welcomes them back. Days in their words "
    "('the 10th', 'Thursday', 'Dec 13'), never worked out by you. going: the names of who's going "
    "('me', 'Dana'), or [] for everyone. Not for a single outing on the calendar (that's the "
    "calendar's)."
)


@tool(
    "plan_trip",
    PLAN_DESCRIPTION,
    {
        "leaves": {"type": "string", "description": "The day they leave, in their words."},
        "back": {"type": "string", "description": "The day they're back, in their words."},
        "going": {"type": "array", "items": {"type": "string"}},
        "destination": {"type": "string", "description": "Where, or ''."},
        "getting_there": {"type": "string", "enum": list(GETTING_THERE)},
        "leave_at": {"type": "string", "description": "A time they leave ('9 am'), or ''."},
        "home_at": {"type": "string", "description": "A time they're home ('6 pm'), or ''."},
        "minder": {
            "type": "string",
            "description": "A named person checking on the house while they're away, as "
            "they said it ('Sam next door'), or ''. A pet sitter is `sitter`, not this.",
        },
        "sitter": {
            "type": "string",
            "enum": ["", "yes", "no"],
            "description": "A pet sitter is coming (yes), or not (no), or '' if unsaid.",
        },
        "animals_away": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Animals the sitter won't look after this trip: staying elsewhere, "
            "or 'only the cats need caring for' leaves out the others. [] for none.",
        },
    },
)
async def plan_trip(ctx: ToolContext, args: dict[str, Any]) -> str:
    trips = _trips(ctx)
    leaves_on = _day(trips, str(args.get("leaves") or ""), "the day they leave")
    back_on = _day(trips, str(args.get("back") or ""), "the day back")
    if leaves_on is None or back_on is None:
        raise ToolAsks(
            "Not saved: a trip needs the day they leave and the day they're back. Ask.",
            "Which days are you away?",
        )
    if back_on < leaves_on and str(args.get("back") or "").strip():
        back_on = trip_day(str(args["back"]), leaves_on) or back_on  # "the 2nd": next month
    going = members_named(ctx, list(args.get("going") or []))
    if clash := trips.overlapping(leaves_on, back_on):
        raise ToolAsks(
            f"Not saved: it overlaps {clash[0].name} ({trips.describe(clash[0])}). Ask whether "
            "to change that trip (trip_update) instead.",
            f"That overlaps {clash[0].name}. Change that one instead?",
        )
    try:
        trip = trips.make(
            ctx.member,
            leaves_on,
            back_on,
            going,
            destination=str(args.get("destination") or ""),
            getting_there=str(args.get("getting_there") or ""),
            leave_at=_time(str(args.get("leave_at") or ""), "the time they leave"),
            home_at=_time(str(args.get("home_at") or ""), "the time they're home"),
            minder=str(args.get("minder") or ""),
        )
    except ValueError as exc:
        raise ToolFailed(f"Not saved: {exc}.") from exc
    if args.get("sitter") == "yes":  # report #3: a sitter, and which animals they see to
        trip = trips.change(trip, sitter=True)
    unknown = [a for a in args.get("animals_away") or []
               if trips.set_animal(trip, str(a), home=False) is None]  # fmt: skip
    await trips.changed(trip)
    note = (
        f"\n{', '.join(map(str, unknown))} isn't on the pet-sitter checklist "
        f"({', '.join(trips.animals())}); say so."
        if unknown
        else ""
    )
    return (
        f"Trip planned. {trips.describe(trip)}{note}\nSay the days back, who's going, whether "
        "the house will be empty and whether a pet sitter is coming, so they can correct it."
    )


@tool(
    "trip_update",
    "Change the planned trip (plan_trip made it): new days or times ('we're back Monday "
    "instead'), who's going, where, how they get there, someone checking on the house, "
    "a pet sitter coming (sitter), cancel ('we're not going'), back_now ('we're home', "
    "'we're back early'), another_night ('staying an extra night').",
    {
        "action": {
            "type": "string",
            "enum": ["change", "cancel", "back_now", "another_night"],
        },
        "leaves": {"type": "string", "description": "For change: the new day they leave, or ''."},
        "back": {"type": "string", "description": "For change: the new day back, or ''."},
        "leave_at": {"type": "string", "description": "For change: a time they leave, or ''."},
        "home_at": {"type": "string", "description": "For change: a time they're home, or ''."},
        "going": {
            "type": "array",
            "items": {"type": "string"},
            "description": "For change: everyone going now, or [] to leave it.",
        },
        "destination": {"type": "string", "description": "For change: where, or ''."},
        "getting_there": {"type": "string", "enum": list(GETTING_THERE)},
        "minder": {"type": "string", "description": "For change: who checks on it, or ''."},
        "sitter": {
            "type": "string",
            "enum": ["", "yes", "no"],
            "description": "For change: a pet sitter is coming (yes), or not (no), or ''.",
        },
        "animals_away": {
            "type": "array",
            "items": {"type": "string"},
            "description": "For change: animals staying elsewhere this trip ('the dog's at "
            "Jo's', 'the bird's boarding'), or [].",
        },
        "animals_home": {
            "type": "array",
            "items": {"type": "string"},
            "description": "For change: animals staying home after all, or [].",
        },
    },
)
async def trip_update(ctx: ToolContext, args: dict[str, Any]) -> str:
    trips = _trips(ctx)
    trip = trips.current()
    if trip is None:
        raise ToolFailed("There's no trip planned. plan_trip makes one.")
    action = str(args.get("action") or "change")
    if action == "cancel":
        trip = trips.cancel(trip)
        await trips.changed(trip)
        return f"Called off {trip.name}. Its readiness list is gone too."
    if action == "back_now":
        if trips.phase(trip) not in ("away", "leaving"):
            raise ToolFailed(f"{trip.name} hasn't started yet ({trips.describe(trip)}).")
        trip = await trips.back_now(trip)
        return f"Welcome back: {trip.name} is over."
    if action == "another_night":
        trip = trips.change(trip, back_on=trip.back_on + timedelta(days=1))
        await trips.changed(trip)
        return f"One more night. {trips.describe(trip)}"
    changes: dict[str, Any] = {}
    if leaves := _day(trips, str(args.get("leaves") or ""), "the day they leave"):
        changes["leaves_on"] = leaves
    if back := _day(trips, str(args.get("back") or ""), "the day back"):
        leaves_on = changes.get("leaves_on", trip.leaves_on)
        if back < leaves_on:  # "back Wednesday instead": the Wednesday after they leave
            back = trip_day(str(args["back"]), leaves_on) or back
        changes["back_on"] = back
    if leave_at := _time(str(args.get("leave_at") or ""), "the time they leave"):
        changes["leave_at"] = leave_at
    if home_at := _time(str(args.get("home_at") or ""), "the time they're home"):
        changes["home_at"] = home_at
    for key in ("destination", "minder"):
        if str(args.get(key) or "").strip():
            changes[key] = " ".join(str(args[key]).split())
    if str(args.get("getting_there") or "") in GETTING_THERE[1:]:
        changes["getting_there"] = str(args["getting_there"])
    if args.get("sitter") in ("yes", "no"):
        changes["sitter"] = args["sitter"] == "yes"
    going = list(args.get("going") or [])
    animals = [(str(a), False) for a in args.get("animals_away") or []]
    animals += [(str(a), True) for a in args.get("animals_home") or []]
    for animal, home in animals:  # VA9
        if trips.set_animal(trip, animal, home=home) is None:
            raise ToolFailed(
                f"Not changed: {animal!r} isn't on the pet-sitter checklist "
                f"({', '.join(trips.animals()) or 'no animals'})."
            )
    if not changes and not going and not animals:
        raise ToolFailed("Nothing to change: say what's different.")
    try:
        if changes:
            trip = trips.change(trip, **changes)
        if going:
            trip = trips.set_people(trip, members_named(ctx, going))
    except ValueError as exc:
        raise ToolFailed(f"Not changed: {exc}.") from exc
    await trips.changed(trip)
    return f"Changed. {trips.describe(trip)}"


@tool("show_trip", "The planned trip: days, who's going, and how getting ready is going.", {})
async def show_trip(ctx: ToolContext, args: dict[str, Any]) -> str:
    trips = _trips(ctx)
    trip = trips.current()
    if trip is None:
        return "No trip planned."
    lines = [trips.describe(trip)]
    for source in trips.show_lines:
        line = source(trip, ctx.member)
        if line:
            lines.append(line)
    return "\n".join(lines)


class TripsModule(Module):
    """VA1: trips away from home, and the vacation mode around them."""

    name = "trips"
    title = "Trips"
    group = TRIPS
    icon = icons.TRIPS
    actions = ("trip_groceries_off", "trip_vacuum")
    on_shared_screens = ("trip_groceries_off", "trip_vacuum")  # CH4
    summary = "Gets the house ready for a trip, keeps home chores quiet while you're away, "
    outside = STAYS_HOME
    sample = (
        Said("we're away the 10th to the 13th", me=True),
        Said(
            "Trip planned, the 10th to the 13th. Everyone's going, so the house will be "
            "empty. Is that right?"
        ),
        Said("yes, and a pet sitter's coming", me=True),
        Said("Welcome home. Nothing came up while you were away."),
    )
    summary += "and welcomes you back."
    aliases = ("vacation", "vacation mode", "away", "holiday", "travel", "getting away")
    tool_groups = (home_groups.TRIPS,)
    household = TripsSettings
    optional = ("tasks",)  # a getting-ready task says which trip it's for
    migrations = Path(__file__).parent / "trips_schema"
    ownership = own.tables(  # MG1
        {
            "sitter_ticks": own.HOUSEHOLD,
            "trip_animals": own.HOUSEHOLD,
            "trip_done": own.HOUSEHOLD,
            "trip_held": own.HOUSEHOLD,
            "trip_items": own.HOUSEHOLD,
            "trip_offers": own.local(),
            "trip_people": own.HOUSEHOLD,
            "trip_places": own.HOUSEHOLD,
            "trips": own.HOUSEHOLD,
        }
    )
    # VA1: `trip`, /trip and its buttons' replies; VA5: the leaving check; VA7: welcome home
    message_kinds = (
        MessageKind("trip", "neither"),
        MessageKind("trip_ready", "receptivity"),
        MessageKind("trip_home", "neither"),
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi.modules.web import MenuEntry
        from themi_home.trip_away import TripAway
        from themi_home.trip_food import TripFood
        from themi_home.trip_home import TripHome
        from themi_home.trip_leaving import TripLeaving
        from themi_home.trip_outside import TripOutside
        from themi_home.trip_ready import TripReady
        from themi_home.trip_supplies import TripSupplies
        from themi_home.trip_wall import TripWall
        from themi_home.web import trip_pages
        from themi_home.web.trip_wall_pages import wall_part

        ctx.web(
            trip_pages.routes,
            MenuEntry(
                trip_pages.PAGE,
                "Trips",
                "Getting ready, packing and the pet sitter's list",
                20,
                icons.TRIPS,
            ),
        )  # VA11
        trips = ctx.provide(Trips(ctx.services))
        trips.install()
        away = TripAway(ctx.services, trips)
        away.install()  # VA2
        ready = TripReady(ctx.services, trips)
        ready.install()  # VA3
        supplies = ctx.provide(TripSupplies(ctx.services, trips, ready))
        supplies.install()  # VA4
        TripLeaving(ctx.services, trips, ready, supplies).install()  # VA5
        food = ctx.provide(TripFood(ctx.services, trips, ready))
        food.install()  # VA6
        ctx.provide(TripHome(ctx.services, trips, away, food)).install()  # VA7
        outside = ctx.provide(TripOutside(ctx.services, trips, ready))
        outside.install()  # VA8
        ctx.periodic("trips.calendar", timedelta(hours=1), outside.offer)
        trip_wall = TripWall(ctx.services, trips, ready, supplies)  # VA9
        trip_wall.install()
        ctx.wall(wall_part(trip_wall))
        ctx.command("/trip", trips.command, "The trip you're planning")
        ctx.periodic("trips.tick", timedelta(minutes=10), trips.tick)
