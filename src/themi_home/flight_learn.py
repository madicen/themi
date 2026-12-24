"""FL8: learning the times (the Themi Flights Plan, "Learning").

Every default is replaced by what happened, the way walk-ins keep what someone said over the
map's guess: a said time wins, then a learned one, then the default.

- The gate to the curb, per traveller and airport (and a bag or not): "Got her" against the
  gate time.
- Taxi in, per airport: AirLabs' arrival against adsb.lol's plane stopped at the gate (FL9
  calls `observe`).
- Security and the walk to the gate, per airport, terminal and lane (PreCheck or not): "we're
  at the gate" in chat against when they were at the curb.

A learned time is the median of the last five, and only once there are three, so one odd
day doesn't swing it. Anyone can say a time (`flight_time`: "SFO security is more like 20
minutes"); the Flights page shows each with where it came from.
"""

from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from themi import clock
from themi.accounts import Member
from themi.core.services import Services
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.localtime import to_utc_iso
from themi_home.flight_book import Flight, Flights
from themi_home.flight_depart import Departures
from themi_home.flight_follow import FlightFollow
from themi_home.flight_pickup import Pickups
from themi_home.flight_times import BAG_DROP, WALK_TO_GATE

log = logging.getLogger(__name__)

What = Literal["curb", "taxi", "security"]
WHATS: dict[str, str] = {
    "curb": "From the gate to the curb",
    "taxi": "Taxi in",
    "security": "Security",
}
LAST = 5  # the median of a place's last five
ENOUGH = 3  # learned once there are this many
MOST = 180  # minutes: anything longer is something else, not a step


@dataclass(frozen=True)
class Learned:
    what: str
    place: str
    minutes: int
    source: str  # "said", "learned"
    seen: int = 0  # how many times it's been seen
    said_by: str = ""


def lane(precheck: bool) -> str:
    return "precheck" if precheck else "standard"


class FlightLearning:
    def __init__(
        self,
        services: Services,
        flights: Flights,
        follow: FlightFollow,
        pickups: Pickups,
        departures: Departures,
    ) -> None:
        self.services = services
        self.flights = flights
        self.follow = follow
        self.pickups = pickups
        self.departures = departures
        self.db = services.store.db

    def install(self) -> None:
        self.pickups.learned.append(self.for_pickup)
        self.departures.learned.append(self.for_departure)
        self.follow.on_change.append(self.on_change)
        self.services.tools.register(flight_time)

    # ----- what's kept ------------------------------------------------------------------

    def observe(self, what: What, place: str, minutes: int, flight: Flight | None = None) -> bool:
        if not 0 < minutes <= MOST:
            log.info("A %s of %s minutes at %s isn't kept", what, minutes, place)
            return False
        self.db.execute(
            "INSERT INTO flight_observed (what, place, minutes, flight_id, at) "
            "VALUES (?, ?, ?, ?, ?)",
            (what, place, minutes, flight.id if flight else None, to_utc_iso(clock.now())),
        )
        return True

    def say(self, what: What, place: str, minutes: int, member: Member | None) -> None:
        self.db.execute(
            "INSERT INTO flight_said (what, place, minutes, member_id, at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (what, place) DO UPDATE SET minutes = excluded.minutes, "
            "member_id = excluded.member_id, at = excluded.at",
            (what, place, minutes, member.id if member else None, to_utc_iso(clock.now())),
        )

    def _said(self, what: str, place: str) -> Learned | None:
        row = self.db.one(
            "SELECT minutes, member_id FROM flight_said WHERE what = ? AND place = ?",
            (what, place),
        )
        if row is None:
            return None
        return Learned(what, place, row["minutes"], "said", said_by=self._name(row["member_id"]))

    def _learned(self, what: str, place: str) -> Learned | None:
        rows = self.db.query(
            "SELECT minutes FROM flight_observed WHERE what = ? AND place = ? "
            "ORDER BY at DESC, id DESC LIMIT ?",
            (what, place, LAST),
        )
        if len(rows) < ENOUGH:
            return None
        seen = self.db.scalar(
            "SELECT COUNT(*) FROM flight_observed WHERE what = ? AND place = ?", (what, place)
        )
        middle = round(statistics.median(r["minutes"] for r in rows))
        return Learned(what, place, middle, "learned", seen=int(seen or 0))

    def value(self, what: str, places: list[str]) -> Learned | None:
        """A said time wins (the most particular place first), then a learned one."""
        for place in places:
            if (said := self._said(what, place)) is not None:
                return said
        for place in places:
            if (learned := self._learned(what, place)) is not None:
                return learned
        return None

    def _name(self, member_id: int | None) -> str:
        member = next((m for m in self.services.store.list_members() if m.id == member_id), None)
        return member.name if member else ""

    # ----- places -----------------------------------------------------------------------

    def curb_places(self, flight: Flight) -> list[str]:
        here = self.pickups.here(flight)
        lead = flight.lead
        if here is None:
            return []
        found = [f"{here.code}:{lead.id}:{'bag' if flight.bag else 'carry'}"] if lead else []
        return [*found, here.code]

    def security_places(self, flight: Flight) -> list[str]:
        here = self.departures.here(flight)
        reading = flight.reading
        if here is None or reading is None:
            return []
        precheck = bool(flight.travellers) and all(t.precheck for t in flight.travellers)
        terminal = reading.dep_terminal or "-"
        return [f"{here.code}:{terminal}:{lane(precheck)}", here.code]

    # ----- for the timing ---------------------------------------------------------------

    def for_pickup(self, flight: Flight) -> dict[str, int]:
        found: dict[str, int] = {}
        here = self.pickups.here(flight)
        if here is None:
            return found
        if (taxi := self.value("taxi", [here.code])) is not None:
            found["taxi"] = taxi.minutes
        if (curb := self.value("curb", self.curb_places(flight))) is not None:
            found["gate_to_curb"] = curb.minutes
        return found

    def for_departure(self, flight: Flight) -> dict[str, int]:
        security = self.value("security", self.security_places(flight))
        return {"security": security.minutes} if security is not None else {}

    # ----- what happened ----------------------------------------------------------------

    async def on_change(self, flight: Flight) -> None:
        """Got her: the gate to the curb, once."""
        got = self.flights.told(flight, "got")
        if flight.use != "pickup" or flight.status != "done" or not got:
            return
        gate = self.pickups.gate(flight)
        places = self.curb_places(flight)
        if gate is None or not places or not self.flights.tell_once(flight, "learned-curb"):
            return
        minutes = round((datetime.fromisoformat(got) - gate).total_seconds() / 60)
        self.observe("curb", places[0], minutes, flight)

    def at_gate(self, member: Member, now: datetime) -> Flight | None:
        """ "We're at the gate": security and the walk, from the curb (and bag drop), once."""
        flight = next(
            (
                f
                for f in self.flights.watching()
                if f.use == "ours"
                and member.id in {t.member_id for t in f.travellers}
                and f.reading is not None
                and f.reading.actual_dep is None
                and (times := self.departures.times(f)) is not None
                and times.curb <= now <= times.boarding + timedelta(minutes=45)
            ),
            None,
        )
        if flight is None:
            return None
        times = self.departures.times(flight)
        places = self.security_places(flight)
        if times is None or not places or not self.flights.tell_once(flight, "learned-security"):
            return flight
        spent = (now - times.curb).total_seconds() / 60
        spent -= WALK_TO_GATE + (BAG_DROP if flight.bag else 0)
        self.observe("security", places[0], round(spent), flight)
        return flight

    # ----- the page ---------------------------------------------------------------------

    def shown(self) -> list[Learned]:
        """Each time kept, where it came from: said ones, then learned (or seen, not yet)."""
        found: list[Learned] = []
        for row in self.db.query("SELECT what, place FROM flight_said ORDER BY what, place"):
            if (said := self._said(row["what"], row["place"])) is not None:
                found.append(said)
        rows = self.db.query(
            "SELECT what, place, COUNT(*) AS seen FROM flight_observed GROUP BY what, place "
            "ORDER BY what, place"
        )
        for row in rows:
            learned = self._learned(row["what"], row["place"])
            found.append(
                learned or Learned(row["what"], row["place"], 0, "seen", seen=int(row["seen"]))
            )
        return found

    def place_words(self, place: str) -> str:
        """ "SFO", "SFO, terminal 2, PreCheck", "SFO, Mom, with a bag"."""
        parts = place.split(":")
        if len(parts) != 3:
            return place
        airport, middle, last = parts
        if last in ("precheck", "standard"):
            where = f", terminal {middle}" if middle != "-" else ""
            return f"{airport}{where}, {'PreCheck' if last == 'precheck' else 'standard lane'}"
        traveller = self.flights.traveller(int(middle)) if middle.isdigit() else None
        who = f", {traveller.name}" if traveller else ""
        return f"{airport}{who}, {'with a bag' if last == 'bag' else 'carry-on only'}"


