"""VA6: food around a trip.

- Fridge food best by while they're away (not the freezer) makes the template's "eat,
  freeze or toss" job, 2 days before, naming the items: "Best by while you're away: the
  lasagna (Friday), milk (Saturday)." Meal ideas already lean on food best by soon (FR3).
- Perishables on the open grocery list: once, the day before leaving, one staged ask to take
  them off (`trip_groceries_off`, supervised). Nothing is taken off without a yes. What
  comes off is kept with the trip, for VA7's order home.

Grocery orders aren't scheduled anywhere in Themi (a Safeway cart is filled when someone
asks), so there's no order to hold while away.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from themi import clock
from themi.autonomy import ExecutionContext
from themi.core.services import Services
from themi.core.wording import and_list
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.trip_ready import Need, TripReady
from themi_home.trips import Trip, Trips

CATEGORY = "trip_groceries_off"
EXECUTOR = "trips.groceries_off"
KEY = "groceries-off"

PERISHABLE = re.compile(
    r"\b(milk|cream|half and half|yogh?urt|kefir|cottage cheese|sour cream|"
    r"berr(y|ies)|strawberr(y|ies)|raspberr(y|ies)|blueberr(y|ies)|bananas?|avocados?|"
    r"lettuce|spinach|greens|salad|herbs?|cilantro|parsley|basil|mushrooms?|"
    r"bread|tortillas?|fresh|chicken|beef|pork|fish|salmon|shrimp|ground|deli|"
    r"tofu|hummus)\b",
    re.IGNORECASE,
)


def perishable(name: str) -> bool:
    return PERISHABLE.search(name) is not None


class TripFood:
    def __init__(self, services: Services, trips: Trips, ready: TripReady) -> None:
        self.services = services
        self.trips = trips
        self.ready = ready
        self.db = services.store.db

    def install(self) -> None:
        self.ready.conditions["fridge food"] = self.fridge_food
        self.trips.on_tick.append(self.tick)
        self.services.autonomy.executors.register(EXECUTOR)(self._execute)

    # ----- fridge food -------------------------------------------------------------------

    def best_by_away(self, trip: Trip) -> list[Any]:
        leftovers = self.services.maybe(keys.leftovers)
        if leftovers is None:
            return []
        return [
            item
            for item in leftovers.items()
            if item.best_by is not None
            and trip.leaves_on <= item.best_by <= trip.back_on
            and leftovers.place(item.place).kind != "freezer"
        ]

    def fridge_food(self, trip: Trip) -> Need:
        items = self.best_by_away(trip)
        if not items:
            return Need(False)
        named = [f"{item.what} ({item.best_by:%A})" for item in items]
        return Need(True, f"Best by while you're away: {and_list(named)}.")

    # ----- perishables on the grocery list -----------------------------------------------

    def perishables(self) -> list[str]:
        groceries = self.services.maybe(keys.groceries)
        if groceries is None:
            return []
        return [item.name for item in groceries.needed() if perishable(item.name)]

    async def tick(self, trip: Trip, now: datetime) -> None:
        if self.trips.phase(trip, now) not in ("getting_ready", "leaving"):
            return
        if self.trips.today() < trip.leaves_on - timedelta(days=1):
            return
        names = self.perishables()
        if not names or not self.trips.done_once(trip, KEY):
            return
        by = self.ready.on_behalf_of(trip)
        await self.services.autonomy.stage(
            CATEGORY, by,
            f"Take {and_list(names)} off the grocery list while you're away",
            {"trip": trip.id, "items": names}, EXECUTOR,
            expires=self.trips.leaves(trip) + timedelta(days=1),
        )  # fmt: skip

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        groceries = self.services.maybe(keys.groceries)
        if groceries is None:
            return "The grocery list isn't on any more."
        names = [str(n) for n in payload.get("items", [])]
        off = [n for n in names if groceries.finish(n, "removed")]
        if off:
            self.db.execute(
                "INSERT INTO trip_items (trip_id, key, member_id, task_id, note, made_at) "
                "VALUES (?, ?, NULL, NULL, ?, ?)",
                (int(payload["trip"]), KEY, json.dumps(off), to_utc_iso(clock.now())),
            )
        if not off:
            return "They were already off the list."
        return f"Took {and_list(off)} off the grocery list. I'll offer them back for coming home."

    def taken_off(self, trip: Trip) -> list[str]:
        """What came off the list for this trip, for the order home (VA7)."""
        names: list[str] = []
        for row in self.db.query(
            "SELECT note FROM trip_items WHERE trip_id = ? AND key = ?", (trip.id, KEY)
        ):
            names += json.loads(str(row["note"]))
        return names
