"""Travel time and "time to get ready" (K4).

For an event with a place (not a video call, not all day, not at home), a heads-up comes
when it's time to start getting ready: "Dentist at 3, about 35 min with traffic: leave
around 2:20." It's worked out from:

- home: the family's address, found on the map once (`family_home`, the Family page);
- the event's place, found on the map once and remembered (`geocodes`);
- the drive: TomTom with live traffic, arriving at the start, when there's a key; else a
  rough estimate from the distance, which the message says;
- where it starts (F41d, bug #199): home, unless an event of theirs with a place ends 90
  minutes or less before, the same day ("Drop off kid at in-laws", then the appointment):
  then from there, "leave there around …". `drive_time` can also be told where from;
- the person's "getting ready takes" (default 15 minutes).

The `travel.heads_up` job (every 5 minutes) looks at the next day's events. A rough estimate
(no network) says when an event is close; then the drive is looked up properly, and when
"leave by" minus getting ready has come (up to `SLACK` early, F72a: then held in the outbox
until that moment), the message goes through the outbox (F38b, bug #191): quiet hours, busy
times, the daily limit and pauses don't hold it, it isn't counted, and one still unsent when
the event starts is dropped. One first seen after getting ready should have started says
"start getting ready now". One per event and start time, so a moved event gets a new one.
The person can switch it off. Told they're leaving (`say_leaving`, F108), there's none, nor a
card on the wall.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, ClassVar
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from themi import clock, region
from themi.accounts import Member
from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import TRAVEL_KIND, TRAVEL_MAP_KIND, Priority
from themi.connectors.airports import is_airport_name, named_airport
from themi.connectors.travel import (
    Place,
    Route,
    Spot,
    Station,
    TravelClient,
    TravelError,
    distance_km,
    estimate,
    walk_guess,
)
from themi.core.calendar_view import CalendarPreferences, Entry, sees_details
from themi.core.partner import EVERYONE, NotOne, around, named, who_is
from themi.core.prompts import as_data
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi.core.wording import and_list, untitled
from themi.energy.model import Load
from themi.localtime import to_local, to_utc_iso
from themi.standard.lists import name_key
from themi.standard.places import NOT_SURE_TEXT, Places, SavedPlace, day_label, named_place
from themi_google import keys
from themi_google.events import When, title_matches, when_words
from themi_google.route_stops import (
    CARPOOL,
    MAX_DETOUR,
    KeptStop,
    RouteStopSettings,
    StopKind,
    StopPrefs,
    as_kept,
    brand_list,
    choose_stations,
    is_generic,
    kept_from,
    kind_named,
    kind_of_named,
    named_part,
    stop_prefs,
)
from themi_google.walk_ins import WalkIns, spot

if TYPE_CHECKING:
    from themi.calendars import CalendarReader
    from themi.core.services import Services

log = logging.getLogger(__name__)
# EM5: load for the energy model
DRIVE_LOAD = 6.0  # driving there and back
PLACES_A_DAY = 3  # a day with this many events with places in it...
PLACES_LOAD = 6.0  # ...takes this off after the last one
PLACES_FOR = timedelta(hours=3)

LOOK_AHEAD = timedelta(hours=24)
AT_HOME_KM = 0.5  # closer than this is home: nothing to drive to
SAME_PLACE_KM = 0.1  # F81h: a said place this close to an event's place is that place
LEAVE_WORDS = {"leave", "leaving", "head", "heading", "time", "remind", "reminder", "drive"}
FAR_KM = 100  # a place named with no street or town found further away is checked first
MARGIN = timedelta(minutes=45)  # traffic can be worse than the estimate: look early
JOB_EVERY = timedelta(minutes=5)  # how often `travel.heads_up` runs
# Send a little early, never late (F38b): with the job every 5 minutes, a heads-up is queued
# at most this long before getting ready starts. It was 3 minutes, which let one come up to
# 2 minutes late.
SLACK = JOB_EVERY
RETRY_NOT_FOUND = timedelta(days=1)
LOOK_AHEAD_ON_REQUEST = timedelta(days=14)  # as far as calendars are read (K1)
# F41d (bug #199): an event with a place ending this soon before the next is where they'll
# drive from, not home.
BACK_TO_BACK = timedelta(minutes=90)
FROM_HOME = "home"  # F110b: a plan's origin when they said home over the event before
# F111a (bug #363): an event that is a flight. Its place is the airport it leaves from, and it
# ends somewhere else. "Pick up Mom, flight UA 1532" isn't one: they're at that place.
FLIGHT = re.compile(
    r"^\W*(?!(?i:meet|get|pick|collect|drop))(?i:(?:[\w'\u2019]+\s+)?flight)\b"
    r"(?=.*(?:\b(?i:to)\b|\b(?:[A-Z][A-Z0-9]|[0-9][A-Z])\s?-?\d{1,4}\b))"
)
LEAVES_FROM = re.compile(r"\bdrop\w*\b.*\boff\b|\bdrop-?off\b|^\W*fly\b", re.IGNORECASE)
STOP = timedelta(minutes=15)  # F41d: a drop-off or pick-up, at the stop
# F55a (reply 521): an arrive_by further before the start than this is a misreading.
MOST_NEAR = 3  # F101d: "which Safeway?": the nearest, and two more
# F101d: words that say someone's own place, or only a kind of place: not a name to look for
# near home, so a lesson at "school" isn't timed to some school.
NOT_A_NAME = re.compile(
    r"\b(?:house|home|apartment|apt|room|place|floor|online|zoom|phone|tbd|same|here|there)\b",
    re.IGNORECASE,
)
KINDS_OF_PLACE = frozenset(
    "the a an my our her his their new local school preschool daycare nursery work office dentist "
    "doctor doctors clinic hospital gym church temple park playground library store shop market "
    "grocery pharmacy bank restaurant cafe coffee pool beach airport station mall zoo museum vet "
    "salon studio theater theatre cinema center centre".split()
)
TRIP_KEPT = timedelta(hours=3)  # F101e: "give me a map link" is for a drive this recent
JUST_STARTED = timedelta(hours=1)  # F101c: still on the way to it, perhaps
LEAVING_SOON = timedelta(hours=2)  # F108: "I'm leaving" is for an event this soon after the drive
LONG_EVENT = timedelta(hours=2)  # F67b: long enough that arriving after the start is fine
EARLIEST = timedelta(hours=4)
NEAR = timedelta(minutes=1)  # WA1: an event still at the start its heads-up was for
# PW2, PW4: questions about parking come in the late morning, as any message would
ASK_FROM, ASK_UNTIL = time(10), time(13)
ASK_EVERY = timedelta(minutes=30)
ASK_AHEAD = timedelta(days=3)  # PW4: new places of the events this far ahead
PARKING_KIND = "parking_question"


@dataclass(frozen=True)
class Origin:
    """Where a drive starts: home (no `label`), a place they named, or the event before."""

    place: Place
    label: str = ""  # "Drop off kid at in-laws (790 La Para Ave)"; "" for home
    stop_start: datetime | None = None  # RS1: when the event before (a stop on the way) starts

    @property
    def words(self) -> str:
        return f"from {self.label}" if self.label else "from home"


@dataclass(frozen=True)
class Leaving:
    """WA1: a heads-up already sent, as the wall's countdown shows it. `title` is "" when the
    event's details are private to its person (K1)."""

    key: str
    member_ids: tuple[int, ...]
    names: tuple[str, ...]
    title: str
    starts_at: datetime
    leave_by: datetime
    ready_from: datetime
    drive_minutes: int
    traffic: bool
    stop_name: str = ""  # RS4: "Shell, Oak St", the stop on the way it was timed through
    stop_minutes: int = 0
    stop_noun: str = ""  # RS6: "gas"
    calendar_id: str = ""  # F70c: the calendar its event is on; "" for an old heads-up
    walk_minutes: int = 0  # PW1: parking, the walk in and settling, after the drive


@dataclass(frozen=True)
class Stop:
    """F41d: a stop on the way to an event ("drop off our kid at my in-laws before"), timed
    from the drives, and Themi's own lines on when to leave."""

    starts: datetime
    ends: datetime
    lines: tuple[str, ...]
    keys: tuple[str, ...]  # the leave times the lines name, for F41c
    card: int | None = None  # F109a: timed from an event whose card still waits for a yes


@dataclass(frozen=True)
class Unplaced:
    """F103d: the event a stop comes before has no place the map knows."""

    title: str


@dataclass(frozen=True)
class WalkIn:
    """PW1: the minutes between parking and being there, taken off the leave time after the
    drive: the place's parking and walk in, and the person's time to arrive and settle in."""

    place: int = 0
    settle: int = 0
    guess: bool = False  # PW3: the place's minutes are the map's guess

    @property
    def minutes(self) -> int:
        return self.place + self.settle

    @property
    def words(self) -> str:
        """ ", plus 11 to park, get in and settle" for a heads-up; "" for none."""
        if not self.minutes:
            return ""
        if self.place and self.settle:
            what = "to park, get in and settle"
        elif self.place:
            what = "to park and get in"
        else:
            what = "to settle in"
        return f", plus {self.minutes} {what}"

    def detail(self) -> str:
        """ ", 6 to park and walk in, 5 to settle" for drive_time's breakdown."""
        parts = []
        if self.place:
            guess = " (a guess from the map)" if self.guess else ""
            parts.append(f"{self.place} to park and walk in{guess}")
        if self.settle:
            parts.append(f"{self.settle} to settle")
        return "".join(f", {p}" for p in parts)


# F62b: "tutoring: 30" (also "tutoring 30 min", "tutoring = 30").
EARLY_LINE = re.compile(r"^\s*(.*?\w)\s*[:=-]?\s*(\d{1,3})\s*(?:m|mins?|minutes?)?\s*$", re.I)


def early_entries(lines: tuple[str, ...]) -> list[tuple[str, int]]:
    """F62b: the (words, minutes early) a member keeps, from their setting's lines."""
    found = []
    for line in lines:
        m = EARLY_LINE.match(line)
        if m:
            found.append((" ".join(m.group(1).split()), int(m.group(2))))
    return found


