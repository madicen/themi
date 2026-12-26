"""FX4: the fridge's filters, kept in Maintenance.

With the maintenance module on, a "Fridge water filter" item is made once, when the fridge
is first read (an item the family already has is matched by its name), and a "Fridge
fresh-air filter" once the fridge reports one. While the fridge reports, an item is due by
what it says (10% or less left, or the fridge asking for a change) instead of its
every-N-days timing. The fridge goes on counting the old filter until someone resets it
there, so once a person logs a change, a low reading says nothing until the fridge has read
some life in the filter since (F113a). A filter's life jumping from under half to nearly full
is a new filter: the item is logged done by nobody (the fridge), so it's nobody's effort. The
due offer can put one on the things-to-buy list, named from the notes someone left when they
last changed it; no part number is guessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from themi import clock
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi_home import keys
from themi_home.connectors.thinq.fridge import REPLACE, FridgeReading
from themi_home.maintenance import Item, Maintenance

if TYPE_CHECKING:
    from themi_home.fridge_device import Change, FridgeDevice

DUE_AT = 10  # percent left, or less
OLD_BELOW = 50  # a jump from under this ...
NEW_ABOVE = 90  # ... to over this is a new filter
HEARD_WITHIN = timedelta(days=1)  # longer quiet: back to the item's interval
BUY_KIND = "fridge_filter"
BUY_LABEL = "Add one to buy"


@dataclass(frozen=True)
class Filter:
    key: str  # its row in fridge_filter_items
    name: str  # the Maintenance item's name
    percent: str  # the reading's field
    state: str
    interval_days: int  # when the fridge isn't reporting
    always: bool  # made even before the fridge reports one
    reset: str  # F113e: the last step of changing it


WATER = Filter(
    "water",
    "Fridge water filter",
    "water_filter_percent",
    "water_filter_state",
    180,
    True,
    "Reset the water filter on the fridge itself",
)
FRESH_AIR = Filter(
    "fresh_air",
    "Fridge fresh-air filter",
    "fresh_air_filter_percent",
    "fresh_air_filter_state",
    180,
    False,
    "Reset the air filter on the fridge itself",
)
FILTERS = (WATER, FRESH_AIR)
NEW_STEP = "Put in the new filter"  # the step before the reset, when they have none
NEW_FILTER_NOTES = "Logged by the fridge: the filter reads {percent}% (a new one)."


class FridgeFilters:
    def __init__(self, services: Services, fridge: FridgeDevice, maintenance: Maintenance):
        self.services = services
        self.db = services.store.db
        self.fridge = fridge
        self.maintenance = maintenance

    def install(self) -> None:
        self.fridge.listeners.append(self.saw)
        self.maintenance.reporters.append(self.due)
        self.maintenance.nudge_buttons.append(self.buttons)
        self.services.button_handlers[BUY_KIND] = self.on_buy

    # ----- the items ----------------------------------------------------------------------

    def ensure(self, reading: FridgeReading | None = None) -> None:
        """Make each filter's item once: the water filter always, the fresh-air one when the
        fridge reports it. An item already there is matched by its name; one a person
        removed isn't made again."""
        reading = reading if reading is not None else self.fridge.reading()
        for f in FILTERS:
            if (known := self._row(f)) is not None:
                self._add_reset_step(f, known)
                continue
            if not f.always and getattr(reading, f.percent) is None:
                continue
            item = self.maintenance.find(f.name) or self.maintenance.add_item(
                f.name, f.interval_days
            )
            self.db.execute(
                "INSERT INTO fridge_filter_items (filter, item_id) VALUES (?, ?)",
                (f.key, item.id),
            )
            self._add_reset_step(f, item.id)

    def _add_reset_step(self, f: Filter, item_id: int) -> None:
        """F113e: resetting the filter on the fridge (LG lets nothing else do it) is a step of
        the task, after the family's own. Added once, so one they take out stays out."""
        given = self.db.scalar(
            "SELECT reset_step FROM fridge_filter_items WHERE filter = ?", (f.key,)
        )
        item = None if given else self.maintenance.get(item_id)
        if item is None:
            return
        if not any("reset" in step.lower() for step in item.guide):
            self.maintenance.set_guide(item, [*(item.guide or (NEW_STEP,)), f.reset])
        self.db.execute("UPDATE fridge_filter_items SET reset_step = 1 WHERE filter = ?", (f.key,))

    def _row(self, f: Filter) -> int | None:
        row = self.db.one("SELECT item_id FROM fridge_filter_items WHERE filter = ?", (f.key,))
        return int(row["item_id"]) if row else None

    def filter_of(self, item: Item) -> Filter | None:
        return next((f for f in FILTERS if self._row(f) == item.id), None)

    # ----- due by the fridge --------------------------------------------------------------

    def reporting(self) -> FridgeReading | None:
        heard = self.fridge.heard()
        if heard is None or clock.now() - heard[0] > HEARD_WITHIN:
            return None
        return self.fridge.reading()

    def due(self, item: Item, today: date) -> bool | None:
        """Maintenance's reporter: due by the fridge's word while it reports, else no say."""
        f = self.filter_of(item)
        reading = self.reporting() if f is not None else None
        if f is None or reading is None:
            return None
        low = _low(f, reading)
        if low and self._old_one(f, item):
            return None
        return low

    def _old_one(self, f: Filter, item: Item) -> bool:
        """F113a: a person has changed it since the fridge last read any life in it, so what
        it reads is still the old filter's."""
        changed = self.maintenance.person_logged_at(item)
        if changed is None:
            return False
        fine = self.db.scalar("SELECT fine_at FROM fridge_filter_items WHERE filter = ?", (f.key,))
        return fine is None or changed > datetime.fromisoformat(fine)

    def _note_fine(self, change: Change) -> None:
        reading = self.fridge.reading()
        for f in FILTERS:
            if {f.percent, f.state} & change.before.keys() and _low(f, reading) is False:
                self.db.execute(
                    "UPDATE fridge_filter_items SET fine_at = ? WHERE filter = ?",
                    (clock.now().isoformat(), f.key),
                )

    # ----- a new filter -------------------------------------------------------------------

    async def saw(self, change: Change) -> None:
        self.ensure()
        self._note_fine(change)
        for f in FILTERS:
            if f.percent not in change.before or f.percent not in change.said:
                continue
            was, now = _number(change.before[f.percent]), _number(change.said[f.percent])
            if was is None or now is None or not (was < OLD_BELOW and now > NEW_ABOVE):
                continue
            item_id = self._row(f)
            item = self.maintenance.get(item_id) if item_id is not None else None
            if item is None:
                continue
            await self.maintenance.done_by_device(
                item, self.maintenance.today(), NEW_FILTER_NOTES.format(percent=now)
            )

    # ----- one to buy ---------------------------------------------------------------------

    def buy_name(self, item: Item) -> str:
        """The item's name, with the notes someone left when they last changed it (the
        filter they bought, say). The fridge's own notes don't name a filter."""
        for run in self.maintenance.runs(item, 20):
            if run.done_by is not None and run.notes:
                return f"{item.name} ({run.notes})"
        return item.name

    def buttons(self, item: Item) -> list[Button]:
        if self.filter_of(item) is None or not self._can_buy():
            return []
        return [Button(BUY_LABEL, BUY_KIND, {"item": item.id})]

    def _can_buy(self) -> bool:
        return self.services.maybe(keys.buying) is not None

    async def on_buy(self, event: InboundEvent) -> None:
        from themi_home.buying import ADD_CATEGORY, ADD_EXECUTOR

        assert event.button is not None
        item = self.maintenance.get(int(event.button.payload["item"]))
        if item is None or not self._can_buy():
            text = "That filter isn't in Maintenance any more."
        else:
            name = self.buy_name(item)
            outcome = await self.services.autonomy.stage(
                ADD_CATEGORY, event.member, f"Add {name} to Things to Buy",
                {"items": [{"name": name, "store": None}]}, ADD_EXECUTOR,
                interactive=True, requested=True,
            )  # fmt: skip
            text = outcome.message
        await self.services.outbox.send(event.member, text, priority=Priority.REPLY)


def _low(f: Filter, reading: FridgeReading) -> bool | None:
    """Whether the fridge says it's time for a new one; None when it says nothing of it."""
    percent, state = getattr(reading, f.percent), getattr(reading, f.state)
    if percent is None and state is None:
        return None
    return (percent is not None and percent <= DUE_AT) or state == REPLACE


def _number(value: str | None) -> int | None:
    try:
        return int(float(value)) if value is not None else None
    except ValueError:
        return None
