"""FL1: the flights Themi follows, and who flies on them (the Themi Flights Plan, "Finding
flights" and "Flight data").

A flight is one row of `flights`: the number as booked and the operating one followed, the
household day they named, its use (a pickup, a drop-off, our own flight), who drives, and
the last good reading. The people on it are `flight_travellers`: members, or guests (a name,
pronouns, a few habits). Nothing else reads these tables: the rest of Themi asks the
`Flights` service (`keys.flights`).

Readings come from the source (`FlightSource`, AirLabs), and each passes the plan's checks
before it moves anything: a codeshare is asked for again by its operating flight, a reading
that can't be true is thrown away, and the nearest operation of a number on another day is
moved to the day asked, its scheduled clock times only ("usually due at..."). Calls are
counted on the usage card; at the month's limit Themi stops asking, and works from the last
reading it has.

Only a flight number leaves the house, and only to the source: never a name.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Member
from themi.connectors.flights import FlightError, FlightSource, Reading, doubtful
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
        allowed = {"driver_id", "bag", "meet", "use", "status", "operating", "number", "day"}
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
            "UPDATE flights SET reading = NULL, read_at = NULL, checked_at = NULL WHERE id = ?",
            (flight.id,),
        )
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

    async def read(self, flight: Flight) -> tuple[Reading | None, str]:
        """Ask about a followed flight: the reading to keep (None: keep the last) and, when
        there's none, why ("" for a quiet miss)."""
        try:
            reading = await self.ask(flight.operating)
        except FlightError as exc:
            log.info("Flight %s not read: %s", flight.id, exc)
            return None, str(exc)
        if reading is None:
            return None, "the source doesn't know that flight"
        if why := doubtful(reading):
            log.info("Flight %s: a reading thrown away (%s)", flight.id, why)
            return None, why
        found = self.on_day(reading, flight.day, flight.use)
        if found is None:
            return None, "the source has no operation of it near that day"
        if found.provisional and flight.reading is not None and not flight.reading.provisional:
            return None, "the source has moved on to another day's"
        return found, ""


def _pronoun(value: str) -> str:
    word = str(value or "").lower().split("/")[0].strip()
    return word if word in ("she", "he", "they") else "they"
