"""FL1: the flights Themi follows, and who flies on them (the Themi Flights Plan, "Finding
flights" and "Flight data").

A flight is one row of `flights`: the number as booked and the operating one followed, the
household day they named, its use (a pickup, a drop-off, our own flight), who drives, and
the last good reading. The people on it are `flight_travellers`: members, or guests (a name,
pronouns, a few habits). Nothing else reads these tables: the rest of Themi asks the
`Flights` service (`keys.flights`).

Readings come from the source (`FlightSource`, AirLabs), and each passes the plan's checks
before it moves anything. One of another leg of the same number is never this flight's (F112a:
UA 2199 is Los Angeles to San Francisco, then San Francisco to Denver). A codeshare is asked for
again by its operating flight, a reading that can't be true is thrown away, and the nearest
operation of a number on another day is moved to the day asked, its scheduled clock times only
("usually due at..."). The calendar's own event for the flight beats those, until the day's own
reading comes. Calls are counted on the usage card; at the month's limit Themi stops asking, and
works from the last reading it has.

Only a flight number leaves the house, and only to the source: never a name.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Member
from themi.connectors.airports import AIRPORTS, WHERE
from themi.connectors.flights import FlightError, FlightSource, Reading, Route, doubtful
from themi.connectors.travel import Place, distance_km
from themi.core.calendar_view import Entry
from themi.core.services import Services
from themi.localtime import household_day, to_utc_iso
from themi.usage import UsageBook

log = logging.getLogger(__name__)

Use = Literal["pickup", "dropoff", "ours"]
USES: tuple[Use, ...] = ("pickup", "dropoff", "ours")
Meet = Literal["curb", "park"]
METER_KEY = "airlabs.calls"
MONTH_LIMIT = 1000  # AirLabs' free key
THRIFTY = 800  # FL2: past this in a month, only today's flights, every 15 minutes
NEAREST_DAYS = 7  # another day's operation further off than this says nothing of the day
FAR_KM = 100  # F112a: an airport this near home is one they drive to
NUMBER = re.compile(r"^([A-Z0-9]{2})\s*-?\s*(\d{1,4})([A-Z]?)$")
# FL1: words that say a traveller's pronouns themselves ("Mom" is she), as a person names
# them: never a guess from a name.
RELATION_PRONOUNS = {
    **dict.fromkeys(
        "mom mum mother mama grandma granny nana gran grandmother sister aunt auntie niece "
        "daughter wife girlfriend".split(),
        "she",
    ),
    **dict.fromkeys(
        "dad father papa grandpa granddad grandfather brother uncle nephew son husband "
        "boyfriend".split(),
        "he",
    ),
}


def flight_number(said: str) -> str:
    """'UA 1532', 'ua1532', 'UA-1532' as 'UA1532'. Raises ValueError for anything that
    isn't an airline code and a flight number."""
    text = " ".join(str(said).upper().split())
    found = NUMBER.match(text)
    if found is None or not any(c.isalpha() for c in found.group(1)):
        raise ValueError(f"'{said}' isn't a flight number like 'UA 1532'")
    return f"{found.group(1)}{int(found.group(2))}{found.group(3)}"


def spaced(number: str) -> str:
    """'UA1532' as people write it: 'UA 1532'."""
    return f"{number[:2]} {number[2:]}" if len(number) > 2 else number


# F112a, `flight_told` keys
ROUTED = "routes"  # its legs were read: never asked for again
LEG_ASKED = "leg-asked"  # which leg it is was asked
PROBLEM = "problem"  # why there are no times yet
RETRY = "retry"  # the last look failed: "yes" while one more try is due
SOON = timedelta(hours=12)  # `schedules` reaches about this far


@dataclass(frozen=True)
class Found:
    """F112a: what a look at a flight found."""

    reading: Reading | None
    operating: str
    dep: str
    arr: str
    problem: str = ""  # why there's no reading: "failed", "calls", "unknown", "day"...
    choices: tuple[Route, ...] = ()  # the legs it could be, when nothing says which
    routed: bool = False  # the number's legs were read
    failed: bool = False  # the source couldn't be asked
    known: bool = True  # something knows the number
    checked: bool = True  # the source was asked, not only the calendar

    @property
    def asked_ok(self) -> bool:
        return self.checked and not self.failed


