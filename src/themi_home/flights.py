"""FL1: the Flights module (the Themi Flights Plan).

One flight watcher with three uses: meeting someone who lands (a pickup), getting someone
to their flight (a drop-off), and catching our own. Themi follows the flight, works out
when to leave, and speaks only when that time moves.

Its data comes from AirLabs (`themi.connectors.flights.airlabs`), with the household's free
key: 1,000 calls a month, counted on the usage card, and Themi stops before the limit. It
needs the travel module for drive times. Without a key it isn't set up.

Energy (the plan's "Energy"): no new signal. Every kind is `receptivity`; the time-bound
ones go at once and aren't held by burnout. A pickup's drive enters as the driver's travel
load (FL3); our flight as a trip's travel day (FL7).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import ClassVar

from themi.accounts import Member
from themi.accounts.household import HouseholdSettings
from themi.accounts.setting import setting
from themi.channels.kinds import MessageKind
from themi.connectors.flights import FlightError, FlightSource
from themi.connectors.flights.adsb import ADSB_URL, DAY_LIMIT, AdsbClient
from themi.connectors.flights.airlabs import AIRLABS_URL, AirLabsClient
from themi.connectors.travel import Place
from themi.core import keys as core_keys
from themi.core.calendar_view import Entry
from themi.migration import ownership as own
from themi.modules import Module, ModuleContext, ModuleSetup, Outside, Said, icons
from themi.modules.settings import ModuleSettings, env_field
from themi.storage.secrets import Secret
from themi.usage import Limits, Meter
from themi_home import home_groups
from themi_home.flight_book import METER_KEY, MONTH_LIMIT
from themi_home.groups import TRIPS

NAME = "flights"
AIRLABS_METER = Meter(
    METER_KEY,
    "AirLabs flights",
    "calls",
    group="Web",
    order=45,
    limits=Limits(
        per_month=MONTH_LIMIT,
        resets="UTC",
        source="AirLabs' free key: 1,000 calls a month (airlabs.co, probed 22 Dec 2026)",
        checked="2026-12",
    ),
)


class FlightsSettings(ModuleSettings):
    """FL1: the household's AirLabs key (free, no card: airlabs.co)."""

    module: ClassVar[str] = NAME
    airlabs_api_key: Secret | None = env_field(
        "AIRLABS_API_KEY",
        secret=True,
        ask="AirLabs API key",
        help="airlabs.co: sign up for the free plan (no card) and copy the API key",
    )
    airlabs_url: str = env_field("AIRLABS_URL", AIRLABS_URL, advanced=True)
    adsb_url: str = env_field("ADSB_URL", ADSB_URL, advanced=True)  # FL9


ADSB_METER = Meter(  # FL9
    "adsb.calls",
    "adsb.lol positions",
    "calls",
    group="Web",
    order=46,
    limits=Limits(
        per_day=DAY_LIMIT,
        resets="UTC",
        source="adsb.lol without a key: 500 requests a day per IP (adsb.lol docs, 23 Dec 2026)",
        checked="2026-12",
    ),
)


class FlightsHousehold(HouseholdSettings):
    """FL9: whether the last half-hour comes from adsb.lol."""

    module: ClassVar[str] = NAME
    adsb: bool = setting(
        False,
        "Watch the landing closely",
        "In a pickup's last half-hour, the plane's position every 2 minutes from adsb.lol "
        "(free, from volunteers' receivers): landed, taxiing, at the gate. Off, Themi checks "
        "AirLabs every 5 minutes.",
    )


# FL1 to FL6: what Flights says (the plan's "When Themi speaks"). All `receptivity`; those
# that can't wait go at once and aren't held by burnout (someone at the curb can't wait for
# a better hour).
MESSAGE_KINDS = (
    MessageKind("flight_watching", "receptivity"),
    MessageKind("flight_moved", "receptivity", timing="at_once"),
    MessageKind("flight_cancelled", "receptivity", timing="at_once"),
    MessageKind("flight_landed", "receptivity", timing="at_once"),  # FL3
    MessageKind("flight_check_in", "receptivity"),  # FL6
    MessageKind("flight_plan", "receptivity"),
    MessageKind("flight_changed", "receptivity", timing="at_once"),
)


