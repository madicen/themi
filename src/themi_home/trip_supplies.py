"""VA4: will it last the trip? The readiness list's supply conditions.

Every supply a device offers (`Services.supply_sources`) is checked against the trip's end
plus a day, with 20% to spare. One that won't last makes its template item due
("sani won't last" changes the cartridge; "granules due" tops them up), with the run-out
day in words on the task: "The CatGenie: about 9 cleans left at 3 a day, so it would run
out Saturday." A refill makes the condition stop holding, and the task closes.

A feeder that only says a word, or has no week of readings, is unsure: it never decides
anything, and the "fill all the feeders" job stays on for an empty house anyway.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, timedelta

from themi.core.services import Services
from themi_home.supplies import Supply
from themi_home.trip_ready import Need, TripReady
from themi_home.trips import Trip, Trips

log = logging.getLogger(__name__)

CONDITIONS = {"sani won't last": "sani-solution", "granules due": "granules"}


class TripSupplies:
    def __init__(self, services: Services, trips: Trips, ready: TripReady) -> None:
        self.services = services
        self.trips = trips
        self.ready = ready

    def install(self) -> None:
        for words, what in CONDITIONS.items():
            self.ready.conditions[words] = self._condition(what)

    def all(self) -> list[Supply]:
        found: list[Supply] = []
        for source in self.services.supply_sources:
            try:
                found += source()
            except Exception:
                log.exception("A supply source failed")
        return found

    def until(self, trip: Trip) -> date:
        return trip.back_on + timedelta(days=1)

    def short(self, trip: Trip, what: str | None = None) -> list[Supply]:
        """The supplies that won't last the trip (of one kind, or all)."""
        today = self.trips.today()
        return [
            s
            for s in self.all()
            if (what is None or s.what == what) and s.lasts(today, self.until(trip)) is False
        ]

    def _condition(self, what: str) -> Callable[[Trip], Need]:
        def condition(trip: Trip) -> Need:
            short = self.short(trip, what)
            today = self.trips.today()
            return Need(bool(short), " ".join(s.words(today) for s in short))

        return condition