@dataclass(frozen=True)
class Traveller:
    id: int
    name: str
    member_id: int | None
    pronouns: str
    checks_bag: bool
    assistance: bool
    global_entry: bool
    precheck: bool = False  # FL6

    @property
    def guest(self) -> bool:
        return self.member_id is None


@dataclass(frozen=True)
class Flight:
    id: int
    number: str
    operating: str
    day: date
    use: Use
    driver_id: int | None
    bag: bool
    meet: Meet
    status: str
    reading: Reading | None
    read_at: datetime | None
    checked_at: datetime | None
    made_by: int | None
    travellers: tuple[Traveller, ...]
    done_at: datetime | None = None
    dep: str = ""  # F112a: the leg followed, once it's known
    arr: str = ""

    @property
    def watching(self) -> bool:
        return self.status == "watching"

    @property
    def codeshare(self) -> bool:
        return self.operating != self.number

    @property
    def lead(self) -> Traveller | None:
        """The one the messages are about (the first named)."""
        return self.travellers[0] if self.travellers else None


def _moment(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class Calls:
    """The source's calls this month, from the usage card (so a restart loses nothing)."""

    def __init__(self, usage: UsageBook | None, limit: int = MONTH_LIMIT) -> None:
        self.usage = usage
        self.limit = limit

    def used(self) -> int:
        return self.usage.month(METER_KEY).count if self.usage is not None else 0

    def allows(self) -> bool:
        """One more call stays inside the month's limit: Themi stops before it, never past."""
        return self.used() < self.limit

    def thrifty(self) -> bool:
        return self.used() >= THRIFTY


class Flights:
    def __init__(self, services: Services, source: FlightSource | None) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        self.source = source
        self.calls = Calls(services.usage)
        # F112a, set by the module: someone's calendar events, and where home is
        self.entries: Callable[[Member, datetime, datetime], Sequence[Entry]] | None = None
        self.home: Callable[[], Place | None] | None = None

    # ----- time -------------------------------------------------------------------------

    def tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def today(self, now: datetime | None = None) -> date:
        return household_day(self.store.list_members(), now or clock.now(), self.tz())

    def local(self, moment: datetime) -> datetime:
        return moment.astimezone(self.tz())

    # ----- travellers -------------------------------------------------------------------

    def _traveller(self, row: dict[str, Any]) -> Traveller:
        return Traveller(
            id=row["id"],
            name=row["name"],
            member_id=row["member_id"],
            pronouns=row["pronouns"],
            checks_bag=bool(row["checks_bag"]),
            assistance=bool(row["assistance"]),
            global_entry=bool(row["global_entry"]),
            precheck=bool(row["precheck"]),
        )

    def traveller(self, traveller_id: int) -> Traveller | None:
        row = self.db.one("SELECT * FROM flight_travellers WHERE id = ?", (traveller_id,))
        return self._traveller(row) if row else None

    def travellers(self) -> list[Traveller]:
        rows = self.db.query("SELECT * FROM flight_travellers ORDER BY member_id IS NULL, name")
        return [self._traveller(r) for r in rows]

    def for_member(self, member: Member) -> Traveller:
        """The member as a traveller (made the first time), with their own pronouns."""
        row = self.db.one("SELECT * FROM flight_travellers WHERE member_id = ?", (member.id,))
        if row is not None:
            return self._traveller(row)
        traveller_id = self.db.execute(
            "INSERT INTO flight_travellers (member_id, name, pronouns, made_at) "
            "VALUES (?, ?, ?, ?)",
            (member.id, member.name, _pronoun(member.pronouns), to_utc_iso(clock.now())),
        )
        found = self.traveller(traveller_id)
        assert found is not None
        return found

    def guest(self, name: str, pronouns: str = "") -> Traveller:
        """A guest by name ("Mom"), made the first time. Pronouns: as said, else the word's
        own ("Mom" is she), else they until someone says."""
        name = " ".join(name.split())[:40]
        if not name:
            raise ValueError("a traveller needs a name")
        said = _pronoun(pronouns) if pronouns else ""
        row = self.db.one(
            "SELECT * FROM flight_travellers WHERE member_id IS NULL AND lower(name) = lower(?)",
            (name,),
        )
        if row is not None:
            found = self._traveller(row)
            if said and said != found.pronouns:
                return self.change_traveller(found, pronouns=said)
            return found
        word = RELATION_PRONOUNS.get(name.lower().removeprefix("my ").strip(), "they")
        traveller_id = self.db.execute(
            "INSERT INTO flight_travellers (name, pronouns, made_at) VALUES (?, ?, ?)",
            (name, said or word, to_utc_iso(clock.now())),
        )
        found = self.traveller(traveller_id)
        assert found is not None
        return found

    def change_traveller(self, traveller: Traveller, **values: Any) -> Traveller:
        allowed = {"pronouns", "checks_bag", "assistance", "global_entry", "precheck", "name"}
        sets = {k: (int(v) if isinstance(v, bool) else v) for k, v in values.items()
                if k in allowed}  # fmt: skip
        if "pronouns" in sets:
            sets["pronouns"] = _pronoun(str(sets["pronouns"]))
        if sets:
            assignments = ", ".join(f"{k} = ?" for k in sets)
            self.db.execute(
                f"UPDATE flight_travellers SET {assignments} WHERE id = ?",
                (*sets.values(), traveller.id),
            )
        found = self.traveller(traveller.id)
        assert found is not None
        return found

    def spoken(self, traveller: Traveller | None, text: str) -> str:
        """Fixed text written with "she", in the traveller's pronouns."""
        from themi.accounts.spoken import spoken

        return spoken(text, traveller.pronouns if traveller else "they")

    def name_of(self, traveller: Traveller | None) -> str:
        return traveller.name if traveller else "them"

    # ----- flights ----------------------------------------------------------------------

    def get(self, flight_id: int) -> Flight | None:
        row = self.db.one("SELECT * FROM flights WHERE id = ?", (flight_id,))
        if row is None:
            return None
        people = self.db.query(
            "SELECT t.* FROM flight_people p JOIN flight_travellers t ON t.id = p.traveller_id "
            "WHERE p.flight_id = ? ORDER BY p.rowid",
            (flight_id,),
        )
        reading = Reading.from_json(json.loads(row["reading"])) if row["reading"] else None
        return Flight(
            id=row["id"],
            number=row["number"],
            operating=row["operating"],
            day=date.fromisoformat(row["day"]),
            use=row["use"],
            driver_id=row["driver_id"],
            bag=bool(row["bag"]),
            meet=row["meet"],
            status=row["status"],
            reading=reading,
            read_at=_moment(row["read_at"]),
            checked_at=_moment(row["checked_at"]),
            made_by=row["made_by"],
            travellers=tuple(self._traveller(p) for p in people),
            done_at=_moment(row["done_at"]),
            dep=row["dep"],
            arr=row["arr"],
        )

    def watching(self) -> list[Flight]:
        """Every flight being followed, soonest day first."""
        rows = self.db.query("SELECT id FROM flights WHERE status = 'watching' ORDER BY day, id")
        return [f for r in rows if (f := self.get(r["id"])) is not None]

    def between(self, first: date, last: date, *, every: bool = False) -> list[Flight]:
        """Flights on days first to last; `every`: cancelled ones too (the wall says so)."""
        statuses = "('watching', 'cancelled', 'done')" if every else "('watching')"
        rows = self.db.query(
            f"SELECT id FROM flights WHERE status IN {statuses} AND day >= ? AND day <= ? "
            "ORDER BY day, id",
            (first.isoformat(), last.isoformat()),
        )
        return [f for r in rows if (f := self.get(r["id"])) is not None]

    def far(self, flight: Flight, now: datetime | None = None) -> bool:
        """F112b: before the day before it, when the source isn't asked about it."""
        return self.today(now) < flight.day - timedelta(days=1)

    def same(self, number: str, day: date) -> Flight | None:
        row = self.db.one(
            "SELECT id FROM flights WHERE (number = ? OR operating = ?) AND day = ? "
            "AND status = 'watching'",
            (number, number, day.isoformat()),
        )
        return self.get(row["id"]) if row else None

    def follow(
        self,
        by: Member,
        number: str,
        day: date,
        use: Use,
        travellers: Sequence[Traveller],
        *,
        driver: Member | None = None,
        bag: bool | None = None,
        operating: str = "",
        reading: Reading | None = None,
    ) -> Flight:
        if use not in USES:
            raise ValueError(f"'{use}' isn't a pickup, a drop-off or our flight")
        if not travellers:
            raise ValueError("a flight needs someone on it")
        if bag is None:
            bag = any(t.checks_bag for t in travellers)
        now = clock.now()
        flight_id = self.db.execute(
            "INSERT INTO flights (number, operating, day, use, driver_id, bag, made_by, made_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                number,
                operating or number,
                day.isoformat(),
                use,
                driver.id if driver and use != "ours" else None,
                int(bag),
                by.id,
                to_utc_iso(now),
            ),
        )
        for traveller in dict.fromkeys(travellers):
            self.db.execute(
                "INSERT OR IGNORE INTO flight_people (flight_id, traveller_id) VALUES (?, ?)",
                (flight_id, traveller.id),
            )
        if reading is not None:
            self.db.execute(
                "UPDATE flights SET reading = ?, read_at = ?, checked_at = ? WHERE id = ?",
                (json.dumps(reading.as_json()), to_utc_iso(now), to_utc_iso(now), flight_id),
            )
        found = self.get(flight_id)
        assert found is not None
        return found

    def change(self, flight: Flight, **values: Any) -> Flight:
        """Who drives, the bag, meeting at the curb or parking, the use, the status, the
        number followed."""
        allowed = {"driver_id", "bag", "meet", "use", "status", "operating", "number", "day",
                   "dep", "arr"}  # fmt: skip
        sets: dict[str, Any] = {}
        for key, value in values.items():
            if key not in allowed:
                continue
            if isinstance(value, bool):
                value = int(value)
            elif isinstance(value, date):
                value = value.isoformat()
            sets[key] = value
        if sets.get("status") in ("done", "cancelled", "off"):
            sets["done_at"] = to_utc_iso(clock.now())
        if sets:
            assignments = ", ".join(f"{k} = ?" for k in sets)
            self.db.execute(
                f"UPDATE flights SET {assignments} WHERE id = ?", (*sets.values(), flight.id)
            )
        found = self.get(flight.id)
        assert found is not None
        return found

    def keep(self, flight: Flight, reading: Reading, now: datetime | None = None) -> Flight:
        """A good reading, kept as the flight's last."""
        now = now or clock.now()
        self.db.execute(
            "UPDATE flights SET reading = ?, read_at = ?, checked_at = ? WHERE id = ?",
            (json.dumps(reading.as_json()), to_utc_iso(now), to_utc_iso(now), flight.id),
        )
        found = self.get(flight.id)
        assert found is not None
        return found

    def clear_reading(self, flight: Flight) -> Flight:
        """FL5: a rebooked flight's reading was the old flight's."""
        self.db.execute(
            "UPDATE flights SET reading = NULL, read_at = NULL, checked_at = NULL, dep = '', "
            "arr = '' WHERE id = ?",
            (flight.id,),
        )
        for key in (ROUTED, LEG_ASKED, PROBLEM, RETRY):
            self.forget(flight, key)
        found = self.get(flight.id)
        assert found is not None
        return found

    def asked(self, flight: Flight, now: datetime | None = None) -> None:
        """Themi asked (whatever came back): the schedule counts from here."""
        self.db.execute(
            "UPDATE flights SET checked_at = ? WHERE id = ?",
            (to_utc_iso(now or clock.now()), flight.id),
        )

    def told(self, flight: Flight, key: str) -> str | None:
        row = self.db.one(
            "SELECT value FROM flight_told WHERE flight_id = ? AND key = ?", (flight.id, key)
        )
        return str(row["value"]) if row else None

    def tell_once(self, flight: Flight, key: str, value: str = "") -> bool:
        """Mark `key` said for the flight. True the first time."""
        return bool(
            self.db.update(
                "INSERT OR IGNORE INTO flight_told (flight_id, key, value, at) VALUES (?, ?, ?, ?)",
                (flight.id, key, value, to_utc_iso(clock.now())),
            )
        )

    def set_told(self, flight: Flight, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO flight_told (flight_id, key, value, at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (flight_id, key) DO UPDATE SET value = excluded.value, at = excluded.at",
            (flight.id, key, value, to_utc_iso(clock.now())),
        )

    def forget(self, flight: Flight, key: str) -> None:
        self.db.execute("DELETE FROM flight_told WHERE flight_id = ? AND key = ?", (flight.id, key))

    # ----- who hears ----------------------------------------------------------------------

    def driver(self, flight: Flight) -> Member | None:
        if flight.driver_id is None:
            return None
        try:
            return self.store.get_member(flight.driver_id)
        except Exception:  # gone from the household
            return None

    def audience(self, flight: Flight) -> list[Member]:
        """Who hears about it: the driver for a pickup or drop-off (else whoever followed
        it), each member flying for our own flight."""
        members = {m.id: m for m in self.store.list_members()}
        if flight.use == "ours":
            found = [members[t.member_id] for t in flight.travellers
                     if t.member_id is not None and t.member_id in members]  # fmt: skip
        else:
            found = [members[flight.driver_id]] if flight.driver_id in members else []
        if not found and flight.made_by in members:
            found = [members[flight.made_by]]  # type: ignore[index]
        return found

    # ----- the source ---------------------------------------------------------------------

    async def ask(self, number: str) -> Reading | None:
        """One reading for `number` from the source, its operating flight's for a codeshare.
        None when the source doesn't know it. Raises FlightError when it couldn't be asked
        (no source, out of calls, or the source failed)."""
        if self.source is None:
            raise FlightError("no flight source is set up")
        if not self.calls.allows():
            raise FlightError("out of calls for the month")
        reading = await self.source.flight(number)
        if reading is not None and reading.operating and reading.operating != number:
            if not self.calls.allows():
                raise FlightError("out of calls for the month")
            operated = await self.source.flight(reading.operating)
            if operated is not None:  # the operating flight's own row; the booked number kept
                reading = replace(operated, operating=operated.number, number=number)
        return reading

    def on_day(self, reading: Reading, day: date, use: Use) -> Reading | None:
        """The reading as the flight on `day`: itself when it's that day's, moved there
        (scheduled times only) when the nearest operation is another day's within a week,
        else None. The day is the arrival's for a pickup, the departure's otherwise."""
        moment, offset = (
            (reading.scheduled_arr, reading.arr_offset)
            if use == "pickup"
            else (reading.scheduled_dep, reading.dep_offset)
        )
        if moment is None:
            return None
        if offset is not None:
            there = (moment + timedelta(minutes=offset)).date()
        else:
            there = self.local(moment).date()
        apart = (day - there).days
        if apart == 0:
            return reading
        if abs(apart) > NEAREST_DAYS:
            return None
        return reading.moved_by(apart)

    # ----- which leg, and when (F112a) -------------------------------------------------------

    def near_home(self, code: str) -> bool | None:
        """Is the airport one they'd drive to? None when home or the airport isn't known."""
        home = self.home() if self.home is not None else None
        if home is None or code not in WHERE:
            return None
        return distance_km(home, Place(*WHERE[code])) <= FAR_KM

    def _likely(self, legs: list[tuple[str, str]], use: Use) -> list[tuple[str, str]]:
        """The legs that fit the use: a drop-off leaves from near home, a pickup lands there,
        our own does either."""
        if use == "dropoff":
            return [x for x in legs if self.near_home(x[0])]
        if use == "pickup":
            return [x for x in legs if self.near_home(x[1])]
        return [x for x in legs if self.near_home(x[0]) or self.near_home(x[1])]

    def booked(self, numbers: set[str], day: date, use: Use, members: Sequence[Member],
               dep: str = "") -> Reading | None:  # fmt: skip
        """The flight's own event on their calendars, as Gmail makes one ("Flight to Denver (UA
        2199)", at "San Francisco SFO"): that day's times. None when there isn't exactly one."""
        if self.entries is None:
            return None
        middle = datetime.combine(day, time(12), self.tz())
        found: dict[tuple[str, datetime], Reading] = {}
        for member in members:
            for e in self.entries(member, middle - timedelta(days=2), middle + timedelta(days=2)):
                event = booking(e)
                if event is None or event.number not in numbers:
                    continue
                if dep and event.dep_iata != dep:
                    continue
                if use == "pickup" and self.near_home(event.dep_iata):
                    continue  # it leaves from here: not the one someone lands on
                moment = event.scheduled_arr if use == "pickup" else event.scheduled_dep
                if moment is not None and self.local(moment).date() == day:
                    found[(event.dep_iata, e.starts_at)] = event
        return next(iter(found.values())) if len(found) == 1 else None

    def usual(self, number: str, routes: Sequence[Route], day: date, use: Use) -> Reading | None:
        """`routes`' usual time for the flight on `day`: provisional, as another day's is."""
        for back in (0, 1, -1) if use == "pickup" else (0,):
            for route in routes:
                leaves_on = day - timedelta(days=back)
                if route.days and leaves_on.weekday() not in route.days:
                    continue
                leaves = datetime.combine(leaves_on, route.leaves)
                dep_offset = self._offset_on(route.dep_offset, leaves)
                start = (leaves - timedelta(minutes=dep_offset)).replace(tzinfo=UTC)
                end = start + timedelta(minutes=route.minutes)
                arr_offset = self._offset_on(route.arr_offset, end.replace(tzinfo=None))
                if use == "pickup" and (end + timedelta(minutes=arr_offset)).date() != day:
                    continue
                return named(
                    Reading(
                        number=number, operating="", status="scheduled",
                        dep_iata=route.dep_iata, arr_iata=route.arr_iata,
                        scheduled_dep=start, scheduled_arr=end,
                        dep_offset=dep_offset, arr_offset=arr_offset, provisional=True,
                    )
                )  # fmt: skip
        return None

    def _offset_on(self, offset: int, moment: datetime) -> int:
        """An airport's offset on another day: where it keeps our time, ours that day (the
        clocks may change in between); elsewhere, as last seen."""
        tz = self.tz()
        ours = clock.now().astimezone(tz).utcoffset()
        then = moment.replace(tzinfo=tz).utcoffset()
        if ours is not None and then is not None and offset == ours.total_seconds() // 60:
            return round(then.total_seconds() / 60)
        return offset

    async def look(
        self,
        number: str,
        day: date,
        use: Use,
        members: Sequence[Member],
        *,
        operating: str = "",
        dep: str = "",
        arr: str = "",
        ask: bool = True,
        routes: bool = True,
        unsure: bool = False,
        kept: Reading | None = None,
    ) -> Found:
        """Everything known of a flight on a day: its leg, and the best times there are. In
        order: the source's own for that day, the calendar's event, the number's times on a
        day near it, its usual ones. `ask`: ask for the operation nearest now. `routes`: ask
        for the number's legs (once a flight). `unsure`: which leg it is has been asked, so
        no reading is taken for it."""
        problem, failed, known, asked = "", False, True, None
        try:
            asked = await self.ask(operating or number) if ask else None
        except FlightError as exc:
            log.info("%s not read: %s", number, exc)
            problem, failed = "failed" if self.calls.allows() else "calls", True
        else:
            if ask and asked is None:
                problem, known = "unknown", False
        flown = (asked.operating if asked is not None else "") or operating or number
        if asked is not None and (why := doubtful(asked)):
            log.info("%s: a reading thrown away (%s)", number, why)
            problem, asked = "doubt", None
        usual: list[Route] = []
        routed = False
        if routes and self.source is not None and self.calls.allows():
            try:
                usual = await self.source.routes(flown)
                routed = True
            except FlightError as exc:
                log.info("%s's legs not read: %s", flown, exc)
                failed = True
        event = self.booked({number, flown}, day, use, members, dep)
        if event is not None:
            dep = dep or event.dep_iata
        legs = list(dict.fromkeys(
            r.leg for r in usual if dep in ("", r.dep_iata) and arr in ("", r.arr_iata)
        ))  # fmt: skip
        if len(legs) > 1 and len(likely := self._likely(legs, use)) == 1:
            legs = likely
        if len(legs) == 1:
            dep, arr = legs[0]
            known = True
        elif len(legs) > 1 and not dep:
            choices = tuple(next(r for r in usual if r.leg == leg) for leg in legs)
            return Found(None, flown, dep, arr, "leg", choices, routed, failed)
        if unsure and not dep:
            return Found(None, flown, "", "", "leg", (), routed, failed)
        usual = [r for r in usual if r.leg == (dep, arr)]
        if event is None and dep:  # both legs on the calendar: now it's known which
            event = self.booked({number, flown}, day, use, members, dep)

        near = asked
        if near is not None and not self._same_leg(near, dep, arr, use):
            near, problem = None, "other"
        on = self.on_day(near, day, use) if near is not None else None
        if near is not None and on is None:
            problem = "day"
        if on is not None and not on.provisional:
            return Found(on, flown, dep, arr, "", (), routed, failed)
        rough = on or self.usual(number, usual, day, use)
        if rough is not None and on is None and asked is not None:
            rough = named(rough, asked)
        best = event or rough or kept
        if ask and dep and best is not None and self._soon(best) and self.calls.allows():
            exact = await self._scheduled(flown, dep, arr, day, use)
            if exact is not None:
                exact = replace(exact, number=number, operating=flown if flown != number else "")
                return Found(named(exact, rough or kept), flown, dep, arr, "", (), routed, failed)
        if event is not None:
            seen = rough or kept or asked  # its airports' names and offsets, when it has them
            offsets = rough or kept
            rough = replace(
                named(named(event, seen)),
                number=number,
                arr_iata=arr or (rough.arr_iata if rough else ""),
                dep_offset=offsets.dep_offset if offsets else None,
                arr_offset=offsets.arr_offset if offsets else None,
            )
            known = True
        return Found(rough, flown, dep, arr, "" if rough else problem or "day", (), routed,
                     failed, known)  # fmt: skip

    def _same_leg(self, reading: Reading, dep: str, arr: str, use: Use) -> bool:
        if not dep and not arr:  # not known yet: only one that could be theirs
            leg = (reading.dep_iata, reading.arr_iata)
            end = leg[1] if use == "pickup" else leg[0]
            return use == "ours" or self.near_home(end) is not False
        if dep and reading.dep_iata != dep:
            return False
        return not arr or reading.arr_iata == arr or reading.status == "diverted"

    def _soon(self, reading: Reading) -> bool:
        now = clock.now()
        ends = (reading.scheduled_dep, reading.scheduled_arr)
        return any(t is not None and abs(t - now) <= SOON for t in ends)

    async def _scheduled(
        self, number: str, dep: str, arr: str, day: date, use: Use
    ) -> Reading | None:
        """The leg's own row in the hours around now, when the nearest operation is another's."""
        assert self.source is not None
        try:
            rows = await self.source.scheduled(number, dep)
        except FlightError as exc:
            log.info("%s from %s not read: %s", number, dep, exc)
            return None
        for row in rows:
            if doubtful(row) or not self._same_leg(row, dep, arr, use):
                continue
            found = self.on_day(row, day, use)
            if found is not None and not found.provisional:
                return found
        return None

    def settle(self, flight: Flight, found: Found) -> Flight:
        """Keep what a look settled: the leg, the number flown, that the legs were asked for,
        and why there are no times."""
        if (found.dep, found.arr) != (flight.dep, flight.arr) or found.operating != (
            flight.operating
        ):
            flight = self.change(flight, dep=found.dep, arr=found.arr, operating=found.operating)
        if found.routed:
            self.tell_once(flight, ROUTED)
        if found.problem and flight.reading is None:
            self.set_told(flight, PROBLEM, found.problem)
        else:
            self.forget(flight, PROBLEM)
        if found.failed:  # one more try soon, then the usual pace
            self.set_told(flight, RETRY, "no" if self.told(flight, RETRY) else "yes")
        elif found.asked_ok:
            self.forget(flight, RETRY)
        return flight

    async def read(self, flight: Flight, *, ask: bool = True) -> Found:
        """Look again at a followed flight: the reading to keep (None: keep the last), and why
        there's none. `ask` False looks only at the calendar, and at the number's legs when
        they've never been read."""
        found = await self.look(
            flight.number, flight.day, flight.use, self.audience(flight),
            operating=flight.operating, dep=flight.dep, arr=flight.arr, ask=ask,
            routes=self.told(flight, ROUTED) is None,
            unsure=self.told(flight, LEG_ASKED) is not None, kept=flight.reading,
        )  # fmt: skip
        new, kept = found.reading, flight.reading
        if new is not None and new.provisional and kept is not None:
            if not kept.provisional:
                return replace(found, reading=None, problem="moved on")
            if kept.booked and not new.booked:  # a usual time never beats the booking's
                return replace(found, reading=None)
        return replace(found, checked=ask)


BOOKED = re.compile(r"^Flight to (?P<city>.+?) \((?P<number>[A-Z0-9]{2} ?\d{1,4})\)$")
ENDS_IN_CODE = re.compile(r"\b([A-Z]{3})$")


def booking(entry: Entry) -> Reading | None:
    """F112a: a calendar event that is a flight's booking, as a reading; else None. Anyone's
    own words ("Pick up Mom, UA 1532") aren't: their times are the person's."""
    title = BOOKED.match(" ".join(entry.title.split()))
    place = ENDS_IN_CODE.search((entry.location or "").strip())
    if title is None or place is None or entry.all_day or entry.source:
        return None
    if entry.ends_at <= entry.starts_at:
        return None
    try:
        number = flight_number(title.group("number"))
    except ValueError:
        return None
    return Reading(
        number=number, operating="", status="scheduled", dep_iata=place.group(1), arr_iata="",
        arr_city=title.group("city")[:40], scheduled_dep=entry.starts_at,
        scheduled_arr=entry.ends_at, provisional=True, booked=True,
    )  # fmt: skip


def named(reading: Reading, other: Reading | None = None) -> Reading:
    """The reading with its airports' names, cities and countries filled in where it has none:
    from another reading of the same number, else the table."""
    known: dict[str, tuple[str, str, str]] = {
        a.code: ("", a.town, a.country) for a in AIRPORTS.values()
    }
    if other is not None:
        for code, *words in (
            (other.dep_iata, other.dep_name, other.dep_city, other.dep_country),
            (other.arr_iata, other.arr_name, other.arr_city, other.arr_country),
        ):
            if code and any(words):
                known[code] = (words[0], words[1], words[2])
    d = known.get(reading.dep_iata, ("", "", ""))
    a = known.get(reading.arr_iata, ("", "", ""))
    return replace(
        reading,
        dep_name=reading.dep_name or d[0], dep_city=reading.dep_city or d[1],
        dep_country=reading.dep_country or d[2],
        arr_name=reading.arr_name or a[0], arr_city=reading.arr_city or a[1],
        arr_country=reading.arr_country or a[2],
    )  # fmt: skip


def _pronoun(value: str) -> str:
    word = str(value or "").lower().split("/")[0].strip()
    return word if word in ("she", "he", "they") else "they"