class FlightsModule(Module):
    """Follows flights: a pickup, a drop-off, or our own."""

    name = NAME
    title = "Flights"
    group = TRIPS
    icon = icons.PLANE
    summary = (
        "Follows a flight for someone you're picking up, dropping off, or your own, and says "
        "when to leave, moving it when the flight moves."
    )
    outside = Outside("AirLabs and adsb.lol")
    sample = (
        Said("Mom's on UA 1532 Thursday, can you get her?", me=True),
        Said(
            "Got it: Mom's on UA 1532, Chicago to San Francisco, Thursday. It's due at the "
            "gate at 3:40 pm. I'll keep an eye on it."
        ),
    )
    aliases = ("flight tracking", "flight pickup", "airport pickup", "airport")
    cost = "Free (AirLabs' free key)"
    requires = ("travel",)
    optional = ("trips", "email_triage")  # FL5: flights found in email
    settings = FlightsSettings
    tool_groups = (home_groups.FLIGHTS,)
    migrations = Path(__file__).parent / "flights_schema"
    ownership = own.tables(
        {
            "flight_observed": own.HOUSEHOLD,  # FL8
            "flight_people": own.HOUSEHOLD,
            "flight_said": own.HOUSEHOLD,  # FL8
            "flight_seen": own.HOUSEHOLD,
            "flight_told": own.HOUSEHOLD,
            "flight_travellers": own.HOUSEHOLD,
            "flights": own.HOUSEHOLD,
        }
    )
    message_kinds = MESSAGE_KINDS
    household = FlightsHousehold

    def __init__(self, source: FlightSource, adsb: AdsbClient | None = None) -> None:
        self.source = source
        self.adsb = adsb  # FL9: used only when the household turns it on

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        s = setup.read(FlightsSettings)
        if s.airlabs_api_key is None:
            return None
        return cls(
            AirLabsClient(s.airlabs_api_key, base_url=s.airlabs_url or AIRLABS_URL),
            AdsbClient(base_url=s.adsb_url or ADSB_URL),
        )

    async def check(self) -> str | None:
        try:
            await self.source.check()
        except FlightError as exc:
            return str(exc)
        return None

    def install(self, ctx: ModuleContext) -> None:
        from themi.modules.web import MenuEntry
        from themi_google.travel import TravelHeadsUps
        from themi_home.flight_book import Flights
        from themi_home.flight_follow import FlightFollow, FlightWords
        from themi_home.flight_pickup import EVERY as PICKUP_EVERY
        from themi_home.flight_pickup import Pickups
        from themi_home.flight_wall import FlightWall
        from themi_home.flight_watch import EVERY as WATCH_EVERY
        from themi_home.flight_watch import FlightWatch, check_flight
        from themi_home.web import flight_pages
        from themi_home.web.flight_wall_pages import wall_part

        if hasattr(self.source, "tally"):
            self.source.tally = ctx.usage_meter(AIRLABS_METER)  # type: ignore[attr-defined]
        flights = ctx.provide(Flights(ctx.services, self.source))
        services = ctx.services

        def entries(member: Member, start: datetime, end: datetime) -> list[Entry]:
            reader = services.maybe(core_keys.calendars)
            return reader.entries(member, start, end) if reader is not None else []

        def home() -> Place | None:
            found = services.get(core_keys.travel).home()
            return found[1] if found is not None else None

        flights.entries, flights.home = entries, home  # F112a: a booking's event, home's airports
        words = FlightWords(flights)
        follow = ctx.provide(FlightFollow(ctx.services, flights, words))
        follow.install()
        watch = ctx.provide(FlightWatch(ctx.services, flights, words, follow))  # FL2
        watch.install()
        ctx.services.tools.register(check_flight)  # F112c
        pickups = ctx.provide(  # FL3: a pickup through travel's leave times
            Pickups(ctx.services, flights, words, follow, watch, ctx.get(TravelHeadsUps))
        )
        pickups.install()
        ctx.periodic("flights.pickup", PICKUP_EVERY, pickups.tick)
        ctx.periodic("flights.watch", WATCH_EVERY, watch.run)
        from themi_home.flight_depart import EVERY as DEPART_EVERY
        from themi_home.flight_depart import Departures

        departures = ctx.provide(  # FL6: our own flights and drop-offs
            Departures(ctx.services, flights, words, follow, watch, ctx.get(TravelHeadsUps))
        )
        departures.install()
        ctx.periodic("flights.depart", DEPART_EVERY, departures.tick)
        from themi_home.flight_learn import FlightLearning

        ctx.provide(FlightLearning(ctx.services, flights, follow, pickups, departures)).install()
        from themi_home.flight_close import EVERY as CLOSE_EVERY
        from themi_home.flight_close import CloseWatch

        if self.adsb is not None:
            self.adsb.tally = ctx.usage_meter(ADSB_METER)
        store = ctx.services.store
        close = CloseWatch(  # FL9: the last half-hour from adsb.lol, when it's on
            ctx.services, flights, watch, pickups, ctx.get(FlightLearning), self.adsb,
            lambda: store.household(FlightsHousehold).adsb,
        )  # fmt: skip
        ctx.provide(close).install()
        ctx.periodic("flights.close", CLOSE_EVERY, close.run)
        wall = FlightWall(flights, words, pickups, departures)
        ctx.wall(wall_part(wall))  # FL4, FL7
        from themi_home import keys

        if (trips := ctx.services.maybe(keys.trips)) is not None:  # FL7
            from themi_home.flight_trips import EVERY as TRIPS_EVERY
            from themi_home.flight_trips import FlightTrips

            flight_trips = FlightTrips(
                ctx.services, flights, trips, words=words, follow=follow, watch=watch,
                pickups=pickups, departures=departures, travel=ctx.get(TravelHeadsUps),
                wall=wall,
            )  # fmt: skip
            flight_trips.install()
            ctx.periodic("flights.trips", TRIPS_EVERY, flight_trips.run)
        from themi_home.flight_find import CALENDAR_EVERY, FlightFinder

        finder = FlightFinder(ctx.services, flights, follow, words)  # FL5
        finder.install()
        ctx.periodic("flights.calendar", CALENDAR_EVERY, finder.calendar)
        ctx.web(
            flight_pages.routes,
            MenuEntry(
                flight_pages.PAGE,
                "Flights",
                "The flights Themi is following, and who flies",
                22,
                icons.PLANE,
            ),
        )
