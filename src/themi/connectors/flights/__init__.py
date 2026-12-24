"""FL1: where a flight's status comes from (the Themi Flights Plan, "Flight data").

A `FlightSource` answers for one flight number: the operation of that number nearest now, as
a `Reading`: its times in UTC, the airports and their countries, the arrival terminal, gate
and belt, how far along it is, and the plane's place. Sources parse their own answers into
this shape; nothing a source says is ever given to a model.

AirLabs (`airlabs.AirLabsClient`) is the one source so far. Only a flight number leaves the
house, never a traveller's name or a booking reference.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime, time, timedelta
from typing import Any, Literal, Protocol

# What a flight is doing, in Themi's words (each source maps its own onto these).
Status = Literal["scheduled", "departed", "landed", "cancelled", "diverted", "unknown"]
STATUSES: tuple[Status, ...] = (
    "scheduled",
    "departed",
    "landed",
    "cancelled",
    "diverted",
    "unknown",
)


class FlightError(Exception):
    """The source couldn't be asked: no network, a refusal, an answer that isn't one."""


@dataclass(frozen=True)
class Reading:
    """One answer about one flight. Times are UTC; None when the source didn't say."""

    number: str  # as asked or as the source names it ("UA1532")
    operating: str  # the operating flight of a codeshare ("UA1094"), "" when it's this one
    status: Status
    dep_iata: str
    arr_iata: str
    dep_country: str = ""  # ISO 3166 alpha-2 ("US")
    arr_country: str = ""
    dep_name: str = ""  # the airport's name, as the source has it
    arr_name: str = ""
    dep_city: str = ""
    arr_city: str = ""
    scheduled_dep: datetime | None = None
    estimated_dep: datetime | None = None
    actual_dep: datetime | None = None
    scheduled_arr: datetime | None = None
    estimated_arr: datetime | None = None
    actual_arr: datetime | None = None
    dep_terminal: str = ""
    dep_gate: str = ""
    arr_terminal: str = ""
    arr_gate: str = ""
    arr_baggage: str = ""
    percent: int | None = None  # 0 to 100, how far along
    aircraft: str = ""  # ICAO type ("B77W")
    hex: str = ""  # the plane's transponder code, for a position source
    lat: float | None = None
    lng: float | None = None
    alt: int | None = None  # metres
    speed: int | None = None  # km/h
    read_at: datetime | None = None  # when the source last updated it
    dep_offset: int | None = None  # minutes the departure airport is ahead of UTC
    arr_offset: int | None = None
    # FL1: the nearest operation was another day's, moved to the day asked: only its
    # scheduled clock times say anything ("usually due at...")
    provisional: bool = False
    # F112a: the scheduled times are that day's own, from the calendar's event for the flight
    booked: bool = False

    @property
    def departure(self) -> datetime | None:
        """When it leaves, best known: actual, else estimated, else scheduled."""
        return self.actual_dep or self.estimated_dep or self.scheduled_dep

    @property
    def arrival(self) -> datetime | None:
        """When it lands, best known: actual, else estimated, else scheduled."""
        return self.actual_arr or self.estimated_arr or self.scheduled_arr

    def as_json(self) -> dict[str, Any]:
        return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in asdict(self).items()}

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Reading:
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        for key, value in values.items():
            if isinstance(value, str) and (key.startswith(("scheduled_", "estimated_", "actual_"))
                                           or key == "read_at"):  # fmt: skip
                values[key] = datetime.fromisoformat(value)
        return cls(**values)

    def moved_by(self, days: int) -> Reading:
        """FL1: another day's operation as the same flight `days` later: scheduled times
        only (nothing live is true of another day)."""
        step = timedelta(days=days)
        return replace(
            self,
            status="scheduled",
            scheduled_dep=self.scheduled_dep + step if self.scheduled_dep else None,
            scheduled_arr=self.scheduled_arr + step if self.scheduled_arr else None,
            estimated_dep=None, actual_dep=None, estimated_arr=None, actual_arr=None,
            dep_gate="", arr_gate="", arr_baggage="", percent=None, hex="",
            lat=None, lng=None, alt=None, speed=None, provisional=True,
        )  # fmt: skip


LONG_FLIGHT = timedelta(minutes=60)  # past this, landing near takeoff is nonsense
TOO_SOON = timedelta(minutes=30)


def doubtful(reading: Reading) -> str:
    """FL1, the plan's "Checking the data": why a reading can't be believed, or "". An
    arrival before its departure, or within 30 minutes of takeoff on a longer flight (a
    codeshare's row with the departure's own times, as VA 8178's were)."""
    dep, arr = reading.departure, reading.arrival
    if dep is None or arr is None:
        return ""
    if arr <= dep:
        return "it lands before it leaves"
    planned = (
        reading.scheduled_arr - reading.scheduled_dep
        if reading.scheduled_arr and reading.scheduled_dep
        else None
    )
    if planned is not None and planned > LONG_FLIGHT and arr - dep < TOO_SOON:
        return "it lands within half an hour of leaving on a longer flight"
    return ""


@dataclass(frozen=True)
class Route:
    """F112a: one leg of a flight number, as it usually runs (AirLabs' `routes`): clock times
    at each end, and the weekdays it leaves on. A number can have several legs a day."""

    dep_iata: str
    arr_iata: str
    leaves: time  # the departure airport's clock
    minutes: int  # how long it takes
    dep_offset: int  # minutes the airport's clock is ahead of UTC, as last seen
    arr_offset: int
    days: frozenset[int] = frozenset()  # Monday is 0; empty: not said

    @property
    def leg(self) -> tuple[str, str]:
        return self.dep_iata, self.arr_iata


class FlightSource(Protocol):
    name: str  # "airlabs": its meter's and its page's name

    async def flight(self, number: str) -> Reading | None:
        """The operation of `number` nearest now, or None when the source doesn't know the
        number. Raises FlightError when it couldn't be asked."""
        ...

    async def routes(self, number: str) -> list[Route]:
        """F112a: the number's legs, as they usually run; [] when it has none."""
        ...

    async def scheduled(self, number: str, dep: str) -> list[Reading]:
        """F112a: the number's flights from `dep` in the hours around now."""
        ...

    async def check(self) -> None:
        """Raise FlightError when the key or the service doesn't work."""
        ...


__all__ = ["STATUSES", "FlightError", "FlightSource", "Reading", "Route", "Status", "doubtful"]