class TravelPreferences(Preferences):
    """CR7b1: "time to get ready" before events with a place (K4)."""

    module: ClassVar[str] = "travel"
    row_title: ClassVar[str] = "Getting there"
    row_order: ClassVar[int] = 20
    leave_heads_up: bool = setting(
        True, "Tell me when to start getting ready for things I have to drive to"
    )
    getting_ready_minutes: int = setting(15, "Getting ready takes", unit="minutes", low=0, high=120)
    arrive_settle_minutes: int = setting(
        0,
        "Time to arrive and settle in",
        "After parking and walking in, to get there with time to spare. It moves the time to "
        "leave; getting ready only moves when the heads-up comes.",
        unit="minutes",
        low=0,
        high=60,
    )  # PW1
    unknown_walk_minutes: int = setting(
        0,
        "Parking and walk-in when unknown",
        "For a place Themi knows nothing about yet. A place's own minutes, on the Places "
        "page, win.",
        unit="minutes",
        low=0,
        high=30,
    )  # PW2
    maps_link: bool = Field(
        default=True,
        title="Maps link when it's time to leave",
        description=(
            "After the heads-up to leave, the address on its own, with a button that opens "
            "Google Maps with the route."
        ),
    )  # F67c
    be_early_for: tuple[str, ...] = Field(
        (),
        title="Events I like to be early for",
        description="One per line: words in the event's name, then minutes early (tutoring: 30).",
    )

    @field_validator("be_early_for")
    @classmethod
    def _be_early_for(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        kept: dict[str, str] = {}
        for line in (v for v in value if v.strip()):
            m = EARLY_LINE.match(line)
            if m is None:
                raise ValueError(f"{line.strip()!r}: words, then minutes (tutoring: 30)")
            words, minutes = " ".join(m.group(1).split()), int(m.group(2))
            if not 0 <= minutes <= 120:
                raise ValueError("early is between 0 and 120 minutes")
            if minutes and name_key(words):
                kept[name_key(words)] = f"{words}: {minutes}"
            else:
                kept.pop(name_key(words), None)  # 0: not early for these any more
        return tuple(kept.values())

    # RS3: their own gas stops, for events on their own calendar; blank or 0: the family's
    gas_brands_preferred: tuple[str, ...] = Field(
        default=(), title="Gas brands I prefer", description="One per line; blank: the household's."
    )
    gas_brands_avoided: tuple[str, ...] = Field(
        default=(), title="Gas brands I avoid", description="One per line; blank: the household's."
    )
    minutes_at_the_pump: int = setting(
        0, "Minutes at the pump", "0: the household's.", unit="minutes", low=0, high=60
    )

    def said(self) -> str:
        return f"Getting ready takes {self.getting_ready_minutes} minutes"

    @field_validator("gas_brands_preferred", "gas_brands_avoided")
    @classmethod
    def _gas_brands(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return brand_list(value)

    @field_validator("minutes_at_the_pump")
    @classmethod
    def _pump(cls, value: int) -> int:
        if not 0 <= value <= 60:
            raise ValueError("between 0 and 60 minutes (0: the household's)")
        return value

    @field_validator("getting_ready_minutes")
    @classmethod
    def _getting_ready_minutes(cls, value: int) -> int:
        if not (0 <= value <= 120):
            raise ValueError("getting ready takes between 0 and 120 minutes")
        return value

    @field_validator("arrive_settle_minutes")
    @classmethod
    def _arrive_settle_minutes(cls, value: int) -> int:
        if not (0 <= value <= 60):
            raise ValueError("between 0 and 60 minutes to arrive and settle in")
        return value

    @field_validator("unknown_walk_minutes")
    @classmethod
    def _unknown_walk_minutes(cls, value: int) -> int:
        if not (0 <= value <= 30):
            raise ValueError("between 0 and 30 minutes for parking and the walk in")
        return value


class TravelHeadsUps:
    def __init__(self, services: Services, client: TravelClient) -> None:
        self.services = services
        self.client = client
        self.db = services.store.db
        self.walk_ins = WalkIns(self.db)  # PW2
        self._guess_failed: dict[str, datetime] = {}  # PW3: spot -> when the search failed
        # KL5: a child's time to get ready for an event she's going to (shoes, the car
        # seat, the bag), from the Little module: (minutes, words such as "to start shoes")
        self.child_ready: list[Callable[[Entry], tuple[int, str]]] = []
        # KS7: a child's activity with a driver. `drives` says False when someone else
        # drives this person's event (no heads-up, so no driving on their day); `stops` gives
        # a stop on the way kept with it (a carpool pick-up); `with_child` names the child an
        # event is for, to tag the driving with her.
        self.drives: list[Callable[[Member, Entry], bool | None]] = []
        self._trips: dict[int, Trip] = {}  # F101e: the last drive each was told about
        self.stops: list[Callable[[Member, Entry], KeptStop | None]] = []
        self.with_child: list[Callable[[str], str | None]] = []
        # FL3: what another module adds to a person's events, for heads-ups, the leave card
        # and the drive's load alone (a flight's pickup: `source` "flight:N"), each
        # (member, start, end) -> entries; nothing else in Themi reads them.
        self.extra_entries: list[Callable[[Member, datetime, datetime], list[Entry]]] = []
        # FL3: an event's walk-in when its module knows better (meeting at the curb: none)
        self.walk_ins_for: list[Callable[[Member, Entry], WalkIn | None]] = []
        # FL3: a line after the heads-up's own ("the cell phone lot is 4 minutes away")
        self.notes: list[Callable[[Member, Entry], str]] = []
        # FL3: events whose drive's load another module gives (it moves with a flight before
        # any heads-up), by `event_key`: the heads-up's rows don't count it twice
        self.loaded_elsewhere: list[Callable[[str], bool]] = []

    def _calendars(self) -> _WithExtras | None:
        """The calendar reader, with what modules add (FL3)."""
        reader = self.services.maybe(keys.calendars)
        if reader is None:
            return None
        return _WithExtras(reader, self.extra_entries)

    @classmethod
    def event_key(cls, entry: Entry) -> str:
        """The key heads-ups are kept by (title and place), for another module (FL3)."""
        return cls._event_key(entry)

    def driven_by_someone_else(self, member: Member, entry: Entry) -> bool:
        """KS7: another adult drives her to this one."""
        return any(hook(member, entry) is False for hook in self.drives)

    def _child_of(self, title: str) -> str | None:
        return next((n for hook in self.with_child if (n := hook(title))), None)

    def install(self) -> None:
        self.services.provide(keys.travel, self)
        self.services.tools.register(drive_time)
        self.services.tools.register(set_event_early)  # F62b
        self.services.tools.register(set_time_to_settle)  # PW1
        self.services.tools.register(open_in_maps)  # F101e
        self.services.tools.register(say_leaving)  # F108
        self.services.tools.register(show_leave_card)  # F110b
        self.services.tools.register(set_place_parking)  # PW2
        self.services.outbox.refreshers[TRAVEL_KIND] = self._as_it_stands
        self.services.outbox.refreshers[PARKING_KIND] = self._parking_as_it_stands  # F82d
        self.services.text_handlers.append(self.on_parking_answer)  # F82e

    def _as_it_stands(self, member: Member, row: dict[str, Any]) -> str:
        """F49b (bugs #227, #228): a heads-up that couldn't go out until after its leave
        time (Telegram unreachable) says to head out now, not a time already gone."""
        found = LEAVE_AROUND.search(row["text"])
        if found is None or not row["expires_at"]:
            return str(row["text"])
        tz = self._tz()
        day = datetime.fromisoformat(row["expires_at"]).astimezone(tz).date()
        hour = int(found["hour"])  # with no am or pm it was said on a 24-hour clock
        if found["half"]:
            hour = hour % 12 + (12 if found["half"] == "pm" else 0)
        leave = time(hour, int(found["minute"] or 0))
        if clock.now() < datetime.combine(day, leave, tzinfo=tz):
            return str(row["text"])
        return f"{row['text'][: found.start()]}time to head out{row['text'][found.end() :]}"

    # ----- home -----------------------------------------------------------------------------

    def home(self) -> tuple[str, Place] | None:
        row = self.db.one("SELECT * FROM family_home WHERE id = 1")
        return (row["address"], Place(row["lat"], row["lon"])) if row else None

    async def set_home(self, address: str) -> Place | None:
        """Find the address on the map and keep it; None if it can't be found."""
        address = " ".join(address.split())[:200]
        place = await self.client.geocode(address) if address else None
        if place is None:
            return None
        self.db.execute("DELETE FROM geocodes WHERE query_key LIKE '~%'")  # F101d: near home
        self.db.execute(
            "INSERT INTO family_home (id, address, lat, lon, set_at) VALUES (1, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET address = excluded.address, lat = excluded.lat, "
            "lon = excluded.lon, set_at = excluded.set_at",
            (address, place.lat, place.lon, to_utc_iso(clock.now())),
        )
        return place

    # ----- the job --------------------------------------------------------------------------

    # ----- the energy model's load and the away state (EM5) ----------------------------

    def loads(self, member: Member, start: datetime, end: datetime) -> list[Load]:
        """Driving there (leave-by to the start), driving home (the event's end, for the
        same drive), and the evening after a day with three or more places in it."""
        found: list[Load] = []
        rows = self.db.query(
            "SELECT event_id, starts_at, leave_by, drive_minutes, title FROM travel_headsups "
            "WHERE member_id = ? AND leave_by IS NOT NULL AND leave_by < ? AND starts_at > ?",
            (member.id, to_utc_iso(end + timedelta(days=1)), to_utc_iso(start - timedelta(days=1))),
        )
        reader = self._calendars()
        entries = (
            reader.entries(member, start - timedelta(days=1), end + timedelta(days=1))
            if reader is not None
            else []
        )
        ends = {e.starts_at: e.ends_at for e in entries if e.location}  # by start: the key
        for row in rows:
            if any(hook(row["event_id"]) for hook in self.loaded_elsewhere):
                continue  # FL3: its module gives this drive's load
            leave, arrive = (datetime.fromisoformat(row["leave_by"]),
                             datetime.fromisoformat(row["starts_at"]))  # fmt: skip
            her = self._child_of(row["title"] or "")  # KS7: tagged with her
            tag = f" (with {her})" if her else ""
            found.append(Load(leave, arrive, DRIVE_LOAD, f"driving there{tag}"))
            home_at = ends.get(arrive)
            if home_at is not None and row["drive_minutes"]:
                back = home_at + timedelta(minutes=row["drive_minutes"])
                found.append(Load(home_at, back, DRIVE_LOAD, f"driving home{tag}"))
        by_day: dict[date, list[datetime]] = {}
        for entry in entries:
            if entry.location and not entry.all_day and not entry.video:
                day = to_local(entry.starts_at, self._tz_name()).date()
                by_day.setdefault(day, []).append(entry.ends_at)
        for day_ends in by_day.values():
            if len(day_ends) >= PLACES_A_DAY:
                last = max(day_ends)
                found.append(Load(last, last + PLACES_FOR, PLACES_LOAD, "a day out and about"))
        return [x for x in found if x.end > start and x.start < end]

    def mark_away(self, now: datetime) -> None:
        """A trip (an all-day event somewhere, not at home) is the `away` state while it
        lasts: capacity as usual, but those days teach the baseline nothing."""
        reader = self._calendars()
        if reader is None:
            return
        for member in self.services.store.list_members():
            trips = [
                e for e in reader.entries(member, now, now + timedelta(seconds=1))
                if e.all_day and e.location and not e.video and e.plans
            ]  # fmt: skip
            if trips:
                until = max(e.ends_at for e in trips)
                self.services.energy.state(member, "away", True, until=until, reason="a trip")

    def _tz_name(self) -> str:
        family = self.services.store.get_family()
        return family.timezone if family else "UTC"

    async def heads_up(self) -> int:
        """Scheduler job: send the heads-ups that are due. Returns how many went."""
        self.mark_away(clock.now())  # EM5
        found = self.home()
        reader = self._calendars()
        if found is None or reader is None:
            return 0
        _, home = found
        now = clock.now()
        sent = 0
        for member in self.services.store.list_members():
            if (
                not self.services.store.preferences(member.id, TravelPreferences).leave_heads_up
                or not member.reachable
            ):
                continue
            for entry in reader.entries(member, now, now + LOOK_AHEAD):
                if not entry.plans:
                    continue  # IN10a: a school's calendar, just to see
                if self.driven_by_someone_else(member, entry):
                    continue  # KS7: her activity, and someone else is driving
                if await self._consider(member, entry, home, now):
                    sent += 1
        return sent

    async def _consider(
        self, member: Member, entry: Entry, home: Place, now: datetime, asked: bool = False
    ) -> bool:
        """Send the heads-up for `entry` if it's time. F110b: `asked` (they asked for the card)
        sends it now, getting ready from now."""
        if entry.all_day or entry.video or not entry.location:
            return False
        if entry.starts_at <= now and self._plan(member, entry)[1] >= 0:
            return False  # F67b: under way, unless they said they'd get there later
        if self._sent(member, entry):
            return False
        ready = self._getting_ready(member)
        address = self.address_for(member, entry.location)
        place = await self._place(address) if address else None
        if place is None or distance_km(home, place) < AT_HOME_KM:
            return False
        if self._too_far(address or "", home, place) is not None:
            return False
        start, lost, arrive = await self._planned_start(member, entry, home)
        if arrive <= now:
            return False  # F55a: when they wanted to be there has gone; the reply said so
        stop = self.kept_stop(member, entry)  # RS4: through it, plus the minutes there
        at_stop = timedelta(minutes=stop.minutes if stop else 0)
        walk = self.walk_in(member, entry, place)  # PW1: parking, the walk in, settling
        rough = timedelta(minutes=estimate(start.place, place).minutes + walk.minutes) + at_stop
        if now < arrive - rough - ready - MARGIN and not asked:
            return False  # not close yet: no lookup
        await self.guess_parking(place, entry.location or "")  # PW3: once per place
        walk = self.walk_in(member, entry, place)
        route = await self._route(start.place, place, arrive, stop.place if stop else None)
        leave_by = arrive - timedelta(minutes=route.minutes + walk.minutes) - at_stop
        ready = self._ready_for(member, start, leave_by, entry)
        if now < leave_by - ready - SLACK and not asked:
            return False
        await self._send(
            member, entry, route.minutes, route.traffic, leave_by, now, start, lost, arrive,
            stop, address or "", walk, asked,
        )  # fmt: skip
        return True

    def walk_in(self, owner: Member, entry: Entry, place: Place | None) -> WalkIn:
        """PW1: the minutes between parking at `entry`'s place and being there. The time to
        settle is its person's, or on a family-calendar event the largest among everyone it
        goes to, so they all leave together. PW2: the place's parking and walk in, said or
        guessed; else the person's (the largest's) own default. No lookups: what's kept."""
        for hook in self.walk_ins_for:  # FL3
            if (given := hook(owner, entry)) is not None:
                return given
        prefs = [
            self.services.store.preferences(m.id, TravelPreferences)
            for m in self._going(owner, entry)
        ]
        settle = max(p.arrive_settle_minutes for p in prefs)
        known = self.walk_ins.known(place) if place is not None else None
        if known is not None and known.minutes is not None:
            return WalkIn(known.minutes, settle, guess=known.source == "estimate")
        return WalkIn(max(p.unknown_walk_minutes for p in prefs), settle)

    def _going(self, owner: Member, entry: Entry) -> list[Member]:
        """`owner`, and on a family-calendar event everyone else whose calendar has it and who
        gets heads-ups (who it goes to)."""
        if not self.on_family_calendar(entry):
            return [owner]
        reader = self._calendars()
        going = [owner]
        key = self._event_key(entry)
        for member in self.services.store.list_members():
            if member.id == owner.id or reader is None or not member.reachable:
                continue
            if not self.services.store.preferences(member.id, TravelPreferences).leave_heads_up:
                continue
            if any(
                self._event_key(e) == key and e.starts_at == entry.starts_at
                for e in reader.entries(member, entry.starts_at - NEAR, entry.starts_at + NEAR)
            ):
                going.append(member)
        return going

    def _getting_ready(self, member: Member) -> timedelta:
        return timedelta(
            minutes=self.services.store.preferences(
                member.id, TravelPreferences
            ).getting_ready_minutes
        )

    def her_ready(self, entry: Entry | None) -> tuple[int, str]:
        """KL5: the most any child going to it needs to get ready, and what for."""
        if entry is None:
            return 0, ""
        found = [hook(entry) for hook in self.child_ready]
        return max(found, default=(0, ""), key=lambda f: f[0])

    def _ready_for(
        self, member: Member, start: Origin | None, leave_by: datetime, entry: Entry | None = None
    ) -> timedelta:
        """How long before leave-by the heads-up comes. RS1: for a drive from a stop on the way
        (the event before), never before that stop starts: they got ready before leaving home,
        and a heads-up while they're still driving to the stop is of no use. KL5: plus her
        time to get ready, for an event she's going to."""
        ready = self._getting_ready(member) + timedelta(minutes=self.her_ready(entry)[0])
        if start is None or start.stop_start is None:
            return ready
        return max(min(ready, leave_by - start.stop_start), timedelta(0))

    async def _planned_start(
        self, member: Member, entry: Entry, home: Place
    ) -> tuple[Origin, str, datetime]:
        """Where the drive starts, the place they'd said if it's no longer found, and when to
        be there: what they said for the event (F46c, F46d), else the event just before,
        else home, for its start."""
        kept, early = self._plan_or_place(member, entry)
        start: Origin | None = None
        lost = ""
        if kept:
            said = await self._named_origin(member, kept, entry.starts_at)
            start, lost = (said, "") if isinstance(said, Origin) else (None, kept)
        start = start or await self._before(member, entry) or Origin(home)  # F41d
        return start, lost, entry.starts_at - timedelta(minutes=early)

    async def heads_up_at(self, member: Member, text: str, day: date) -> datetime | None:
        """F46d (bug #219): when the heads-up to get ready comes for an event of theirs that
        day that `text` names (its title's or place's words), or None."""
        found = self.home()
        reader = self._calendars()
        prefs = self.services.store.preferences(member.id, TravelPreferences)
        if found is None or reader is None or not prefs.leave_heads_up:
            return None
        said = {w for w in name_key(text).split() if len(w) > 3 and w not in LEAVE_WORDS}
        tz = self._tz()
        start_of_day = datetime(day.year, day.month, day.day, tzinfo=tz)
        now = clock.now()
        for entry in reader.entries(member, start_of_day, start_of_day + timedelta(days=1)):
            if entry.all_day or entry.video or not entry.location or entry.starts_at <= now:
                continue
            if not said & set(name_key(f"{entry.title} {entry.location}").split()):
                continue
            place = await self._event_place(member, entry, found[1])
            if isinstance(place, str):
                continue
            start, _, arrive = await self._planned_start(member, entry, found[1])
            stop = self.kept_stop(member, entry)
            route = await self._route(start.place, place, arrive, stop.place if stop else None)
            await self.guess_parking(place, entry.location or "")  # PW3
            walk = self.walk_in(member, entry, place)  # PW1
            leave_by = arrive - timedelta(
                minutes=route.minutes + (stop.minutes if stop else 0) + walk.minutes
            )
            return leave_by - timedelta(minutes=prefs.getting_ready_minutes)
        return None

    async def _send(
        self, member: Member, entry: Entry, minutes: int, traffic: bool, leave_by: datetime,
        now: datetime, start: Origin | None = None, lost: str = "",
        arrive: datetime | None = None, stop: KeptStop | None = None, address: str = "",
        walk: WalkIn | None = None, asked: bool = False,
    ) -> None:  # fmt: skip
        tz = self._tz()
        walk = walk or WalkIn()
        how = "with traffic" if traffic else "(a rough guess, without traffic)"
        if stop is not None:
            how += f" {stop.words}"  # RS4: "with traffic plus gas at the Shell on Oak St"
        how += walk.words  # PW1: ", plus 11 to park and get in"
        there = " there" if start is not None and start.label else ""
        ready = self._ready_for(member, start, leave_by, entry)
        away = start is not None and start.stop_start is not None
        when = (
            f"leave{there} around {_clock(leave_by.astimezone(tz))}"
            if leave_by > now
            else "time to head out"
        )
        her_minutes, her_words = self.her_ready(entry)
        if her_minutes and leave_by > now:  # KL5: "(8:10 to start shoes)"
            begin = leave_by - timedelta(minutes=her_minutes)
            when += f" ({_clock(begin.astimezone(tz))} {her_words})"
        if leave_by > now and now > leave_by - ready and not away:
            # F38b: first seen after getting ready should have started (Themi restarted, the
            # event just added): it still goes at once, and says so.
            when += ", so start getting ready now"
        drive = f"{_duration(minutes)} {how}"
        if start is not None and start.label:  # F41d: from the event before
            drive = f"{_duration(minutes)} {start.words} {how}"
        elif lost:  # F46c: where they said wasn't found now
            drive = f"{_duration(minutes)} from home ({_the(lost)} wasn't found) {how}"
        # F72a (bug #312): the job may find it up to a run early; the message is held until
        # getting ready starts, so it and the wall's card come together and the card counts
        # down exactly getting ready. A late one (F38b) goes at once.
        ready_at = leave_by - ready
        if asked and ready_at > now:  # F110b: the card they asked for is up now
            ready_at = now
        hold = ready_at if ready_at > now else None
        there_by = (
            self._arrival(entry, arrive, self._early_why(member, entry, arrive))
            if arrive is not None
            else ""
        )  # F46d, F67b
        text = (
            f"{opening(entry.title)} at {_clock(entry.starts_at.astimezone(tz))}{there_by}, about "
            f"{drive}: {when}."
        )
        text += "".join(f" {note}" for hook in self.notes if (note := hook(member, entry)))
        self.db.execute(
            "INSERT INTO travel_headsups (member_id, event_id, starts_at, sent_at, leave_by, "
            "ready_from, drive_minutes, traffic, title, away, stop_name, stop_kind, "
            "stop_minutes, calendar_id, walk_minutes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                member.id,
                self._event_key(entry),
                to_utc_iso(entry.starts_at),
                to_utc_iso(now),
                to_utc_iso(leave_by),
                # F70a, F72a: the wall's card starts when getting ready does, with the
                # message (held till then); a late one (F38b) keeps its getting-ready time
                to_utc_iso(ready_at),
                minutes,
                int(traffic),
                entry.title,
                int(away),
                stop.short if stop else "",
                stop.kind if stop else "",
                stop.minutes if stop else 0,
                entry.calendar_id,  # F70c: the card's colour and name
                walk.minutes,  # PW1
            ),
        )  # fmt: skip  (WA1: the wall's countdown reads these)
        await self.services.outbox.send(
            member,
            text,
            priority=Priority.NORMAL,
            kind=TRAVEL_KIND,  # F38b: breaks through quiet hours, busy times, limits, pauses
            # still waiting at the start (an outage): of no use then; F67b: or when they
            # said they'd get there, after the start of a long event
            expires=max(entry.starts_at, arrive) if arrive is not None else entry.starts_at,
            dedupe_key=self._dedupe_key(member, entry),
            not_before=hold,
        )
        if address and not entry.video:
            await self._send_address(member, entry, address, start, stop, arrive, hold)

    async def _send_address(
        self, member: Member, entry: Entry, address: str, start: Origin | None,
        stop: KeptStop | None, arrive: datetime | None, hold: datetime | None = None,
    ) -> None:  # fmt: skip
        """F67c (idea #301): the address alone, so a long press copies just it, with a button
        that opens Google Maps with the drive (through the stop, from where they start)."""
        if not self.services.store.preferences(member.id, TravelPreferences).maps_link:
            return
        origin = (start.place.lat, start.place.lon) if start is not None and start.label else None
        near = await self.nearest(address)
        if near is not None:  # F101d: the one the drive was timed to
            address = f"{near.name}, {near.address}"
        link = maps_link(
            address, stop=f"{stop.name}, {stop.address}" if stop else "", origin=origin
        )
        await self.services.outbox.send(
            member,
            address,
            priority=Priority.NORMAL,
            buttons=(Button(MAPS_LABEL, "maps_open", url=link),),
            kind=TRAVEL_MAP_KIND,
            expires=max(entry.starts_at, arrive) if arrive is not None else entry.starts_at,
            dedupe_key=f"{self._dedupe_key(member, entry)}-maps",
            link_preview=False,
            not_before=hold,  # F72a: with the heads-up
        )

    # ----- WA1: the wall's countdown ---------------------------------------------------

    def leavings(self, now: datetime) -> list[Leaving]:
        """The heads-ups sent for events not started yet (or, F67b, arrived at late and not
        left for yet), as the wall's leave card reads them:
        what each worked out when it went (the wall never looks a drive up). One per event,
        with everyone it went to; gone when the event has moved or gone from the calendar, or
        the person has switched heads-ups off. Soonest leave-by first."""
        reader = self._calendars()
        if reader is None:
            return []
        rows = self.db.query(
            "SELECT * FROM travel_headsups WHERE leave_by IS NOT NULL AND left_at IS NULL "
            "AND (starts_at > ? OR leave_by > ?) AND away = 0 ORDER BY leave_by, member_id",
            (to_utc_iso(now), to_utc_iso(now)),  # F67b: a late arrival's, until its leave time
        )
        found: dict[tuple[str, str], Leaving] = {}
        for row in rows:
            member = self.services.store.get_member(row["member_id"])
            if not self._still_on(member, row):
                continue
            if not self.services.store.preferences(member.id, TravelPreferences).leave_heads_up:
                continue
            shares = self.services.store.preferences(member.id, CalendarPreferences).wall_details
            key = (row["event_id"], row["starts_at"])
            if key in found:  # the same event, sent to both of them
                was = found[key]
                title = was.title or (row["title"] if shares else "")
                found[key] = replace(was, names=(*was.names, member.name), title=title)
                continue
            found[key] = Leaving(
                key=f"{row['event_id']}@{row['starts_at']}",
                member_ids=(member.id,),
                names=(member.name,),
                title=row["title"] if shares else "",
                starts_at=datetime.fromisoformat(row["starts_at"]),
                leave_by=datetime.fromisoformat(row["leave_by"]),
                ready_from=datetime.fromisoformat(row["ready_from"]),
                drive_minutes=int(row["drive_minutes"] or 0),
                traffic=bool(row["traffic"]),
                stop_name=str(row["stop_name"] or ""),
                stop_minutes=int(row["stop_minutes"] or 0),
                stop_noun=_noun(str(row["stop_kind"] or "")),
                calendar_id=str(row["calendar_id"] or ""),
                walk_minutes=int(row["walk_minutes"] or 0),
            )
        return sorted(found.values(), key=lambda leaving: leaving.leave_by)

    def _still_on(self, member: Member, row: dict[str, Any]) -> bool:
        reader = self._calendars()
        if reader is None:
            return False
        starts = datetime.fromisoformat(row["starts_at"])
        return any(
            self._event_key(e) == row["event_id"] and e.starts_at == starts
            for e in reader.entries(member, starts - NEAR, starts + NEAR)
        )

    def _early_why(self, member: Member, entry: Entry, arrive: datetime) -> str:
        """F62b: " (30 min early for tutoring)" when their "be early for" set the time."""
        minutes, words = self.early_by_title(member, entry)
        if not words or entry.starts_at - arrive != timedelta(minutes=minutes):
            return ""
        if self._planned_early(member, entry):
            return ""
        return f" ({minutes} min early for {words})"

    def _dedupe_key(self, member: Member, entry: Entry) -> str:
        """One heads-up per event, start time and plan (F55a: a changed plan's isn't a
        duplicate of the one that went for the old plan)."""
        key = f"travel-{member.id}-{self._event_key(entry)}-{to_utc_iso(entry.starts_at)}"
        origin, early = self._plan_or_place(member, entry)
        if origin or early:
            key += f"-{early}-{name_key(origin)}"
        stop = self.kept_stop(member, entry)
        if stop is not None:  # RS4: the drive through a stop isn't the one without it
            key += f"-via-{name_key(stop.short)}"
        elif self._stop_skipped(member, entry):
            key += "-direct"  # nor is the drive after the stop was taken off again
        return key[:300]

    def _stop_skipped(self, member: Member, entry: Entry) -> bool:
        key, day = self._plan_key(entry)
        return bool(
            self.db.one(
                "SELECT 1 FROM travel_plans WHERE event_key = ? AND day = ? "
                "AND stop_kind = 'none' AND (member_id = ? OR ?)",
                (key, day, member.id, int(self.on_family_calendar(entry))),
            )
        )

    def rough_drive(self, member: Member, entry: Entry) -> int | None:
        """DC3: about how many minutes' drive an event is from home, from places already
        found on the map and the distance alone (no lookup, no traffic), for the day card's
        "leave around" lead-in. None for an event at home, by video, too far, or at a place
        not found yet."""
        if entry.all_day or entry.video or not entry.location:
            return None
        found = self.home()
        address = self.address_for(member, entry.location)
        if found is None or not address:
            return None
        place = self._known(address)
        if place is None:
            return None
        home = found[1]
        if distance_km(home, place) < AT_HOME_KM or self._too_far(address, home, place):
            return None
        return estimate(home, place).minutes

    def rough_lead(self, member: Member, entry: Entry) -> int | None:
        """PW1: `rough_drive` and the walk-in after it: about how long before the start to
        leave, for the day card and the wall's "leave around". No lookups."""
        drive = self.rough_drive(member, entry)
        if drive is None:
            return None
        address = self.address_for(member, entry.location) or ""
        place = self._known(address)
        return drive + self.walk_in(member, entry, place).minutes

    # ----- on request (K4b) ------------------------------------------------------------------

    def just_started(self, viewer: Member, words: str) -> tuple[Member, Entry] | None:
        """F101c: an event with these words that began in the last hour, latest first."""
        reader = self._calendars()
        if reader is None:
            return None
        now = clock.now()
        found = [
            (owner, entry)
            for owner in reader.visible_to(viewer)
            for entry in reader.entries(owner, now - JUST_STARTED, now)
            if not entry.all_day
            and now - JUST_STARTED <= entry.starts_at <= now
            and title_matches(words, entry.title)
        ]
        return max(found, key=lambda f: (f[1].starts_at, f[0].id == viewer.id), default=None)

    def began(self, entry: Entry) -> str:
        return f"{entry.title} started at {_clock(entry.starts_at.astimezone(self._tz()))}"

    def stop_line(self, owner: Member, entry: Entry) -> str:
        """F101c: the kept stop, whole ("what's the address for the gas station?"), or ''."""
        stop = self.kept_stop(owner, entry)
        if stop is None:
            return ""
        return f"Stop on the way, kept with it: {_noun(stop.kind)} at {stop.name}, {stop.address}"

    def next_event(
        self, viewer: Member, words: str, *, waiting: bool = False
    ) -> tuple[Member, Entry] | None:
        """The soonest upcoming event, among those this person may see, whose title has all
        these words. F67d (reply 659): or a long one under way (`LONG_EVENT`, people come and
        go), unless one with those words is still to start today. `waiting` (F109a): one on
        a card of theirs, not answered yet, too."""
        reader = self._calendars()
        if reader is None:
            return None
        now = clock.now()
        found = [
            (owner, entry)
            for owner in reader.visible_to(viewer)
            for entry in reader.entries(owner, now, now + LOOK_AHEAD_ON_REQUEST)
            if title_matches(words, entry.title)
            and (entry.starts_at > now or (not entry.all_day and self._under_way(entry, now)))
        ]
        events = self.services.maybe(keys.events) if waiting else None
        if events is not None:
            found += [(viewer, e) for e in events.waiting(viewer) if title_matches(words, e.title)]
        upcoming = [f for f in found if f[1].starts_at > now]
        today = now.astimezone(self._tz()).date()
        if upcoming and (
            len(upcoming) == len(found)
            or min(f[1].starts_at for f in upcoming).astimezone(self._tz()).date() == today
        ):
            found = upcoming
        return min(found, key=lambda f: f[1].starts_at) if found else None

    async def leave_today(self, viewer: Member, owner: Member, words: str = "") -> str:
        """F73c (reply 682): when `owner` leaves next today, read as the leave heads-ups read
        it (their own calendar, private or not), for `viewer`. A private calendar gives the
        times and no details, as the wall's leave card does. The heads-up's own times when
        it's been worked out; else worked out now. Nothing is sent or kept. `words` pick the
        event only when `viewer` may see its title."""
        found = self.home()
        reader = self._calendars()
        if found is None or reader is None:
            raise TravelError("there's no home address yet (/family on the website)")
        home = found[1]
        shares = sees_details(self.services.store, viewer, owner)
        now, tz = clock.now(), self._tz()
        end_of_day = datetime.combine(now.astimezone(tz).date() + timedelta(days=1), time(), tz)
        entries = sorted(
            (
                e for e in reader.entries(owner, now, end_of_day)
                if not e.all_day and not e.video and e.location and e.starts_at > now
            ),
            key=lambda e: e.starts_at,
        )  # fmt: skip
        if shares and name_key(words):
            entries = [e for e in entries if title_matches(words, e.title)] or entries
        who = "You" if owner.id == viewer.id else owner.name
        for entry in entries:
            row = self.db.one(
                "SELECT * FROM travel_headsups WHERE member_id = ? AND event_id = ? "
                "AND starts_at = ? AND leave_by IS NOT NULL",
                (owner.id, self._event_key(entry), to_utc_iso(entry.starts_at)),
            )
            if row is not None:
                leave_by = datetime.fromisoformat(row["leave_by"])
                drive, walk = int(row["drive_minutes"]), int(row["walk_minutes"] or 0)
                traffic = bool(row["traffic"])
            else:
                place = await self._event_place(owner, entry, home)
                if isinstance(place, str) or distance_km(home, place) < AT_HOME_KM:
                    continue
                start, _, arrive = await self._planned_start(owner, entry, home)
                stop = self.kept_stop(owner, entry)
                route = await self._route(start.place, place, arrive, stop.place if stop else None)
                walk_in = self.walk_in(owner, entry, place)
                drive, walk, traffic = route.minutes, walk_in.minutes, route.traffic
                leave_by = arrive - timedelta(minutes=drive + (stop.minutes if stop else 0) + walk)
            starts = _clock(entry.starts_at.astimezone(tz))
            what = f"{entry.title} at {starts}" if shares else f"something at {starts}"
            how = f"{_duration(drive)} drive" + ("" if traffic else ", a rough guess")
            if walk:
                how += f", plus {walk} to park and get in"
            if row is not None and row["left_at"]:  # F108
                left = _clock(datetime.fromisoformat(row["left_at"]).astimezone(tz))
                line = f"{who} left at {left} for {what} ({how})"
            elif leave_by > now:
                verb = "leave" if who == "You" else "leaves"
                line = f"{who} {verb} by {_clock(leave_by.astimezone(tz))} for {what} ({how})"
            else:
                line = f"{who} should be on the way now, for {what} ({how})"
            if not shares:
                line += f"; {owner.name}'s calendar details are private"
            return line + "."
        if owner.id == viewer.id:
            return "You have nothing to leave for today that I can see."
        return f"{owner.name} has nothing to leave for today that I can see."

    @staticmethod
    def _under_way(entry: Entry, now: datetime) -> bool:
        """F67d: started, not ended, and long enough to arrive at after the start."""
        return entry.starts_at <= now < entry.ends_at and (
            entry.ends_at - entry.starts_at >= LONG_EVENT
        )

    def when_there(self, owner: Member, entry: Entry) -> tuple[str, str] | None:
        """F67d: an event under way with no later arrival kept can't be timed to its start:
        what to ask instead (the tool's words, Themi's question)."""
        now = clock.now()
        if entry.starts_at > now or self._plan(owner, entry)[1] < 0:
            return None
        tz = self._tz()
        start, end = _clock(entry.starts_at.astimezone(tz)), _clock(entry.ends_at.astimezone(tz))
        return (
            f"It started at {start} and runs to {end}, so there's no start to time the drive "
            "to. Ask when they want to be there, then drive_time with arrive_by. Nothing was "
            "changed.",
            f"{opening(entry.title)} started at {start} and runs to {end}. When do you want to "
            "be there?",
        )

    def event_at(self, viewer: Member, address: str) -> tuple[Member, Entry] | str | None:
        """F67d (reply 659): the event today at this address (one under way or still to
        come), so a drive there with a stop or an arrival is that event's. Several: why."""
        reader = self._calendars()
        wanted = self.address_for(viewer, address)
        if reader is None or wanted is None:
            return None
        now = clock.now()
        tz = self._tz()
        end_of_day = datetime.combine(now.astimezone(tz).date() + timedelta(days=1), time(), tz)
        found = [
            (owner, entry)
            for owner in reader.visible_to(viewer)
            for entry in reader.entries(owner, now, end_of_day)
            if not entry.all_day
            and not entry.video
            and entry.location
            and (entry.starts_at > now or self._under_way(entry, now))
            and name_key(self.address_for(owner, entry.location) or "") == name_key(wanted)
        ]
        if len(found) > 1:
            names = " and ".join(f"'{e.title}'" for _, e in found)
            return f"Two events today are there ({names}): drive_time with the event's words."
        return found[0] if found else None

    async def drive_to_event(
        self, viewer: Member, owner: Member, entry: Entry, ctx: ToolContext | None = None,
        start_from: str = "", address: str = "", arrive_by: str = "",
    ) -> str:  # fmt: skip
        """The drive to `entry`, for the model. With `ctx` (the drive_time tool), the leave
        line is also said by Themi itself, word for word (F41c, bug #199: the model cut
        "leave around 12:43 pm, and start getting ready around 12:28 pm" to "Leave at
        12:43 PM.", and then said it again after the plan had changed). `address`: where it
        is, as they said; it wins over the event's place (F46b, bug #217). `arrive_by`
        ("18:15"): when they want to be there, before it starts (F46d, bug #219). Where they
        leave from and when they want to be there are kept with the event (F46c)."""
        found = self.home()
        if found is None:
            raise TravelError("there's no home address yet (/family on the website)")
        tz = self._tz()
        whose = "" if owner.id == viewer.id else f"{owner.name}: "
        when = when_words(When(entry.starts_at, entry.ends_at, entry.all_day), tz)
        line = f"{whose}{entry.title}, {when}" + (
            f" (at {entry.location})" if entry.location else ""
        )
        if entry.video:
            return as_data("calendars", line) + "\nThat one is a video call: no drive."
        own = await self._event_place(owner, entry, found[1])
        note = ""
        if address and start_from and self._same_place(viewer, address, start_from):
            address = ""  # F59b (reply 549): where they leave from isn't where they're going
        if address:
            given = await self._given_place(viewer, address, found[1])
            if isinstance(given, str):
                return as_data("calendars", line) + "\n" + given
            place = given
            if isinstance(own, str):  # the calendar's place didn't work: say how to fix it
                note = (
                    f"\nThe calendar has '{entry.location}' for it; change_calendar_event can "
                    "put this address there."
                    if entry.location
                    else "\nThe calendar has no place for it; change_calendar_event can put "
                    "this address there."
                )
        elif isinstance(own, str):
            return as_data("calendars", line) + "\n" + own
        else:
            place = own
        named = address or entry.location or ""
        near = (
            None
            if self._only_a_street(viewer, named)  # F109b
            else await self.nearest(self.address_for(viewer, named) or named)
        )
        if near is not None:  # F101d: which one it is
            line += f"\nThe nearest {near.name} to home: {near.address}"
        kept, early = self._plan_or_place(owner, entry)
        new_early = self._early(entry, arrive_by) if arrive_by.strip() else None
        said_from = bool(start_from.strip())
        if not said_from and kept:
            start_from = kept  # F46c (bug #218): what they said earlier for this event
        start = await self.origin(viewer, owner, entry, start_from)
        if isinstance(start, str):
            return as_data("calendars", line) + "\n" + start
        if said_from or new_early is not None:
            self._save_plan(
                owner, entry,
                origin=await self._said_origin(owner, entry, start, start_from, kept)
                if said_from
                else None,
                early=new_early,
            )  # fmt: skip
        if kept and not said_from and start.label:
            note += (
                f"\nFrom {start.label}, as they said earlier for this event; from: 'home' if "
                "they'll leave from home now."
            )
        early = early if new_early is None else new_early
        arrive = entry.starts_at - timedelta(minutes=early)
        if start.place == place:  # F59b: a place to itself is never asked of the map
            raise TravelError(SAME_PLACE)
        stop = self.kept_stop(owner, entry)  # RS4
        route = await self._route(start.place, place, arrive, stop.place if stop else None)
        if route.minutes < 1:
            raise TravelError(SAME_PLACE)
        await self.guess_parking(place, address or entry.location or "")  # PW3
        walk = self.walk_in(owner, entry, place)  # PW1
        total = route.minutes + (stop.minutes if stop else 0) + walk.minutes
        leave_by = arrive - timedelta(minutes=total)
        ready = leave_by - timedelta(
            minutes=self.services.store.preferences(
                viewer.id, TravelPreferences
            ).getting_ready_minutes
        )
        now = clock.now()
        if arrive <= now:  # F55a: no "leave now" for a time already gone
            plan = (
                f"to be there by {_clock(arrive.astimezone(tz))} they'd have needed to leave "
                f"at {_clock(leave_by.astimezone(tz))}; leaving now gets them there about "
                f"{_clock((now + timedelta(minutes=total)).astimezone(tz))}"
            )
        elif leave_by <= now:
            plan = "leave now"
        else:
            plan = f"leave around {_clock(leave_by.astimezone(tz))}"
            if ready > now:
                plan += f", and start getting ready around {_clock(ready.astimezone(tz))}"
        if early > 0 and arrive > now:
            why = "" if new_early is not None else self._early_why(owner, entry, arrive)
            plan = f"to be there by {_clock(arrive.astimezone(tz))}{why}, {plan}"
        elif early < 0 and arrive > now:  # F67b: after the start of a long event
            runs = when_words(When(entry.starts_at, entry.ends_at, False), tz).split(", ")[-1]
            plan = f"to be there around {_clock(arrive.astimezone(tz))} (it runs {runs}), {plan}"
        how = "with traffic" if route.traffic else "(a rough guess, without traffic)"
        if stop is not None:
            how += f" {stop.words}"
        heads_up = self._heads_up_words(viewer, owner, entry, leave_by, arrive, now)
        if ctx is not None:
            said, leave = self._leave_line(
                whose, entry, route, leave_by, ready, now, how + walk.words, start, arrive
            )
            ctx.done.append(said)
            ctx.done_keys.append(leave)
        if start.label:
            plan = plan.replace("leave around", "leave there around").replace(
                "to leave at", "to leave there at"
            )
        saved = self.saved_place(owner, address or entry.location or "")
        if saved is not None and (saved.note or saved.hours):  # F57b: e.g. its visiting hours
            told = [saved.note] if saved.note else []
            if saved.hours:
                told = [
                    t.rstrip(".") + "." for t in told
                ]  # F58e: that day's, so a weekday visit isn't timed to a weekend's
                day = entry.starts_at.astimezone(self._tz()).date()
                told.append(f"Hours on {day_label(day)}: {saved.hours_on(day)}.")
            note += "\n" + as_data(
                "memory", f"What they told Themi about {saved.name}: {' '.join(told)}"
            )
        if kept_stop := self.stop_line(owner, entry):
            line += f"\n{kept_stop}"
        to = f"{near.name}, {near.address}" if near is not None else named
        self._trips[viewer.id] = Trip(clock.now(), to, stop)
        return as_data("calendars", line) + (
            f"\nAbout {_duration(route.minutes)} {start.words} {how}{walk.detail()}: {plan}."
            f"{heads_up}{note}"
        )

    # ----- F108: "I'm leaving now" ------------------------------------------------------

    async def _to_leave_for(self, member: Member, now: datetime) -> list[tuple[Entry, bool]]:
        """Their events with a place still to get to today, soonest first, each with whether
        it's soon enough to be what "I'm leaving" means."""
        found = self.home()
        reader = self._calendars()
        if found is None or reader is None:
            return []
        tz, out = self._tz(), []
        for entry in sorted(
            reader.entries(member, now, now + LOOK_AHEAD), key=lambda e: e.starts_at
        ):
            if entry.all_day or entry.video or not entry.location:
                continue
            arrive = entry.starts_at - timedelta(minutes=self._plan(member, entry)[1])
            if max(entry.starts_at, arrive) <= now or self.driven_by_someone_else(member, entry):
                continue
            place = await self._event_place(member, entry, found[1])
            if isinstance(place, str) or distance_km(found[1], place) < AT_HOME_KM:
                continue
            drive = timedelta(minutes=estimate(found[1], place).minutes)
            soon = arrive - drive - now <= LEAVING_SOON
            if soon or arrive.astimezone(tz).date() == now.astimezone(tz).date():
                out.append((entry, soon))
        return out

    async def leaving_now(self, member: Member, words: str, who: str) -> str:
        """F108: `member` says they're off to an event (`words`, or '' the one that's soon):
        We're off, from the chat. Its heads-up doesn't come (one still held is taken back)
        and the wall's card goes, for them, or for everyone going (`who` "everyone").
        "not_yet" undoes it."""
        now, tz = clock.now(), self._tz()
        found = await self._to_leave_for(member, now)
        soon = [entry for entry, is_soon in found if is_soon]
        fits = [e for e, _ in found if title_matches(words, e.title)] if words else soon
        if not fits:
            if not soon:
                return (
                    "There's no event of theirs to leave for soon, so nothing was changed. Wish "
                    "them a good drive; drive_time with an address if they want how long it takes."
                )
            line = f"{soon[0].title} at {_clock(soon[0].starts_at.astimezone(tz))}"
            return (
                f'No event of theirs today matches "{words}". Nothing was changed. The next to '
                f"leave for:\n{as_data('calendars', line)}\nIf that's what they're leaving for, "
                "call this again with event ''."
            )
        entry = fits[0]
        key, starts = self._event_key(entry), to_utc_iso(entry.starts_at)
        line = as_data("calendars", f"{entry.title} at {_clock(entry.starts_at.astimezone(tz))}")
        if who == "not_yet":
            gone = self.db.update(
                "DELETE FROM travel_headsups WHERE member_id = ? AND event_id = ? "
                "AND starts_at = ? AND left_at IS NOT NULL",
                (member.id, key, starts),
            )
            said = "The leave reminder is back" if gone else "The leave reminder was still on"
            return f"{line}\n{said} for this, and the wall's card."
        going = self._going(member, entry)
        left = going if who == "everyone" else [member]
        home = self.home()
        assert home is not None  # `_to_leave_for` found an event
        start, _, _ = await self._planned_start(member, entry, home[1])
        place = await self._event_place(member, entry, home[1])
        assert isinstance(place, Place)
        stop = self.kept_stop(member, entry)
        route = await self._route(start.place, place, now, stop.place if stop else None)
        walk = self.walk_in(member, entry, place)
        for person in left:
            self.db.execute(
                "INSERT INTO travel_headsups (member_id, event_id, starts_at, sent_at, leave_by, "
                "ready_from, drive_minutes, traffic, title, calendar_id, walk_minutes, left_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (member_id, event_id, starts_at) DO UPDATE SET "
                "left_at = excluded.left_at",
                (
                    person.id, key, starts, *[to_utc_iso(now)] * 3, route.minutes,
                    int(route.traffic), entry.title, entry.calendar_id, walk.minutes,
                    to_utc_iso(now),
                ),
            )  # fmt: skip
            self._take_back(person, key, starts)
        minutes = route.minutes + (stop.minutes if stop else 0)
        there = _clock((now + timedelta(minutes=minutes)).astimezone(tz))
        how = "with traffic" if route.traffic else "(a rough guess, without traffic)"
        others = [m.name for m in going if m not in left]
        stay = (
            f" {' and '.join(others)}'s reminder and the wall's card stay: only they left."
            if others
            else ""
        )
        return (
            f"{line}\nNoted: on the way, so its leave reminder and card on the wall are off for "
            f"{' and '.join(m.name for m in left)}.{stay} The drive is about "
            f"{_duration(minutes)} {how}, there around {there}. Reply in a few words, naming "
            "the event; no leave time."
        )

    async def _said_origin(
        self, owner: Member, entry: Entry, start: Origin, said: str, kept: str
    ) -> str:
        """The origin kept for what they said. F110b (reply 806): home is kept as "home" when
        the plan would otherwise start somewhere else (the event before, or a place said
        earlier), so the heads-up is redone from home; '' when home is where it starts anyway."""
        if start.label:
            return said
        if kept or await self._before(owner, entry) is not None:
            return FROM_HOME
        return ""

    async def show_card(self, member: Member, words: str) -> str:
        """F110b (reply 807): "make sure the departure card is on the wall". The event they're
        to leave for (`words`, or '' the one that's soon), its drive planned from home for
        everyone it goes to (they're asking at home, by the wall), and its heads-up sent now
        if it's time, so the wall's card shows at once."""
        now, tz = clock.now(), self._tz()
        found = await self._to_leave_for(member, now)
        soon = [entry for entry, is_soon in found if is_soon]
        fits = [e for e, _ in found if title_matches(words, e.title)] if words else soon
        if not fits:
            return self._nothing_to_leave_for(words, soon or [e for e, _ in found])
        entry = fits[0]
        line = as_data("calendars", f"{entry.title} at {_clock(entry.starts_at.astimezone(tz))}")
        if not self.services.store.preferences(member.id, TravelPreferences).leave_heads_up:
            return (
                f"{line}\nTheir leave reminders are off, so there's no card for it. Nothing was "
                "changed. Settings turns them on."
            )
        if (card := self._card(entry, now)) is not None:
            return (
                f"{line}\nIts card is already on the wall: out the door at "
                f"{_clock(card.leave_by.astimezone(tz))}. Nothing was changed."
            )
        home = self.home()
        assert home is not None  # `_to_leave_for` found an event
        key, starts = self._event_key(entry), to_utc_iso(entry.starts_at)
        for person in self._going(member, entry):
            start, _, _ = await self._planned_start(person, entry, home[1])
            if start.label:  # from the event before, or a place said: now from home
                self._save_plan(person, entry, origin=FROM_HOME)
            self.db.execute(
                "DELETE FROM travel_headsups WHERE member_id = ? AND event_id = ? "
                "AND starts_at = ? AND (away = 1 OR left_at IS NOT NULL)",
                (person.id, key, starts),
            )  # an old one from elsewhere, or "we're off" said too soon
            await self._consider(person, entry, home[1], now, asked=True)
        if (card := self._card(entry, now)) is not None:
            return (
                f"{line}\nIts card is on the wall now, the drive from home: out the door at "
                f"{_clock(card.leave_by.astimezone(tz))}. Say that time once."
            )
        ready = await self.heads_up_at(member, entry.title, entry.starts_at.astimezone(tz).date())
        when = f" at about {_clock(ready.astimezone(tz))}" if ready is not None else ""
        return (
            f"{line}\nPlanned from home. Its card comes on the wall when it's time to get "
            f"ready{when}, with the heads-up."
        )

    def _card(self, entry: Entry, now: datetime) -> Leaving | None:
        """The wall's leave card for `entry`, if it's showing."""
        key = f"{self._event_key(entry)}@{to_utc_iso(entry.starts_at)}"
        return next((c for c in self.leavings(now) if c.key == key), None)

    def _nothing_to_leave_for(self, words: str, soon: list[Entry]) -> str:
        tz = self._tz()
        if not soon:
            return "There's no event of theirs to leave for soon, so nothing was changed."
        line = f"{soon[0].title} at {_clock(soon[0].starts_at.astimezone(tz))}"
        return (
            f'No event of theirs today matches "{words}". Nothing was changed. The next to '
            f"leave for:\n{as_data('calendars', line)}\nIf that's the one, call this again with "
            "event ''."
        )

    def _take_back(self, member: Member, key: str, starts: str) -> None:
        """The heads-up and its address, still held for getting ready."""
        ours = f"travel-{member.id}-{key}-{starts}"[:300]
        for row in self.services.outbox.queued(member.id):
            if row["kind"] in (TRAVEL_KIND, TRAVEL_MAP_KIND) and str(
                row["dedupe_key"] or ""
            ).startswith(ours):
                self.services.outbox.cancel(row["id"])

    async def _event_place(self, owner: Member, entry: Entry, home: Place) -> Place | str:
        """Where the event is on the map, or why it can't be said."""
        if not entry.location:
            return "That event has no address on the calendar."
        address = self.address_for(owner, entry.location)
        if address is None:
            return NOT_SURE_TEXT.format(phrase=entry.location)
        place = await self._place(address)
        if place is None:
            return "Its address wasn't found on the map."
        if (far := self._too_far(address, home, place)) is not None:
            return far
        return place

    async def _given_place(self, member: Member, said: str, home: Place) -> Place | str:
        """The address they gave for an event (F46b), on the map, or why not."""
        address = self.address_for(member, said)
        if address is None:
            return NOT_SURE_TEXT.format(phrase=said)
        place = await self._place(address)
        if place is None:
            return f"{said} wasn't found on the map. Adding the city might help."
        if (far := self._too_far(address, home, place)) is not None:
            return far
        return place

    def _leave_line(
        self, whose: str, entry: Entry, route: Route, leave_by: datetime, ready: datetime,
        now: datetime, how: str, start: Origin, arrive: datetime | None = None,
    ) -> tuple[str, str]:  # fmt: skip
        """ "ND psych in person at 1 pm: about 17 min with traffic. Leave around 12:43 pm;
        start getting ready around 12:28 pm." and the leave time it names. Every leave time
        says when to start getting ready (Michael, 2026-11-11)."""
        tz = self._tz()
        leave = _clock(leave_by.astimezone(tz))
        title = entry.title if whose else opening(entry.title)  # F81e
        head = f"{whose}{title} at {_clock(entry.starts_at.astimezone(tz))}"
        if arrive is not None:  # F46d; F67b: "there around 1:30 pm" for a late arrival
            head += self._arrival(entry, arrive)
        drive = f"about {_duration(route.minutes)} {how}"
        if start.label:  # F41d
            drive = f"about {_duration(route.minutes)} {start.words} {how}"
        there = " there" if start.label else ""
        key = _key(leave)
        if arrive is not None and arrive <= now:  # F55a
            by = _clock(arrive.astimezone(tz))
            head = f"{whose}{title} at {_clock(entry.starts_at.astimezone(tz))}"
            reach = _clock((now + (arrive - leave_by)).astimezone(tz))  # RS4: with any stop
            return (
                f"{head}: {drive}. To be there by {by} you'd have needed to leave{there} at "
                f"{leave}; leaving now gets you there about {reach}.",
                key,
            )
        if leave_by <= now:  # F67b (reply 654): no leave time to match the model's copy by
            return f"{head}: {drive}. Time to leave{there} now.", f"leave{there} now"
        begin = "now" if ready <= now else f"around {_clock(ready.astimezone(tz))}"
        return f"{head}: {drive}. Leave{there} around {leave}; start getting ready {begin}.", key

    def _arrival(self, entry: Entry, arrive: datetime, why: str = "") -> str:
        """ ", there by 12:45 pm" (F46d), or ", there around 1:30 pm" after the start of a
        long event (F67b), or nothing for an arrival at the start."""
        at = _clock(arrive.astimezone(self._tz()))
        if arrive < entry.starts_at:
            return f", there by {at}{why}"
        return f", there around {at}" if arrive > entry.starts_at else ""

    def _heads_up_words(
        self, viewer: Member, owner: Member, entry: Entry, leave_by: datetime,
        arrive: datetime, now: datetime,
    ) -> str:  # fmt: skip
        """When the heads-up comes, and to whom: the person whose calendar it's on (bug #24:
        Themi had said there were no advance reminders). F55a (bug #242): never one the job
        won't send."""
        if not self.services.store.preferences(owner.id, TravelPreferences).leave_heads_up:
            return f" {owner.name} has the heads-up switched off."
        if arrive <= now:
            return ""
        if self._sent(owner, entry):
            return " The heads-up to get ready already went."
        at = leave_by - timedelta(
            minutes=self.services.store.preferences(
                owner.id, TravelPreferences
            ).getting_ready_minutes
        )
        if at <= now:
            return ""
        when = _clock(at.astimezone(self._tz()))
        if owner.id == viewer.id:
            return f" The heads-up to get ready comes then, at about {when}."
        return (
            f" The heads-up to get ready goes to {owner.name}, whose calendar it's on, at "
            f"about {when}."
        )

    async def drive_to_address(
        self, address: str, member: Member | None = None, start_from: str = ""
    ) -> str:
        found = self.home()
        if found is None:
            raise TravelError("there's no home address yet (/family on the website)")
        said = address
        if member is not None:
            known = self.address_for(member, address)
            if known is None:
                raise ToolFailed(NOT_SURE_TEXT.format(phrase=address))
            address = known
        spots = await self._near(address, found[1]) if can_be_near(address) else []
        place = spots[0].place if spots else await self._place(address)
        if place is None:
            if can_be_near(address):  # F101d: the town is all there is to ask
                return f"{address} wasn't found on the map near home. Ask which town it's in."
            return f"{address} wasn't found on the map. Adding the city might help."
        if not spots and (far := self._too_far(address, found[1], place)) is not None:
            return far
        start: Origin | str = Origin(found[1])
        if start_from and member is not None:  # F41d: from somewhere else
            start = await self._named_origin(member, start_from, clock.now())
            if isinstance(start, str):
                return start
        assert isinstance(start, Origin)
        if member is not None:  # F101e: for "give me a map link" after it
            to = f"{spots[0].name}, {spots[0].address}" if spots else address
            self._trips[member.id] = Trip(clock.now(), to)
            self.heard(member, *(s.address for s in spots))
        route = await self._route(start.place, place, clock.now())
        how = "with traffic" if route.traffic else "(a rough guess, without traffic)"
        where = address if said == address else f"{said} ({address})"
        more = ""
        if spots:  # F101d: which one, and the next nearest for "which Safeway?"
            where = f"the nearest {address}"
            listed = [
                f"- {s.name}, {s.address}: about "
                f"{_duration((await self._route(start.place, s.place, clock.now())).minutes)}"
                for s in spots[1:MOST_NEAR]
            ]
            nearest = [f"The nearest {address}: {spots[0].address}"]
            more = "\n" + as_data("places near home", "\n".join(nearest + listed))
            more += "\nSay its street. Never ask them which one or its address." + (
                " The others only if they asked which." if listed else ""
            )
        return (
            f"To {where}: about {_duration(route.minutes)} {start.words} {how}, leaving now.{more}"
        )

    # ----- where a drive starts (F41d) -----------------------------------------------------

    async def origin(
        self, viewer: Member, owner: Member, entry: Entry, start_from: str = ""
    ) -> Origin | str:
        """Where the drive to `entry` starts: the place they said, else the event of the
        owner's that ends just before it (back to back), else home. Words when the place
        they said can't be found."""
        found = self.home()
        assert found is not None
        if start_from.strip():
            return await self._named_origin(viewer, start_from, entry.starts_at)
        return await self._before(owner, entry) or Origin(found[1])

    async def _named_origin(self, member: Member, said: str, before: datetime) -> Origin | str:
        """`from`: an event's words (one of theirs that day, before `before`), a named place
        ("in-laws") or an address."""
        said = " ".join(said.split())
        found = self.home()
        if found is not None and self.address_for(member, said) == found[0]:
            return Origin(found[1])  # "home"
        event = self._event_before(member, said, before)
        if event is not None and event.location:
            address = self.address_for(member, event.location)
            place = await self._place(address) if address else None
            if place is not None:
                tz = self._tz()
                back_to_back = (
                    before - BACK_TO_BACK <= event.ends_at <= before
                    and event.ends_at.astimezone(tz).date() == before.astimezone(tz).date()
                )  # F81h: then the drive starts at that stop, as `_before`'s does
                return Origin(
                    place,
                    f"{event.title} ({_short(address or '')})",
                    event.starts_at if back_to_back else None,
                )
        address = self.address_for(member, said)
        if address is None:
            return NOT_SURE_TEXT.format(phrase=said)
        place = await self._place(address)
        if place is None:
            return f"{said} wasn't found on the map. Adding the city might help."
        stop = await self._event_at(member, place, before)
        if stop is not None:  # F81h: their event just before, said by its place
            return stop
        label = said if address == said else f"{_the(said)} ({_short(address)})"
        return Origin(place, label)

    async def _event_at(self, member: Member, place: Place, before: datetime) -> Origin | None:
        """F81h: their event at `place` that ends before `before`, the same day, back to back
        (`BACK_TO_BACK`): a place they said that's the place of that event is that stop,
        said another way, so the drive starts there ("leave there", no getting ready)."""
        reader = self._calendars()
        if reader is None:
            return None
        tz = self._tz()
        day = before.astimezone(tz).date()
        candidates = [
            e
            for e in reader.entries(member, before - timedelta(hours=12), before)
            if not e.all_day and not e.video and e.location
            and e.starts_at < before
            and before - BACK_TO_BACK <= e.ends_at <= before
            and e.ends_at.astimezone(tz).date() == day
            and not is_flight(e.title)  # F111a
        ]  # fmt: skip
        for event in sorted(candidates, key=lambda e: e.ends_at, reverse=True):
            address = self.address_for(member, event.location)
            found = await self._place(address) if address else None
            if found is not None and distance_km(found, place) < SAME_PLACE_KM:
                return Origin(found, f"{event.title} ({_short(address or '')})", event.starts_at)
        return None

    def _event_before(self, member: Member, words: str, before: datetime) -> Entry | None:
        reader = self._calendars()
        if reader is None:
            return None
        found = [
            entry
            for owner in reader.visible_to(member)
            for entry in reader.entries(owner, before - timedelta(hours=12), before)
            if not entry.all_day and title_matches(words, entry.title)
        ]
        return max(found, key=lambda e: e.ends_at) if found else None

    async def _before(self, owner: Member, entry: Entry) -> Origin | None:
        """The owner's event with a place that ends 90 minutes or less before `entry`
        starts, the same day: they'll drive from there (F41d). F111a (bug #363): never a flight,
        nor a place further than `FAR_KM` from `entry`'s: nobody drives on from there."""
        reader = self._calendars()
        home = self.home()
        if reader is None or home is None:
            return None
        tz = self._tz()
        day = entry.starts_at.astimezone(tz).date()
        candidates = [
            e
            for e in reader.entries(owner, entry.starts_at - BACK_TO_BACK, entry.starts_at)
            if not e.all_day and not e.video and e.location
            and e.starts_at < entry.starts_at
            and entry.starts_at - BACK_TO_BACK <= e.ends_at <= entry.starts_at
            and e.ends_at.astimezone(tz).date() == day
            and (e.title, e.starts_at) != (entry.title, entry.starts_at)
            and not self.driven_by_someone_else(owner, e)  # KS7: they weren't there
            and not is_flight(e.title)
        ]  # fmt: skip
        target = self.address_for(owner, entry.location) if candidates and entry.location else None
        there = await self._place(target) if target else None
        for before in sorted(candidates, key=lambda e: e.ends_at, reverse=True):
            address = self.address_for(owner, before.location)
            place = await self._place(address) if address else None
            if place is None or distance_km(home[1], place) < AT_HOME_KM:
                continue
            if there is not None and distance_km(place, there) > FAR_KM:
                continue
            return Origin(place, f"{before.title} ({_short(address or '')})", before.starts_at)
        return None

    async def stop_before(
        self, member: Member, words: str, address: str, said: str, stay: timedelta = STOP
    ) -> Stop | Unplaced | str:
        """F41d: a stop at `address` on the way to their next event matching `words`,
        worked back from it: leave the stop in time to drive there, `stay` at the stop (15
        minutes unless they said; F80e), leave home in time to drive to the stop, and
        getting ready before that. Words when it can't be worked out (the time is then
        asked, never made up)."""
        found = self.next_event(member, words, waiting=True)
        home = self.home()
        if found is None:
            return f'No upcoming event matches "{words}", so the stop can\'t be timed from it.'
        if home is None:
            return "There's no home address yet, so the drives can't be worked out."
        owner, entry = found
        target = self.address_for(member, entry.location) if entry.location else None
        there = await self._place(target) if target else None
        stop = await self._place(address)
        if there is None:
            return Unplaced(entry.title)
        if stop is None:
            what = said or address
            return f"{what}'s place wasn't found on the map, so the stop can't be timed."
        tz = self._tz()
        onward = await self._route(stop, there, entry.starts_at)
        await self.guess_parking(there, entry.location or "")  # PW3
        walk = self.walk_in(owner, entry, there)  # PW1: on the leg to the event only
        leave_stop = entry.starts_at - timedelta(minutes=onward.minutes + walk.minutes)
        arrive = leave_stop - stay
        inward = await self._route(home[1], stop, arrive)
        leave_home = arrive - timedelta(minutes=inward.minutes)
        ready = leave_home - timedelta(
            minutes=self.services.store.preferences(
                member.id, TravelPreferences
            ).getting_ready_minutes
        )
        now = clock.now()
        name = _the(said) if said and not any(c.isdigit() for c in said) else _short(address)
        soonest = now + timedelta(minutes=inward.minutes)
        if soonest > arrive:  # F103d: "reach it by 1:08", said at 1:09 and 15 minutes away
            return self._too_late(entry, name, soonest, stay, onward.minutes + walk.minutes)
        home_part = (
            "Leave home now"
            if leave_home <= now
            else f"Leave home around {_clock(leave_home.astimezone(tz))}"
            + (
                " (start getting ready now)"
                if ready <= now
                else f" (start getting ready around {_clock(ready.astimezone(tz))})"
            )
        )
        line = (
            f"{home_part} to reach {name} by {_clock(arrive.astimezone(tz))} "
            f"({int(stay.total_seconds() // 60)} min there); leave there "
            f"around {_clock(leave_stop.astimezone(tz))} for {entry.title} at "
            f"{_clock(entry.starts_at.astimezone(tz))}."
        )
        keys_said = (_key(_clock(leave_home.astimezone(tz))),
                     _key(_clock(leave_stop.astimezone(tz))))  # fmt: skip
        return Stop(arrive, leave_stop, (line,), keys_said, card_of(entry))

    def _too_late(
        self, entry: Entry, name: str, soonest: datetime, stay: timedelta, onward: int
    ) -> Stop:
        """F103d: there's no leaving in time any more: the stop is when they'd get there, and
        how late that makes them for the event is said."""
        tz = self._tz()
        arrive = soonest.replace(second=0, microsecond=0)
        if arrive < soonest:
            arrive += timedelta(minutes=1)
        leave = arrive + stay
        late = int((leave + timedelta(minutes=onward) - entry.starts_at).total_seconds() // 60)
        there = _clock(arrive.astimezone(tz))
        line = (
            f"Leave home now: at {name} about {there} ({int(stay.total_seconds() // 60)} min "
            f"there), then {entry.title}"
            + (f", about {late} min late." if late > 0 else f" just in time for "
               f"{_clock(entry.starts_at.astimezone(tz))}.")
        )  # fmt: skip
        return Stop(arrive, leave, (line,), (_key(there),), card_of(entry))

    def private_partners(self, viewer: Member) -> list[str]:
        """The others whose event details this person can't see (K1's setting)."""
        return [
            m.name
            for m in self.services.store.list_members()
            if not sees_details(self.services.store, viewer, m)
        ]

    def address_for(self, member: Member, location: str) -> str | None:
        """The address to look up for a place they named ("my parent's house": from what
        they told Themi, F29e), the location itself when it's an address, or None for a
        named place no address is known for."""
        home = self.home()
        named = named_place(
            self.db, member, self.services.store.list_members(), location,
            home[0] if home else None,
        )  # fmt: skip
        if named is None:
            airport = named_airport(location)  # F111c: "SFO airport"
            if airport is None:
                return location
            saved = self.saved_place(member, airport.code)  # their own address for it first
            return saved.address if saved is not None else airport.curb
        return named.address

    def _same_place(self, member: Member, a: str, b: str) -> bool:
        """F59b: two things they said are one place (the same address once looked up)."""
        first, second = self.address_for(member, a), self.address_for(member, b)
        return first is not None and name_key(first) == name_key(second or "")

    def saved_place(self, member: Member, location: str) -> SavedPlace | None:
        """F57b: the saved place an event's location is (by name or address), or None."""
        home = self.home()
        named = named_place(
            self.db, member, self.services.store.list_members(), location,
            home[0] if home else None,
        )  # fmt: skip
        return named.saved if named is not None else None

    def _too_far(self, address: str, home: Place, place: Place) -> str | None:
        """A phrase with no street number or town found far away is likely another place of
        that name (bug #154: "parent's house" near Oroville)."""
        if any(c.isdigit() for c in address) or "," in address:
            return None
        km = distance_km(home, place)
        if km <= FAR_KM:
            return None
        return (
            f"'{address}' was found on the map {round(km)} km from home, which may be a "
            "different place of that name, and none was found near home. Ask which town it's in."
        )

    async def _route(
        self, home: Place, place: Place, arrive_at: datetime, via: Place | None = None
    ) -> Route:
        """The drive, through `via` (RS4: a stop on the way) when given; an estimate when
        the map service fails."""
        try:
            return await self.client.route(home, place, arrive_at, via=via)
        except TravelError as exc:
            log.info("No route (%s); estimating", exc)
            if via is None:
                return estimate(home, place)
            return Route(estimate(home, via).minutes + estimate(via, place).minutes, False)

    # ----- places ---------------------------------------------------------------------------

    async def place(self, location: str) -> Place | None:
        """Where a place is on the map, from `geocodes` when it was found before (F66h: the
        time somewhere else)."""
        return await self._on_the_map(location)

    async def _place(self, location: str) -> Place | None:
        """F101d (bug #350): a name with no number or town ("Safeway") is the nearest one to
        home; anything else, or with none near, is what the map says."""
        near = await self.nearest(location)
        return near.place if near is not None else await self._on_the_map(location)

    async def nearest(self, name: str) -> Spot | None:
        """F101d: the place of this name nearest to home, kept once found (`~` and its name in
        `geocodes`, apart from addresses); None for an address, or when there's none near."""
        home = self.home()
        if home is None or not can_be_near(name):
            return None
        row = self.db.one("SELECT * FROM geocodes WHERE query_key = ?", (_near_key(name),))
        if row is not None and row["found"]:
            return Spot(name, row["address"], Place(row["lat"], row["lon"]))
        if row is not None and (
            clock.now() - datetime.fromisoformat(row["fetched_at"]) < RETRY_NOT_FOUND
        ):
            return None
        return next(iter(await self._near(name, home[1])), None)

    # ----- F101e: the last trip, and a map button for it ----------------------------------

    def heard(self, member: Member, *texts: str) -> None:
        """What the map said (a shop's or a station's address) may be searched for."""
        web = self.services.maybe(keys.web_search)
        if web is not None:
            web.heard(member.id, "\n".join(texts))

    def last_trip(self, member: Member) -> Trip | None:
        trip = self._trips.get(member.id)
        return trip if trip is not None and clock.now() - trip.at < TRIP_KEPT else None

    async def _destination(self, owner: Member, entry: Entry) -> str:
        return await self.written_out(owner, entry.location) if entry.location else ""

    async def trip_to(self, member: Member, event: str, address: str) -> Trip | None:
        """What a map button opens: an event's place (through its kept stop), a place they
        named, or (neither) the last drive they were told about."""
        if event:
            found = self.next_event(member, event) or self.just_started(member, event)
            if found is None:
                raise ToolFailed(f'No event of theirs matches "{event}". Use address instead.')
            owner, entry = found
            to = await self._destination(owner, entry)
            if not to or entry.video:
                raise ToolFailed(f"{entry.title} has no address on the calendar. Ask for it.")
            return Trip(clock.now(), to, self.kept_stop(owner, entry))
        if address:
            if self.address_for(member, address) is None:
                raise ToolFailed(NOT_SURE_TEXT.format(phrase=address))
            return Trip(clock.now(), await self.written_out(member, address))
        return self.last_trip(member)

    async def leave_now(
        self, ctx: ToolContext, address: str, start_from: str, said: str, *, options: bool
    ) -> str:
        """F101e (bug #351): a drive now with a stop on the way, and no event: timed through
        the station, said with an Open in Maps button. Nothing is kept."""
        member, found = ctx.member, self.home()
        if found is None:
            raise TravelError("there's no home address yet (/family on the website)")
        mine = self.services.store.preferences(member.id, TravelPreferences)
        prefs = stop_prefs(
            self.services.store.household(RouteStopSettings),
            (mine.gas_brands_preferred, mine.gas_brands_avoided, mine.minutes_at_the_pump),
        )
        kind = kind_of_named(said, prefs)
        if kind is None:
            raise ToolFailed(
                f'"{said}" isn\'t a kind of stop on the way (gas is). Give the drive to each '
                "place on its own."
            )
        known = self.address_for(member, address)
        if known is None:
            raise ToolFailed(NOT_SURE_TEXT.format(phrase=address))
        near = await self.nearest(known)
        place = near.place if near is not None else await self._given_place(member, known, found[1])
        if isinstance(place, str):
            raise ToolFailed(place)
        start: Origin | str = Origin(found[1])
        if start_from:
            start = await self._named_origin(member, start_from, clock.now())
        if isinstance(start, str):
            raise ToolFailed(start)
        to = f"{near.name}, {near.address}" if near is not None else known
        chosen, sure = await self._stations(
            member, said, kind, prefs, start.place, place, clock.now(), address, options=options
        )
        if options and is_generic(said):
            return stations_listed(chosen, prefs)
        stop = as_kept(kind, chosen[0], prefs.minutes)
        route = await self._route(start.place, place, clock.now(), stop.place)
        self.heard(member, stop.address, near.address if near is not None else "")
        trip = Trip(clock.now(), to, stop)
        where = f"the nearest {near.name}, {near.street}" if near is not None else to
        how = "with traffic" if route.traffic else "(a rough guess, without traffic)"
        await self.send_map(
            ctx,
            f"{stop_sentence(kind, chosen[0], prefs, sure)}\nTo {where}: about "
            f"{_duration(route.minutes)} {start.words} {how}, plus {stop.minutes} at the pump, "
            "leaving now.",
            trip,
        )
        return (
            "Themi sent them this, with an Open in Maps button through the stop:\n"
            + as_data("places near home", f"{stop.name}, {stop.address}, then {to}")
            + "\nSay nothing more about it. Nothing is kept or on the calendar, and 'okay, "
            "leaving now' needs no event; add one only when they ask for it on the calendar."
        )

    async def send_map(self, ctx: ToolContext, text: str, trip: Trip) -> None:
        """A message with a button that opens the trip in Google Maps."""
        stop = f"{trip.stop.name}, {trip.stop.address}" if trip.stop else ""
        self._trips[ctx.member.id] = trip
        await self.services.outbox.send(
            ctx.member,
            text,
            priority=Priority.REPLY,
            buttons=(Button(MAPS_LABEL, "maps_open", url=maps_link(trip.to, stop=stop)),),
            link_preview=False,
        )
        ctx.cards.append(text)

    async def _near(self, name: str, home: Place) -> list[Spot]:
        """The places of this name near home, nearest first; the first one is kept."""
        try:
            spots = await self.client.near(name, home, FAR_KM)
        except TravelError as exc:
            log.info("No search near home (%s)", exc)
            return []
        if is_airport_name(name):  # F111c: not a hotel or a car park named after it
            spots = [s for s in spots if is_airport_name(s.name)]
        first = spots[0] if spots else None
        self.db.execute(
            "INSERT INTO geocodes (query_key, lat, lon, found, fetched_at, address) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(query_key) DO UPDATE SET lat = excluded.lat, "
            "lon = excluded.lon, found = excluded.found, fetched_at = excluded.fetched_at, "
            "address = excluded.address",
            (
                _near_key(name),
                first.place.lat if first else None,
                first.place.lon if first else None,
                int(first is not None),
                to_utc_iso(clock.now()),
                first.address if first else "",
            ),
        )
        return spots

    def _known(self, location: str) -> Place | None:
        """Where a place is, when it has been looked up already. No lookups."""
        for key in (_near_key(location), name_key(location)):
            row = self.db.one(
                "SELECT lat, lon FROM geocodes WHERE query_key = ? AND found = 1", (key,)
            )
            if row is not None:
                return Place(row["lat"], row["lon"])
        return None

    def _only_a_street(self, member: Member, location: str) -> bool:
        saved = self.saved_place(member, location)
        return saved is not None and saved.only_a_street

    async def written_out(self, member: Member, location: str, title: str = "") -> str:
        """F101d: a place they named, for an event: the address Themi has for it (F29e), or
        the nearest of that name with its address, or as they said it. One saved with only a
        street isn't looked for by name (F109b: "San Antonio Road" found an office there)."""
        if self._only_a_street(member, location):
            return location
        known = self.address_for(member, location) or location
        airport = named_airport(location)
        if (
            airport is not None
            and known == airport.curb
            and (LEAVES_FROM.search(title) or is_flight(title))
        ):
            return airport.departures_curb  # F111c
        near = await self.nearest(known)
        return f"{near.name}, {near.address}" if near is not None else known

    async def _on_the_map(self, location: str) -> Place | None:
        key = name_key(location)
        row = self.db.one("SELECT * FROM geocodes WHERE query_key = ?", (key,))
        if row is not None:
            if row["found"]:
                return Place(row["lat"], row["lon"])
            if clock.now() - datetime.fromisoformat(row["fetched_at"]) < RETRY_NOT_FOUND:
                return None
        try:
            place = await self.client.geocode(location)
        except TravelError as exc:
            log.info("Couldn't look up an event's place (%s)", exc)
            return None
        self.db.execute(
            "INSERT INTO geocodes (query_key, lat, lon, found, fetched_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(query_key) DO UPDATE SET lat = excluded.lat, lon = excluded.lon, "
            "found = excluded.found, fetched_at = excluded.fetched_at",
            (
                key,
                place.lat if place else None,
                place.lon if place else None,
                int(place is not None),
                to_utc_iso(clock.now()),
            ),
        )
        return place

    # ----- where they said they'd leave from, kept with the event (F46c) -------------------

    # ----- RS3: a stop on the way, kept with the event ----------------------------------

    def on_family_calendar(self, entry: Entry) -> bool:
        if not entry.calendar_id:
            return False
        return bool(
            self.db.one(
                "SELECT 1 FROM calendars WHERE calendar_id = ? UNION "
                "SELECT 1 FROM themi_events WHERE calendar_id = ? AND calendar_id != 'primary'",
                (entry.calendar_id, entry.calendar_id),
            )
        )

    def stop_prefs(self, owner: Member, entry: Entry) -> StopPrefs:
        """The brands and minutes at the pump this event uses: a family-calendar event the
        family's, a personal one its person's (blanks: the family's)."""
        family = self.services.store.household(RouteStopSettings)
        if self.on_family_calendar(entry):
            return stop_prefs(family, None)
        mine = self.services.store.preferences(owner.id, TravelPreferences)
        return stop_prefs(
            family,
            (mine.gas_brands_preferred, mine.gas_brands_avoided, mine.minutes_at_the_pump),
        )

    def kept_stop(self, member: Member, entry: Entry) -> KeptStop | None:
        """The stop on the way kept for this event: theirs, or on a family-calendar event
        anyone's (one car, one stop)."""
        key, day = self._plan_key(entry)
        row = None
        keys_ = (key, name_key(entry.title)[:200]) if entry.event_id else (key,)
        for each in keys_:  # RS5: a stop kept when the event was offered, by its title
            row = self.db.one(
                "SELECT * FROM travel_plans WHERE member_id = ? AND event_key = ? AND day = ? "
                "AND stop_kind != ''",
                (member.id, each, day),
            )
            if row is not None:
                break
        if row is None and self.on_family_calendar(entry):
            row = self.db.one(
                "SELECT * FROM travel_plans WHERE event_key = ? AND day = ? AND stop_kind != '' "
                "ORDER BY updated_at DESC",
                (key, day),
            )
        if row is None:  # KS7: a carpool pick-up kept with her activity
            return next((s for hook in self.stops if (s := hook(member, entry))), None)
        return kept_from(row)

    def save_stop(self, member: Member, entry: Entry, stop: KeptStop | None) -> None:
        """Keep (or, None, take off) the stop for this event. On a family-calendar event it's
        everyone's, so others' rows lose theirs. The heads-ups already sent were for the old
        drive: they go, so new ones come (as `_save_plan` does)."""
        key, day = self._plan_key(entry)
        now = to_utc_iso(clock.now())
        family = self.on_family_calendar(entry)
        if family:
            self.db.execute(
                "UPDATE travel_plans SET stop_kind = '', stop_name = '', stop_address = '', "
                "stop_lat = NULL, stop_lon = NULL, stop_minutes = 0 "
                "WHERE event_key = ? AND day = ? AND member_id != ?",
                (key, day, member.id),
            )
        had = self.kept_stop(member, entry) is not None or self._stop_skipped(member, entry)
        values = (
            (stop.kind, stop.name, stop.address, stop.place.lat, stop.place.lon, stop.minutes)
            if stop is not None
            else ("none" if had else "", "", "", None, None, 0)  # "none": taken off again
        )
        self.db.execute(
            "INSERT INTO travel_plans (member_id, event_key, day, updated_at, stop_kind, "
            "stop_name, stop_address, stop_lat, stop_lon, stop_minutes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (member_id, event_key, day) "
            "DO UPDATE SET updated_at = excluded.updated_at, stop_kind = excluded.stop_kind, "
            "stop_name = excluded.stop_name, stop_address = excluded.stop_address, "
            "stop_lat = excluded.stop_lat, stop_lon = excluded.stop_lon, "
            "stop_minutes = excluded.stop_minutes",
            (member.id, key, day, now, *values),
        )
        sent = "event_id = ? AND starts_at = ? AND left_at IS NULL"  # F108: gas, on the way
        args: tuple[Any, ...] = (self._event_key(entry), to_utc_iso(entry.starts_at))
        if not family:
            sent += " AND member_id = ?"
            args = (*args, member.id)
        self.db.execute(f"DELETE FROM travel_headsups WHERE {sent}", args)

    async def plan_stop(
        self, owner: Member, entry: Entry, words: str, *, options: bool = False
    ) -> str:
        """RS5: a stop on the way to `entry`, from their words: "none" takes it off; a kind
        ("gas") finds the best station along the drive (or, with `options`, lists the best
        three and keeps none); a name ("the Costco") the station along the way of that name,
        else that place on the map. Kept with the event (`save_stop`). Returns what Themi
        says itself ("Gas at the Shell, 400 Oak St on the way: adds about 12 min (2 min out of
        the way, 10 at the pump)."), or, with `options`, the stations as data. ToolFailed,
        with what to ask, when there's none; never a made-up station."""
        said = " ".join(words.split())
        if name_key(said) in NO_STOP:
            had = self.kept_stop(owner, entry)
            self.save_stop(owner, entry, None)
            return f"No {had.noun} stop on the way now." if had else "No stop on the way now."
        found_home = self.home()
        if found_home is None:
            raise ToolFailed("There's no home address yet, so the drive can't be searched.")
        home = found_home[1]
        kept = self.kept_stop(owner, entry)
        prefs = self.stop_prefs(owner, entry)
        # F80e (bug #324): no kind and no kept one is an errand, never gas
        kind = kind_of_named(said, prefs) or (kind_named(kept.kind) if kept else None)
        if kind is None:
            raise ToolFailed(
                f"\"{said}\" isn't a kind of stop on the way (gas is). If they're doing "
                f"something there, it's its own event: add_calendar_event with before = "
                f"\"{entry.title}\" and start and end '', so Themi times it from the drives. "
                "Nothing was added or planned."
            )
        place = await self._event_place(owner, entry, home)
        if isinstance(place, str):
            raise ToolFailed(f"{place} So a stop on the way can't be found.")
        start, _, arrive = await self._planned_start(owner, entry, home)
        chosen, known = await self._stations(
            owner, said, kind, prefs, start.place, place, arrive, entry.title, options=options
        )
        if options and is_generic(said):
            return stations_listed(chosen, prefs)
        self.heard(owner, chosen[0].address)
        stop = as_kept(kind, chosen[0], prefs.minutes)
        self.save_stop(owner, entry, stop)
        self._trips[owner.id] = Trip(clock.now(), await self._destination(owner, entry), stop)
        return stop_sentence(kind, chosen[0], prefs, known)

    async def _stations(
        self, owner: Member, said: str, kind: StopKind, prefs: StopPrefs, start: Place,
        place: Place, arrive: datetime, what: str, *, options: bool = False,
    ) -> tuple[list[Station], bool]:  # fmt: skip
        """RS5: the stations they mean between two places, the best first, and whether they
        were found along the way (so the minutes they add are known)."""
        driving = timedelta(minutes=estimate(start, place).minutes)
        arrive = max(arrive, clock.now() + driving)  # F101c: on the way, after its start
        name = "" if is_generic(said) else named_part(said)
        found: list[Station] = []
        reach: datetime | None = None
        if self.client.live_traffic:
            try:
                route = await self.client.route(start, place, arrive, keep_points=True)
                reach = (arrive - timedelta(minutes=route.minutes)).astimezone(self._tz())
                found = await self.client.along_route(
                    route.points, filters=kind.filters,
                    max_detour_seconds=int((WIDE_DETOUR if name else MAX_DETOUR).total_seconds()),
                    limit=20 if name else 10,
                )  # fmt: skip
            except TravelError as exc:
                log.info("No search along the way (%s)", exc)
                if not name:
                    raise ToolFailed(
                        "The search along the way didn't work just now. Ask for a station they "
                        "know (stop: its name or address), or when to be there by (arrive_by)."
                    ) from exc
        elif not name:
            raise ToolFailed(
                "Searching along the way needs the TomTom key, which isn't set. Ask for a "
                "station they know (stop: its name or address), or how much earlier to be "
                "there (arrive_by). Never name one yourself."
            )
        local_reach = reach.replace(tzinfo=None) if reach else None
        if name:
            wanted = {w for w in name.lower().split() if len(w) > 2}
            chosen = [
                s for s in found
                if wanted & set(f"{s.name} {s.brand}".lower().replace(",", " ").split())
            ][:1]  # fmt: skip
            if not chosen:
                address = self.address_for(owner, name)
                spot = await self._place(address) if address else None
                if spot is None or address is None:
                    raise ToolFailed(
                        f"{name!r} wasn't found along the way or on the map. Ask for its "
                        "address, or another station. Nothing was changed."
                    )
                chosen = [Station(name, "", address, spot, 0)]
                known = False
            else:
                known = True
        else:
            chosen = choose_stations(found, prefs, local_reach, options=options)
            known = True
            if not chosen:
                most = int(MAX_DETOUR.total_seconds() // 60)
                raise ToolFailed(
                    f"No {kind.noun} station within {most} min of the way to {what}. "
                    "Ask if they want extra time instead (drive_time arrive_by), or a station "
                    "they know (stop: its name). Never name one yourself. Nothing was changed."
                )
        return chosen, known

    async def plan_stop_for_new(
        self, owner: Member, title: str, location: str, starts: datetime, ends: datetime,
        words: str,
    ) -> str:  # fmt: skip
        """RS5: a stop on the way to an event still being offered ("we're heading to
        Grandma's, need gas"): kept under its title until it has an id, as `keep_arrival`."""
        entry = Entry(
            member_id=owner.id, title=title, location=location, starts_at=starts, ends_at=ends,
            all_day=False, video=False, source=None,
        )  # fmt: skip
        return await self.plan_stop(owner, entry, words)

    async def skip_stop(self, leaving_key: str) -> None:
        """RS6: Skip gas on the wall's card (`Leaving.key`): the stop comes off for everyone
        the heads-up went to, and the drive is timed again now, so a new heads-up (and card)
        comes when it's due. A tap, not the wall's poll: the poll never looks a drive up."""
        event_id, _, starts = leaving_key.rpartition("@")
        reader = self._calendars()
        found = self.home()
        if not event_id or reader is None or found is None:
            return
        rows = self.db.query(
            "SELECT DISTINCT member_id FROM travel_headsups WHERE event_id = ? AND starts_at = ?",
            (event_id, starts),
        )
        at = datetime.fromisoformat(starts)
        now = clock.now()
        for row in rows:
            member = self.services.store.get_member(row["member_id"])
            for entry in reader.entries(member, at - NEAR, at + NEAR):
                if self._event_key(entry) == event_id and entry.starts_at == at:
                    self.save_stop(member, entry, None)
                    await self._consider(member, entry, found[1], now)
                    break

    def _plan_key(self, entry: Entry) -> tuple[str, str]:
        """The event (its id, else its title: a place changed later keeps it) and its day."""
        key = f"id:{entry.event_id}" if entry.event_id else name_key(entry.title)
        return key[:200], entry.starts_at.astimezone(self._tz()).date().isoformat()

    def _plan_or_place(self, member: Member, entry: Entry) -> tuple[str, int]:
        """`_plan`, with a saved place's minutes early (F57b) when nothing was said for the
        event itself (an arrival at the start, said for the event, reads as unsaid too)."""
        origin, early = self._plan(member, entry)
        if early:
            return origin, early
        if entry.location:
            saved = self.saved_place(member, entry.location)
            if saved is not None:
                early = saved.arrive_early
        return origin, max(early, self.early_by_title(member, entry)[0])  # F62b: the larger

    def _planned_early(self, member: Member, entry: Entry) -> bool:
        """Was a time to be there said for this one event (F46d)? That wins."""
        return bool(self._plan(member, entry)[1])

    def early_by_title(self, member: Member, entry: Entry) -> tuple[int, str]:
        """F62b: the most minutes early their "be early for" words give this event's title,
        and those words ((0, "") when none match). Whole words, in order."""
        title = f" {name_key(entry.title)} "
        lines = self.services.store.preferences(member.id, TravelPreferences).be_early_for
        best = (0, "")
        for words, minutes in early_entries(lines):
            key = name_key(words)
            if key and f" {key} " in title and minutes > best[0]:
                best = (minutes, words)
        return best

    def set_early(self, member: Member, words: str, minutes: int) -> TravelPreferences:
        """F62b: be `minutes` early for events called `words` (0 stops it)."""
        words = " ".join(words.split())
        lines = self.services.store.preferences(member.id, TravelPreferences).be_early_for
        return self.services.store.save_preferences(
            member, member.id, TravelPreferences, be_early_for=(*lines, f"{words}: {minutes}")
        )

    def _plan(self, member: Member, entry: Entry) -> tuple[str, int]:
        """Where they said they'd leave from ('' home or unsaid), and how many minutes before
        the start they want to be there (F46d)."""
        key, day = self._plan_key(entry)
        found = (key, name_key(entry.title)[:200]) if entry.event_id else (key,)
        for each in found:  # F55a: an arrival given when it was added, kept by its title
            row = self.db.one(
                "SELECT origin, arrive_early FROM travel_plans WHERE member_id = ? "
                "AND event_key = ? AND day = ?",
                (member.id, each, day),
            )
            if row:
                return str(row["origin"]), int(row["arrive_early"])
        return "", 0

    def _save_plan(
        self, member: Member, entry: Entry, *, origin: str | None = None,
        early: int | None = None,
    ) -> None:  # fmt: skip
        """Only what's given changes (origin '': from home). Days gone by are dropped."""
        kept, was = self._plan(member, entry)
        key, day = self._plan_key(entry)
        now_origin = " ".join((kept if origin is None else origin).split())
        now_early = was if early is None else early
        if (now_origin, now_early) != (" ".join(kept.split()), was):
            # F55a (bug #242): the heads-up that went was for the old plan; the new one
            # gets its own.
            self.db.execute(
                "DELETE FROM travel_headsups WHERE member_id = ? AND event_id = ? "
                "AND starts_at = ?",
                (member.id, self._event_key(entry), to_utc_iso(entry.starts_at)),
            )
        today = clock.now().astimezone(self._tz()).date().isoformat()
        self.db.execute("DELETE FROM travel_plans WHERE day < ?", (today,))
        self.db.execute(
            "INSERT INTO travel_plans (member_id, event_key, day, origin, arrive_early, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (member_id, event_key, day) "
            "DO UPDATE SET origin = excluded.origin, arrive_early = excluded.arrive_early, "
            "updated_at = excluded.updated_at",
            (
                member.id, key, day,
                " ".join((kept if origin is None else origin).split()),
                was if early is None else early,
                to_utc_iso(clock.now()),
            ),
        )  # fmt: skip

    def _early(self, entry: Entry, arrive_by: str) -> int:
        return self.early_for(entry.starts_at, arrive_by, entry.ends_at)

    def early_for(
        self, starts_at: datetime, arrive_by: str, ends_at: datetime | None = None
    ) -> int:
        """Minutes before the start of `arrive_by` ("18:15") on the event's day. F55a (reply
        521): "06:30" for a 6:30 pm start is the evening, read on a 12-hour clock, not 12
        hours early; one that's neither within `EARLIEST` of the start is asked about. F67b
        (bug #300): for an event of `LONG_EVENT` or more, one people come and go from, a
        time after the start and before the end is a late arrival, negative minutes."""
        tz = self._tz()
        start = starts_at.astimezone(tz)
        try:
            at = time.fromisoformat(arrive_by.strip())
        except ValueError as exc:
            raise ToolFailed("Not timed: arrive_by looks like 18:15.") from exc
        there = start.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
        end = ends_at.astimezone(tz) if ends_at is not None else None
        long = end is not None and end - start >= LONG_EVENT
        later = there + timedelta(hours=12)
        if (
            long
            and end is not None
            and start - there > EARLIEST
            and at.hour < 12
            and (start < later < end)
        ):
            there = later  # "01:30" for an 11 am to 11 pm event is 1:30 pm
        if there > start:
            if end is not None and long and there >= end:
                raise ToolFailed(
                    f"Not timed: {_clock(there)} is after it ends ({_clock(end)}). Ask when "
                    "they want to be there."
                )
            if not long:
                raise ToolFailed(
                    f"Not timed: {_clock(there)} is after it starts ({_clock(start)}). Ask "
                    "when they want to be there."
                )
            return -int((there - start).total_seconds() // 60)
        if start - there > EARLIEST and at.hour < 12 and later <= start:
            there = later
        if start - there > EARLIEST:
            gap = int((start - there).total_seconds() // 60)
            raise ToolFailed(
                f"Not timed: {_clock(there)} is {_duration(gap)} before it starts "
                f"({_clock(start)}). Ask when they want to be there."
            )
        return int((start - there).total_seconds() // 60)

    def keep_arrival(
        self, member: Member, title: str, starts_at: datetime, arrive_by: str,
        ends_at: datetime | None = None,
    ) -> int:  # fmt: skip
        """F55a (bug #241): `add_calendar_event`'s arrive_by, kept under the new event's title
        until it has an id (`_plan` looks there too). Returns the minutes early. F67d: with
        its end, so a late arrival for a long event is kept as `drive_time` keeps it."""
        early = self.early_for(starts_at, arrive_by, ends_at)
        key = name_key(title)[:200]
        day = starts_at.astimezone(self._tz()).date().isoformat()
        self.db.execute(
            "INSERT INTO travel_plans (member_id, event_key, day, origin, arrive_early, "
            "updated_at) VALUES (?, ?, ?, '', ?, ?) ON CONFLICT (member_id, event_key, day) "
            "DO UPDATE SET arrive_early = excluded.arrive_early, updated_at = excluded.updated_at",
            (member.id, key, day, early, to_utc_iso(clock.now())),
        )
        return early

    # ----- small things ---------------------------------------------------------------------

    def _sent(self, member: Member, entry: Entry) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM travel_headsups WHERE member_id = ? AND event_id = ? "
                "AND starts_at = ?",
                (member.id, self._event_key(entry), to_utc_iso(entry.starts_at)),
            )
        )

    @staticmethod
    def _event_key(entry: Entry) -> str:
        """Title and place; for an untitled event its id (F38a), so two untitled events at
        one place don't share a heads-up."""
        if untitled(entry.title) and entry.event_id:
            return f"id:{entry.event_id}"[:200]
        return name_key(f"{entry.title} {entry.location}")[:200]

    def _tz(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    # ----- PW2: parking and the walk in at a place ------------------------------------------

    async def set_parking(
        self, member: Member, said: str, minutes: int | None, note: str = "", early: str = ""
    ) -> str:
        """What they said about parking at a place (`said`: its name or address), for
        everyone. `early`: their answer to whether a saved place's "arrive early" was for
        parking ('for_parking' moves those minutes over; 'not_parking' keeps both)."""
        said = " ".join(said.split())
        saved = self.saved_place(member, said)
        if early and (saved is None or not saved.early_unchecked):
            raise ToolFailed(
                f"{said} has no saved \"arrive early\" waiting on that question; early ''."
            )
        address = saved.address if saved is not None else self.address_for(member, said)
        if address is None:
            raise ToolFailed(NOT_SURE_TEXT.format(phrase=said))
        place = await self._place(address)
        if place is None:
            raise ToolFailed(
                f"{said} wasn't found on the map, so nothing was kept. Adding the city might help."
            )
        name = saved.name if saved is not None else said
        done = []
        if saved is not None and early == "for_parking":
            minutes = saved.arrive_early if minutes is None else minutes
            Places(self.db).early_answered(saved.id, for_parking=True)
            done.append(f"no longer {saved.arrive_early} min early on top")
        elif saved is not None and early == "not_parking":
            Places(self.db).early_answered(saved.id, for_parking=False)
            done.append(f"still {saved.arrive_early} min early, as it was")
        if minutes is not None:
            if not 0 <= minutes <= 60:
                raise ToolFailed("Parking and the walk in is between 0 and 60 minutes.")
            self.walk_ins.said(place, name, minutes, note)
            done.insert(0, f"{minutes} min to park and walk in at {name}")
        if not done:
            raise ToolFailed("Nothing to keep: no minutes said. Ask how long, or leave it.")
        return f"Done: {'; '.join(done)}. It counts from the next time to leave."

    async def guess_parking(self, place: Place, name: str) -> None:
        """PW3: the map's guess at parking and the walk in, worked out once per place and
        kept; never over what someone said. A failed search is tried again a day later
        (meanwhile the person's default)."""
        kept = self.walk_ins.get(place)
        if kept is not None and (kept.source == "said" or kept.estimated_at is not None):
            return
        key = spot(place)
        failed = self._guess_failed.get(key)
        if failed is not None and clock.now() - failed < RETRY_NOT_FOUND:
            return
        try:
            lots = await self.client.parking_near(place)
        except TravelError as exc:
            log.info("No parking search near an event's place (%s)", exc)
            self._guess_failed[key] = clock.now()
            return
        found = walk_guess(place, lots)
        if found is None:
            self.walk_ins.guessed(place, name, None, "no lot found nearby")
        else:
            self.walk_ins.guessed(place, name, *found)

    async def _ask_new_places(self, free: list[Member]) -> int:
        """PW4: ask about the new places coming up (`free`: who can still be asked today;
        those asked are taken off it)."""
        found = self.home()
        reader = self._calendars()
        if found is None or reader is None:
            return 0
        home = found[1]
        now = clock.now()
        coming: list[tuple[datetime, int, Member, Entry]] = []
        for order, member in enumerate(free):
            if not self.services.store.preferences(member.id, TravelPreferences).leave_heads_up:
                continue
            for entry in reader.entries(member, now, now + ASK_AHEAD):
                if entry.plans and not (entry.all_day or entry.video or not entry.location):
                    coming.append((entry.starts_at, order, member, entry))
        asked = 0
        spots: set[str] = set()
        for _, _, member, entry in sorted(coming, key=lambda c: (c[0], c[1])):
            if member not in free:
                continue
            address = self.address_for(member, entry.location)
            place = await self._place(address) if address else None
            if place is None or distance_km(home, place) < AT_HOME_KM:
                continue
            if self._too_far(address or "", home, place) is not None:
                continue
            key = spot(place)
            kept = self.walk_ins.get(place)
            if key in spots or (kept is not None and kept.source == "said"):
                continue
            if self.db.one("SELECT 1 FROM walk_in_asks WHERE kind = 'new' AND spot = ?", (key,)):
                continue
            spots.add(key)
            await self.guess_parking(place, entry.location)  # PW3: the guess it says
            await self.services.outbox.send(
                member,
                self._new_place_question(member, entry, place),
                priority=Priority.NORMAL,
                kind=PARKING_KIND,
                dedupe_key=f"parking-new-{key}",
            )
            self.db.execute(
                "INSERT INTO walk_in_asks (member_id, kind, spot, asked_at, title, location, "
                "starts_at, ends_at) VALUES (?, 'new', ?, ?, ?, ?, ?, ?)",
                (member.id, key, to_utc_iso(now), entry.title, entry.location,
                 to_utc_iso(entry.starts_at), to_utc_iso(entry.ends_at)),
            )  # fmt: skip
            free.remove(member)
            asked += 1
        return asked

    async def on_parking_answer(self, event: InboundEvent, member: Member, text: str) -> bool:
        """F82e (bug #331): a message that's only a number of minutes ("1 minute", "about
        10", "5-10 minutes": the larger, "none") within 12 hours of Themi's parking question
        to them, with nothing else said since, is its answer: kept without the model. PW4
        sends every reply through the model; anything but a bare number still goes there."""
        minutes = bare_minutes(text)
        if minutes is None or event.in_group:
            return False
        now = clock.now()
        asked = self.services.outbox.last(
            by="sent_at",
            member_id=member.id,
            kind=PARKING_KIND,
            status="sent",
            sent_since=now - ANSWER_WITHIN,
        )
        if asked is None or not str(asked["dedupe_key"] or "").startswith("parking-new-"):
            return False
        said_since = self.db.scalar(
            "SELECT COUNT(*) FROM message_log WHERE member_id = ? AND direction = 'in' "
            "AND kind IN ('chat', 'transcript') AND created_at > ? AND text != ?",
            (member.id, asked["sent_at"], text),
        )
        if int(said_since or 0):  # something else was said since the question
            return False
        key = str(asked["dedupe_key"]).removeprefix("parking-new-")
        lat, _, lon = key.partition(",")
        place = Place(float(lat), float(lon))
        ask = self.db.one(
            "SELECT location FROM walk_in_asks WHERE member_id = ? AND kind = 'new' "
            "AND spot = ? ORDER BY id DESC LIMIT 1",
            (member.id, key),
        )
        kept = self.walk_ins.get(place)
        name = (ask["location"] if ask and ask["location"] else "") or (kept.name if kept else "")
        name = name or "that place"
        self.walk_ins.said(place, name, minutes, "")
        await self.services.outbox.send(
            member,
            f"Done: {minutes} min to park and walk in at {name}. It counts from the next time "
            "to leave.",
            priority=Priority.REPLY,
        )
        return True

    def _parking_as_it_stands(self, member: Member, row: dict[str, Any]) -> str | None:
        """F82d (around bug #331): a new-place question is worded again as it goes, from the
        event and the place as they are now: the day said from when it goes, and for an event
        already over, "… was somewhere new to me … for next time". Taken back when someone
        has said the minutes by then, or the event is gone and nothing else of theirs is at
        that place soon; its ask goes too, so the place can be asked about again."""
        key = str(row.get("dedupe_key") or "").removeprefix("parking-new-")
        ask = self.db.one(
            "SELECT * FROM walk_in_asks WHERE member_id = ? AND kind = 'new' AND spot = ? "
            "ORDER BY id DESC LIMIT 1",
            (member.id, key),
        )
        if not key or ask is None or not ask["starts_at"]:
            return str(row["text"])  # queued before F82d: as it was
        lat, _, lon = key.partition(",")
        place = Place(float(lat), float(lon))
        kept = self.walk_ins.get(place)
        if kept is not None and kept.source == "said":
            self.db.execute("DELETE FROM walk_in_asks WHERE id = ?", (ask["id"],))
            return None
        starts = datetime.fromisoformat(ask["starts_at"])
        ends = datetime.fromisoformat(ask["ends_at"] or ask["starts_at"])
        entry = self._asked_event(member, ask["title"], ask["location"], starts)
        if entry is None:
            self.db.execute("DELETE FROM walk_in_asks WHERE id = ?", (ask["id"],))
            return None
        if entry.ends_at > clock.now() or ends > clock.now():
            return self._new_place_question(member, entry, place)
        return self._past_place_question(entry)

    def _asked_event(
        self, member: Member, title: str, location: str, starts: datetime
    ) -> Entry | None:
        """F82d: the asked-about event as the calendar has it now (by title and start), else
        another of theirs at the same place in the next `ASK_AHEAD`; None when neither."""
        reader = self._calendars()
        if reader is None:
            return None
        now = clock.now()
        around = reader.entries(member, starts - timedelta(hours=1), starts + timedelta(days=1))
        same = [e for e in around if e.title == title and e.starts_at == starts]
        if same:
            return same[0]
        address = self.address_for(member, location)
        later = [
            e for e in reader.entries(member, now, now + ASK_AHEAD)
            if not (e.all_day or e.video) and e.location
            and self.address_for(member, e.location) == address
        ]  # fmt: skip
        return min(later, key=lambda e: e.starts_at) if later and address else None

    def _past_place_question(self, entry: Entry) -> str:
        """F82d: the question about an event already over: for next time, with no "For now"."""
        tz = self._tz()
        day = entry.starts_at.astimezone(tz).date()
        today = clock.now().astimezone(tz).date()
        when = "today" if day == today else f"on {day:%A}"
        title = "Your event" if untitled(entry.title) else opening(entry.title)
        return (
            f"{title} {when} was somewhere new to me ({entry.location}). If you know, for next "
            "time: about how long from parking to the door? Fine to skip."
        )

    def _new_place_question(self, member: Member, entry: Entry, place: Place) -> str:
        """ "Tuesday's Dentist is somewhere new to me (Smile Dental). If you know: about how
        long from parking to the door? Fine to skip. For now I'm allowing about 6 minutes,
        going by the map." """
        tz = self._tz()
        day = entry.starts_at.astimezone(tz).date()
        today = clock.now().astimezone(tz).date()
        when = (
            "Today's" if day == today
            else "Tomorrow's" if day == today + timedelta(days=1)
            else f"{day:%A}'s"
        )  # fmt: skip
        title = "event" if untitled(entry.title) else entry.title.strip()
        known = self.walk_ins.known(place)
        if known is not None and known.minutes is not None:
            now = f"For now I'm allowing about {known.minutes} minutes, going by the map."
        else:
            mine = self.walk_in(member, entry, None).place
            now = (
                f"For now I'm allowing {mine} minutes." if mine
                else "For now I'm not allowing any extra."
            )  # fmt: skip
        return (
            f"{when} {title} is somewhere new to me ({entry.location}). If you know: about "
            f"how long from parking to the door? Fine to skip. {now}"
        )

    async def forget_parking(self, address: str) -> None:
        """PW2: take back the minutes said for an address (its guess, if any, stays)."""
        place = await self._place(address)
        if place is not None:
            self.walk_ins.said(place, "", None)

    def parking_at(self, address: str) -> tuple[int, str] | None:
        """PW2: the (minutes, 'said' or 'estimate') kept for an address already on the map,
        for the saved places page; None when nothing is kept. No lookups."""
        place = self._known(address)
        if place is None:
            return None
        known = self.walk_ins.known(place)
        if known is None or known.minutes is None:
            return None
        return known.minutes, known.source

    async def ask_parking(self) -> int:
        """Job (PW2, PW4): in the late morning, at most one question about parking a day for
        each person, through the outbox as any message. PW4 first: a place an event in the
        next 3 days goes to that nobody has said anything about, asked once ever (to the
        event's person; on a family-calendar event, the first of those it goes to who has
        no question yet today), soonest first. PW2: whether a saved place's "arrive early",
        set before parking counted on its own, was for parking (to whoever saved it).
        Returns how many were asked."""
        tz = self._tz()
        local = clock.now().astimezone(tz)
        if not ASK_FROM <= local.time() < ASK_UNTIL:
            return 0
        midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
        free = [
            m for m in self.services.store.list_members()
            if m.reachable and not self.db.one(
                "SELECT 1 FROM walk_in_asks WHERE member_id = ? AND asked_at >= ?",
                (m.id, to_utc_iso(midnight)),
            )
        ]  # fmt: skip
        asked = await self._ask_new_places(free)
        places = Places(self.db)
        for saved in places.unchecked():
            whose = [m for m in free if m.id in (saved.created_by, saved.member_id)]
            if not whose and saved.created_by is None and saved.scope == "family":
                whose = free[:1]
            if not whose:
                continue
            member = whose[0]
            await self.services.outbox.send(
                member,
                f"{saved.name} has \u201carrive {saved.arrive_early} min early\u201d. I now count "
                "parking separately. Was that for parking?",
                priority=Priority.NORMAL,
                kind=PARKING_KIND,
                dedupe_key=f"parking-early-{saved.id}",
            )
            places.early_asked(saved.id)
            self.db.execute(
                "INSERT INTO walk_in_asks (member_id, kind, place_id, asked_at) "
                "VALUES (?, 'early', ?, ?)",
                (member.id, saved.id, to_utc_iso(clock.now())),
            )
            free.remove(member)
            asked += 1
        return asked


# The heads-up's "leave (there) around 5:52 pm[, so start getting ready now]" (`_send`).
LEAVE_AROUND = re.compile(
    r"leave(?: there)? around (?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?(?: (?P<half>[ap]m))?"
    r"(?:, so start getting ready now)?"
)


def _clock(moment: datetime) -> str:
    return region.clock(moment)


MAPS_URL = "https://www.google.com/maps/dir/"
MAPS_LABEL = "Open in Maps"


@dataclass(frozen=True)
class Trip:
    """F101e: a drive they were told about: where to, and the stop on the way."""

    at: datetime
    to: str
    stop: KeptStop | None = None


def stations_listed(stations: list[Station], prefs: StopPrefs) -> str:
    listed = "\n".join(
        f"- {s.name}, {s.address or 'address not given'}: adds about "
        f"{_extra(s)} min, plus {prefs.minutes} at the pump"
        for s in stations
    )
    return (
        as_data("stations along the way", listed)
        + "\nNothing is kept yet: give them these and ask which; then drive_time with "
        "stop: its name."
    )


def stop_sentence(kind: StopKind, station: Station, prefs: StopPrefs, known: bool) -> str:
    """ "Gas at the Shell, 400 Oak St on the way: adds about 12 min (...)."; `known`: the
    minutes out of the way came with it."""
    address = station.address or station.name
    street = _short(address) if address != station.name else ""
    at = f"{kind.noun.capitalize()} at the {station.name}{f', {street}' if street else ''}"
    if not known:
        return f"{at} on the way, {prefs.minutes} min there."
    out = _extra(station)
    return (
        f"{at} on the way: adds about {out + prefs.minutes} min ({out} min out of the way, "
        f"{prefs.minutes} at the pump)."
    )


def card_of(entry: Entry) -> int | None:
    """F109a: the card an event is read off (`Events.waiting`), or None when it's on."""
    kind, _, card = entry.event_id.partition(":")
    return int(card) if kind == "card" and card.isdigit() else None


def _near_key(name: str) -> str:
    """The `geocodes` key of a name looked for near home. F111c: an airport's is its own, so
    the hotel kept for "SFO airport" before isn't used again."""
    return f"~{'~' if is_airport_name(name) else ''}{name_key(name)}"


def is_flight(title: str) -> bool:
    return bool(FLIGHT.search(title))


def can_be_near(name: str) -> bool:
    """F101d: a name to look for near home: no street number and no town, and more than a
    kind of place."""
    if any(c.isdigit() for c in name) or "," in name or NOT_A_NAME.search(name):
        return False
    return bool(set(name_key(name).split()) - KINDS_OF_PLACE)


def maps_link(
    destination: str, *, stop: str = "", origin: tuple[float, float] | None = None
) -> str:
    """F67c: a Google Maps directions link (no key needed); on a phone it opens the app with
    the route ready. Without `origin`, Maps starts from where the phone is."""
    params = {"api": "1"}
    if origin is not None:
        params["origin"] = f"{origin[0]},{origin[1]}"
    params["destination"] = destination
    if stop:
        params["waypoints"] = stop
    params["travelmode"] = "driving"
    return f"{MAPS_URL}?{urlencode(params, quote_via=quote)}"


def _key(leave: str) -> str:
    """ "12:43 pm" → "12:43": the reply's own "Leave at 12:43." is the same time (F41c)."""
    return leave.rsplit(" ", 1)[0] if ":" in leave else leave


ANSWER_WITHIN = timedelta(hours=12)  # F82e: a bare number this soon after the question
_BARE_MINUTES = re.compile(
    r"\s*(?:about|around|roughly|maybe|probably|~)?\s*(\d{1,2})(?:\s*(?:-|to|or)\s*(\d{1,2}))?"
    r"\s*(?:m|min|mins|minutes?)?\s*(?:tops)?[.!]?\s*",
    re.I,
)
_NO_MINUTES = re.compile(r"\s*(?:none|no time|zero|nothing|no time at all)[.!]?\s*", re.I)


def bare_minutes(text: str) -> int | None:
    """F82e: a message that's only a number of minutes ("1 minute", "about 10", "5-10
    minutes": the larger; "none": 0), or None. "No idea" and anything more aren't."""
    if _NO_MINUTES.fullmatch(text or ""):
        return 0
    m = _BARE_MINUTES.fullmatch(text or "")
    if m is None:
        return None
    minutes = max(int(m.group(1)), int(m.group(2) or 0))
    return minutes if minutes <= 60 else None


def opening(title: str) -> str:
    """F81e: an event title that opens a sentence, in quotes and with a capital ("pick up
    Allie" → '"Pick up Allie"'). An errand's title is often an order, and the PDA shield
    (and Erin) would read it as one. Mid-sentence a title stays as it is."""
    title = title.strip()
    return f'"{title[:1].upper()}{title[1:]}"' if title else title


def _short(address: str) -> str:
    """ "790 La Para Ave, Palo Alto, CA 94306" → "790 La Para Ave"."""
    return address.split(",")[0].strip()


def _the(phrase: str) -> str:
    """ "In-laws" → "the in-laws"; "my parent's house" stays."""
    lower = phrase.strip()
    if lower.lower().split(" ", 1)[0] in ("the", "my", "our", "their", "his", "her"):
        return lower
    return f"the {lower[:1].lower()}{lower[1:]}"


NO_STOP = {"none", "no", "skip", "off", "no stop", "skip it", "never mind"}
WIDE_DETOUR = timedelta(minutes=20)  # RS5: a station they named may be further out of the way


def _noun(kind: str) -> str:
    if kind == CARPOOL:  # KS7: "a pick-up at Maya, Elm St on the way"
        return "a pick-up"
    found = kind_named(kind)
    return found.noun if found else ("a stop" if kind else "")


def _extra(station: Station) -> int:
    return max(0, -(-station.extra_seconds // 60))


def _duration(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} hr {rest} min" if rest else f"{hours} hr"


WHICH_TEXT = "Which event, or which address?"
SAME_PLACE = (
    "where they leave from and where they're going came out the same place on the map; check "
    "the address"
)
NOT_SURE = re.compile(r"Not sure where '(.+?)' is: ")
ASK_WHERE_TEXT = "I don't have an address for {phrase} yet. What is it?"
ASK_WHICH_PLACE = "Which place should the map open to?"
ASK_WHICH_TEXT = "Which event or address do you mean?"


def _asks(result: str) -> str:
    """F59a (reply 547): "Not sure where 'in-laws' is" needs an answer from them: the call
    is `asked`, not done, so an empty reply asks it instead of saying "Done."."""
    if (found := NOT_SURE.search(result)) is not None:
        raise ToolAsks(result, ASK_WHERE_TEXT.format(phrase=found.group(1)))
    return result


@tool(
    "drive_time",
    "How long the drive takes, and when to leave (that they're leaving now or have left, 'I'm "
    "leaving to get the kids', is say_leaving, not this): to their next event whose title has "
    "these words (event: 'pediatrics'; timed for arriving at its start, with traffic where it "
    "can), or to an address or a shop's or office's name (address: 'Safeway' is the nearest one "
    "to home; 'which Safeway?' and 'the closest one' are this too: never ask them which or for "
    "its address; leaving now). One of the two, the other ''; but with an event, address is where "
    "the event is, only when the calendar doesn't say or they gave a different one (it wins over "
    "the event's place); never where they leave from (that's from). from: where they'll leave "
    "from, when it isn't home: a place they named ('in-laws'), an address, or an event's words; "
    "'' for home or what they said before for that event (an event of theirs ending just before "
    "is used then); 'home' when they'll leave from home after all. arrive_by: HH:MM, when they "
    "want to be there, if earlier than the start ('arrive at 6:15' for a 6:30 visit: 18:15) or "
    "later, for a long event people come and go from ('arriving at 1:30' for an 11 am to 11 pm "
    "one: 13:30; never drop it to try again), '' for the start or what they said before; it's a "
    "24-hour clock (6:20 in the evening is 18:20); don't move the event for it. stop: a stop on "
    "the way, for an event, or with an address when they're leaving now ('if I leave now, where "
    "should I get gas?': nothing is kept or put on the calendar): 'gas' when they need gas on the "
    "way (Themi finds the station along the drive and times it; never name one yourself), a "
    "station's name they said ('the Costco instead': 'Costco'), 'none' to take it off ('skip the "
    "gas'); '' for no change. options: true only when they ask what the choices are; Themi then "
    "lists the best stations and keeps none until they pick one (then stop: its name). 'Which "
    "station?' or 'what's the address for the gas station?' is the event alone: its kept stop "
    "comes back with the address, so never search the web for it. An event under way (11 am to 11 "
    "pm, people come and go) is found too: pass its words and arrive_by, not its address. An "
    "arrival is kept only with an event. Never write a map link: the time-to-leave message has an "
    "Open in Maps button, and open_in_maps sends one. whose: 'me' (default) for their own events; "
    "a name for when that person leaves ('when does Dana have to leave?', 'what about his "
    "appointment?'): their next event today with a place, times only when that person keeps "
    "details private, never day_summary for this; 'everyone' for 'when do we have to leave?'. "
    "With a name or 'everyone', only event words count: from, arrive_by and stop are that "
    "person's own to change.",
    {
        "event": {"type": "string"},
        "address": {"type": "string"},
        "from": {"type": "string", "default": ""},
        "arrive_by": {"type": "string", "default": ""},
        "stop": {"type": "string", "default": ""},  # RS5
        "options": {"type": "boolean", "default": False},
        "whose": {"type": "string", "default": "me"},  # F73c, HH8
    },
)
async def drive_time(ctx: ToolContext, args: dict[str, Any]) -> str:
    try:
        return _asks(await _drive_time(ctx, args))
    except ToolFailed as exc:
        if NOT_SURE.search(str(exc)):
            _asks(str(exc))
        if str(exc) == WHICH_TEXT:
            raise ToolAsks(WHICH_TEXT, ASK_WHICH_TEXT) from exc
        raise


async def _drive_time(ctx: ToolContext, args: dict[str, Any]) -> str:
    travel = ctx.services.maybe(keys.travel)
    if travel is None:
        raise ToolFailed("Travel times aren't set up.")
    whose = str(args.get("whose") or "me").strip()
    alone = len(ctx.services.store.list_members()) == 1 and whose.lower() in EVERYONE
    if not alone and whose.lower() not in ("me", "myself", ctx.member.name.lower()):
        return await _leave_times(ctx, travel, args, whose)
    words, address = str(args["event"]).strip(), " ".join(str(args["address"]).split())
    start_from = " ".join(str(args.get("from") or "").split())
    stop_words = " ".join(str(args.get("stop") or "").split())
    arrive_by = str(args.get("arrive_by") or "").strip()
    try:
        if words:
            found = travel.next_event(ctx.member, words)
            if found is None:
                started = travel.just_started(ctx.member, words)
                if started is not None:  # F101c (bug #351): asked again on the way
                    return await _on_the_way(ctx, travel, started, args)
                private = travel.private_partners(ctx.member)
                hidden = (  # F73c: their leave times are still there, without the details
                    f" {' and '.join(private)} keeps calendar details private, so those events "
                    "aren't matched by words: drive_time with their name as whose gives their next "
                    "leave time today."
                    if private
                    else ""
                )
                raise ToolFailed(
                    f'No upcoming event of theirs matches "{words}" in the next two weeks.' + hidden
                )
            return await _drive_to(ctx, travel, found, args, start_from, address)
        if address and (stop_words or arrive_by):
            # F67d (reply 659): a stop or an arrival is kept only with an event; the drive to
            # a bare address dropped both and said "leaving now"
            at = travel.event_at(ctx.member, address)
            if isinstance(at, str):
                raise ToolFailed(at + " Nothing was changed.")
            if at is None and stop_words and not arrive_by:  # F101e: "if I leave now"
                if name_key(stop_words) not in NO_STOP:
                    return await travel.leave_now(
                        ctx, address, start_from, stop_words, options=bool(args.get("options"))
                    )
                return await travel.drive_to_address(address, ctx.member, start_from)
            if at is None:
                raise ToolFailed(
                    "Not timed: a time to be there (with or without a stop) is only kept for an "
                    f"event on the calendar, and none today is at {address}. Nothing was "
                    "changed: ask which event it's for, or add it with add_calendar_event "
                    "(its stop and arrive_by)."
                )
            return await _drive_to(ctx, travel, at, args, start_from, "")
        if address:
            return await travel.drive_to_address(address, ctx.member, start_from)
    except TravelError as exc:
        raise ToolFailed(f"No drive time: {exc}.") from exc
    raise ToolFailed(WHICH_TEXT)


async def _on_the_way(
    ctx: ToolContext, travel: TravelHeadsUps, found: tuple[Member, Entry], args: dict[str, Any]
) -> str:
    """F101c: an event that has just started, as they're driving there: its kept stop, or
    another one ("the Chevron instead"). No leave time: it's past."""
    owner, entry = found
    stop_words = " ".join(str(args.get("stop") or "").split())
    if stop_words:
        said = await travel.plan_stop(owner, entry, stop_words, options=bool(args.get("options")))
        if said.startswith("<data"):
            return said
        ctx.done.append(said)
        return f'Themi tells them itself, word for word: "{said}" Don\'t say it again.'
    began = travel.began(entry)
    kept = travel.stop_line(owner, entry)
    if not kept:
        raise ToolFailed(
            f"{began}, so there's no leave time, and no stop on the way is kept for it. For the "
            "drive from here, use address instead of event."
        )
    return as_data("calendars", f"{began}.\n{kept}") + "\nNo leave time: it has started."


async def _leave_times(
    ctx: ToolContext, travel: TravelHeadsUps, args: dict[str, Any], whose: str
) -> str:
    """F73c (reply 682): when someone else here leaves next today (or everyone, HH8: each of
    them), as the wall's leave card has it; a private calendar's times without its details."""
    store = ctx.services.store
    members = store.list_members()
    others = [m for m in members if m.id != ctx.member.id]
    if not others:
        raise ToolFailed("Whose leave time? There's no one else here to ask about.")
    said = named(ctx.request_text, ctx.member, members, around(store, ctx.member))
    everyone = whose.lower() in EVERYONE
    if everyone:  # "when do we leave?": those it names, else everyone
        asked = [said] if said is not None else others
    else:
        try:
            asked = [who_is(whose, ctx.member, store)]
        except NotOne as exc:
            if said is None:
                raise ToolFailed(f"Whose leave time? {exc}.") from exc
            asked = [said]
        if said is not None and whose.lower() not in ctx.request_text.lower():
            asked = [said]  # who they said, not who the model picked
    changes = [k for k in ("from", "arrive_by", "stop") if str(args.get(k) or "").strip()]
    if changes:
        name = and_list([m.name for m in asked])
        raise ToolFailed(
            f"Only {name} can change {name}'s plan (from, arrive_by, stop): "
            "nothing was changed. Ask without them for the leave time."
        )
    words = str(args.get("event") or "").strip()
    try:
        lines = [await travel.leave_today(ctx.member, one, words) for one in asked]
        if everyone:
            lines.insert(0, await travel.leave_today(ctx.member, ctx.member, words))
    except TravelError as exc:
        raise ToolFailed(f"No drive time: {exc}.") from exc
    return as_data("calendars", "\n".join(lines)) + "\nSay it as it is; no other details."


async def _drive_to(
    ctx: ToolContext, travel: TravelHeadsUps, found: tuple[Member, Entry], args: dict[str, Any],
    start_from: str, address: str,
) -> str:  # fmt: skip
    """The drive to an event found by its words (or, F67d, by its address today)."""
    owner, entry = found
    arrive_by = str(args.get("arrive_by") or "").strip()
    if not arrive_by and (asked := travel.when_there(owner, entry)) is not None:
        raise ToolAsks(*asked)  # F67d: under way, and no time to be there yet
    stop_said = ""
    stop_words = " ".join(str(args.get("stop") or "").split())
    if stop_words:  # RS5: a stop on the way, found and kept before the drive's timed
        stop_said = await travel.plan_stop(
            owner, entry, stop_words, options=bool(args.get("options"))
        )
        if stop_said.startswith("<data"):  # the options: nothing kept, no times yet
            return stop_said
    result = await travel.drive_to_event(
        ctx.member, owner, entry, ctx, start_from, address, arrive_by
    )
    if stop_said and ctx.done:
        ctx.done[-1] = f"{stop_said} {ctx.done[-1]}"
    if ctx.done:  # F41c: the leave line is Themi's own
        result += (
            f'\nThemi tells them itself, word for word: "{ctx.done[-1]}" Don\'t say '
            "the times again."
        )
    return result


@tool(
    "say_leaving",
    "They're on their way out now, or have just left: 'I'm leaving to get our kid now', "
    "'heading out', 'we're off', 'on my way to the dentist'. Turns off that event's reminder to "
    "leave and its getting-ready card on the wall, and says how long the drive is; call it "
    "every time they say so, even with no question. event: words from the event's title on "
    "their calendar ('pick up' for getting the kid), '' for the next one. who: 'me', or "
    "'everyone' when they said we ('we're leaving'), or 'not_yet' when they haven't left "
    "after all. Not for later ('we're leaving at 5'), a question ('if I leave now'), or "
    "where they'll leave from: those are drive_time.",
    {
        "event": {"type": "string", "default": ""},
        "who": {"type": "string", "enum": ["me", "everyone", "not_yet"], "default": "me"},
    },
)
async def say_leaving(ctx: ToolContext, args: dict[str, Any]) -> str:
    travel = ctx.services.maybe(keys.travel)
    if travel is None:
        raise ToolFailed("Travel times aren't set up.")
    words = " ".join(str(args.get("event") or "").split())
    return await travel.leaving_now(ctx.member, words, str(args.get("who") or "me"))


@tool(
    "show_leave_card",
    "They want the card for leaving on the wall: 'make sure the departure card is shown on the "
    "wall', 'show the leave card for the dentist', 'we're home, put the card up'. Plans the "
    "drive from home and puts the getting-ready card on the wall (with its heads-up when it's "
    "time). event: words from the event's title, '' for the next one to leave for. Never a "
    "rule: this is for one event, now.",
    {"event": {"type": "string", "default": ""}},
)
async def show_leave_card(ctx: ToolContext, args: dict[str, Any]) -> str:
    travel = ctx.services.maybe(keys.travel)
    if travel is None:
        raise ToolFailed("Travel times aren't set up.")
    return await travel.show_card(ctx.member, " ".join(str(args.get("event") or "").split()))


@tool(
    "open_in_maps",
    "Send a button that opens Google Maps with the drive, when they ask for a map link or "
    "directions ('give me a Google Maps link'). event: words of an event of theirs; address: a "
    "place or address they named; both '' for the drive just talked about (through its stop). "
    "Never write a map link yourself.",
    {
        "event": {"type": "string", "default": ""},
        "address": {"type": "string", "default": ""},
    },
)
async def open_in_maps(ctx: ToolContext, args: dict[str, Any]) -> str:
    """F101e (bug #351): "Give me a Google Maps link" had no tool, so the model wrote one."""
    travel = ctx.services.maybe(keys.travel)
    if travel is None:
        raise ToolFailed("Travel times aren't set up.")
    event, address = (" ".join(str(args.get(k) or "").split()) for k in ("event", "address"))
    trip = await travel.trip_to(ctx.member, event, address)
    if trip is None:
        raise ToolAsks("There's no drive they were told about lately.", ASK_WHICH_PLACE)
    by = f" (by way of {trip.stop.name}, {_short(trip.stop.address)})" if trip.stop else ""
    await travel.send_map(ctx, f"{trip.to}{by}", trip)
    return "Sent, with an Open in Maps button. Say nothing more about it."


@tool(
    "set_event_early",
    "Be there early for a kind of event, by words in its title, from now on: 'I like to be "
    "30 minutes early for tutoring' is words 'tutoring', minutes 30. Their leave and "
    "get-ready times for those events count from that. minutes 0 stops it. For one event "
    "only, use drive_time's arrive_by instead; for a place, the place's own minutes early.",
    {
        "words": {"type": "string", "description": "Words in the events' titles."},
        "minutes": {"type": "integer", "description": "Minutes early, 0 to 120."},
    },
)
async def set_event_early(ctx: ToolContext, args: dict[str, Any]) -> str:
    travel = ctx.services.maybe(keys.travel)
    if travel is None:
        raise ToolFailed("Travel times aren't set up.")
    words, minutes = " ".join(str(args["words"]).split()), int(args["minutes"])
    if not name_key(words):
        raise ToolFailed("Which events? Some words from their titles.")
    if not 0 <= minutes <= 120:
        raise ToolFailed("Early is between 0 and 120 minutes.")
    travel.set_early(ctx.member, words, minutes)
    if minutes == 0:
        return f"Done: no extra time for {words} any more."
    return f"Done: I'll plan to have them at {words} {minutes} minutes early."


@tool(
    "set_time_to_settle",
    "Their own time to arrive and settle in, from now on: minutes after parking and walking "
    "in, so they get there with time to spare ('I like 5 minutes to settle in when I get "
    "somewhere': 5). It moves their leave time earlier for every event they drive to; on a "
    "family-calendar event the largest of everyone going counts. minutes 0 stops it. Not "
    "getting ready (that moves only when the heads-up comes), not one kind of event "
    "(set_event_early), not parking at one place.",
    {"minutes": {"type": "integer", "description": "Minutes, 0 to 60."}},
)
async def set_time_to_settle(ctx: ToolContext, args: dict[str, Any]) -> str:
    minutes = int(args["minutes"])
    if not 0 <= minutes <= 60:
        raise ToolFailed("Time to settle in is between 0 and 60 minutes.")
    ctx.services.store.save_preferences(
        ctx.member, ctx.member.id, TravelPreferences, arrive_settle_minutes=minutes
    )
    if minutes == 0:
        return "Done: no time to settle in added any more."
    return f"Done: I'll have you leave {minutes} minutes earlier, to settle in when you get there."


@tool(
    "set_place_parking",
    "How long parking and the walk in take at a place, for everyone, from now on: 'parking at "
    "the children's hospital takes 15 minutes' (place 'children's hospital', minutes 15), or "
    "their answer to Themi's question about parking somewhere ('about 10, the garage is "
    "across the street': minutes 10, note 'garage across the street'). It comes off the leave "
    "time after the drive. place: its name or address as they said it, or the place Themi "
    "asked about. minutes: -1 when they gave no number. note: a few words worth keeping "
    "(where to park), '' if none. early: only for Themi's question whether a saved place's "
    "'arrive early' was for parking: 'for_parking' (yes: those minutes become its parking; "
    "minutes -1 keeps the same number), 'not_parking' (no: it stays), '' otherwise. "
    "'No idea' or a skip: don't call this. Not their own time to settle in "
    "(set_time_to_settle).",
    {
        "place": {"type": "string"},
        "minutes": {"type": "integer", "description": "0 to 60, or -1 when not said."},
        "note": {"type": "string", "default": ""},
        "early": {"type": "string", "default": ""},
    },
)
async def set_place_parking(ctx: ToolContext, args: dict[str, Any]) -> str:
    travel = ctx.services.maybe(keys.travel)
    if travel is None:
        raise ToolFailed("Travel times aren't set up.")
    minutes = int(args["minutes"])
    early = str(args.get("early") or "").strip()
    if early not in ("", "for_parking", "not_parking"):
        raise ToolFailed("early is 'for_parking', 'not_parking' or ''.")
    return await travel.set_parking(
        ctx.member, str(args["place"]), None if minutes < 0 else minutes,
        str(args.get("note") or ""), early,
    )  # fmt: skip


class _WithExtras:
    """FL3: the calendar reader as travel reads it: a person's events and what modules add
    (`TravelHeadsUps.extra_entries`), soonest first. Everything else is the reader's."""

    def __init__(
        self,
        reader: CalendarReader,
        extras: list[Callable[[Member, datetime, datetime], list[Entry]]],
    ) -> None:
        self._reader = reader
        self._extras = extras

    def entries(self, member: Member, start: datetime, end: datetime) -> list[Entry]:
        found = self._reader.entries(member, start, end)
        if not self._extras:
            return found
        for hook in self._extras:
            try:
                found += [e for e in hook(member, start, end)
                          if e.ends_at > start and e.starts_at < end]  # fmt: skip
            except Exception:
                log.exception("A module's travel entries failed")
        return sorted(found, key=lambda e: (e.starts_at, not e.all_day))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._reader, name)