# ----- the tool --------------------------------------------------------------------------

TIME_DESCRIPTION = (
    "Say how long a step at an airport takes, or that they're at the gate now. what: "
    "'security' ('SFO security is more like 20 minutes'), 'curb' (from the plane to the curb), "
    "'taxi' (landing to the gate), with the airport's code and the minutes; or 'at_gate' when "
    "someone flying says they've reached their gate (airport and minutes empty: Themi times "
    "it). Not for following a flight (follow_flight)."
)


@tool(
    "flight_time",
    TIME_DESCRIPTION,
    {
        "what": {"type": "string", "enum": ["security", "curb", "taxi", "at_gate"]},
        "airport": {"type": "string", "description": "The airport's three-letter code, or ''."},
        "minutes": {"type": "integer", "description": "Minutes, or 0 for at_gate."},
    },
)
async def flight_time(ctx: ToolContext, args: dict[str, Any]) -> str:
    learning = ctx.services.maybe(FlightLearning)
    if learning is None:
        raise ToolFailed("Flights isn't set up.")
    what = str(args.get("what") or "")
    if what == "at_gate":
        flight = learning.at_gate(ctx.member, clock.now())
        if flight is None:
            return (
                "No flight of theirs is boarding about now, so nothing was timed. Say so "
                "plainly, in a few words."
            )
        return "Timed: their time through security is kept for next time. Wish them a good flight."
    if what not in WHATS:
        raise ToolFailed(f"'{what}' isn't a step Themi times.")
    airport = str(args.get("airport") or "").strip().upper()
    if len(airport) != 3 or not airport.isalpha():
        raise ToolFailed("Which airport? Its three-letter code (SFO).")
    try:
        minutes = int(args.get("minutes") or 0)
    except (TypeError, ValueError):
        minutes = 0
    if not 0 < minutes <= MOST:
        raise ToolFailed(f"{minutes} minutes isn't a time for that: ask how long it takes.")
    learning.say(what, airport, minutes, ctx.member)  # type: ignore[arg-type]
    return (
        f"Kept: {WHATS[what].lower()} at {airport} is about {minutes} minutes from now on, over "
        "anything learned. Say so in a few words."
    )
