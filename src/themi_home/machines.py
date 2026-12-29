"""IN16a: what each machine says, in plain terms, whichever brand it is.

A brand's connector is a `Source`: it reads a machine and hands over a `CycleReading`
(running, finished or idle, and the minutes left). `Machines` compares that with what was
kept, keeps it, and tells the features once what changed: the laundry and the dishwasher's
check-offs listen here, never to a brand.

- "Can't tell" is its own answer: None, in a reading. It changes nothing: a run that was
  going is still going, and what's known next is compared with what was known before.
- A reading is a state; a `CycleEvent` is a change, with whether a run began or ended.
- The first reading of a machine is only the starting point, except where a run already going
  is news too (`FROM_FIRST`).
- A source that can't be reached raises `CantRead`, and the last reading stays, with its time.

The oven and the fridge keep their own code: each has one brand and many details.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

from themi import clock
from themi_home import keys
from themi_home.connectors.device_log import DeviceLog

if TYPE_CHECKING:
    from themi.accounts import Device
    from themi.core.services import Services
    from themi.storage.db import Database

log = logging.getLogger(__name__)

RUNNING, FINISHED, IDLE = "running", "finished", "idle"
CYCLES = ("washer", "dryer", "dishwasher")  # the machines that run a load, start to end
FROM_FIRST = ("dishwasher",)  # one that's running when it's first seen has started

# What a source can report of one of those
STATE, MINUTES_LEFT = "state", "minutes_left"

# A machine's last state is kept as its brand says it, which is what Accounts shows. LG's are
# kept as the three above; Home Connect's are these, and its few others mean it isn't running.
OFFLINE = "Offline"
KEPT_WORDS: dict[str, str | None] = {
    RUNNING: RUNNING,
    FINISHED: FINISHED,
    IDLE: IDLE,
    "Run": RUNNING,
    "Pause": RUNNING,  # a paused cycle still has its load in
    "Finished": FINISHED,
    OFFLINE: None,
}


def plain(word: str) -> str | None:
    """A kept word as running, finished or idle, or None when it says nothing either way."""
    return KEPT_WORDS.get(word, IDLE)


class CantRead(Exception):
    """The machine couldn't be read now; the message says why, for the log."""


@dataclass(frozen=True)
class CycleReading:
    """A washer, dryer or dishwasher, now. None is "can't tell", never "no"."""

    state: str | None
    minutes_left: int | None = None
    word: str = ""  # the brand's own word for the state, when it's kept as that


@dataclass(frozen=True)
class CycleEvent:
    device_id: int
    appliance: str | None  # None while nobody has said what it is
    state: str
    at: datetime
    began: bool = False  # a run started
    ended: bool = False  # the run that was going is over


class Source(Protocol):
    """One brand's (or one hub's) way of reading machines."""

    provider: str  # as in `devices`

    def reports(self, device: Device) -> frozenset[str]:
        """Which parts of a reading it can fill in for this machine."""
        ...

    async def read(self, device: Device) -> CycleReading:
        """How it is now, kept as a scheduled reading would be. `CantRead` when it can't."""
        ...


Listener = Callable[[CycleEvent], Awaitable[None]]


class Machines:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.kept = DeviceLog(db)
        self.sources: dict[str, Source] = {}
        self._listeners: list[tuple[frozenset[str], Listener]] = []

    def add(self, source: Source) -> None:
        self.sources[source.provider] = source

    def listen(self, appliances: Iterable[str], listener: Listener) -> None:
        self._listeners.append((frozenset(appliances), listener))

    # ----- asking ------------------------------

    async def read(self, device: Device) -> CycleReading:
        source = self.sources.get(device.provider)
        if source is None:
            raise CantRead("nothing that's on reads it")
        return await source.read(device)

    def reports(self, device: Device) -> frozenset[str]:
        source = self.sources.get(device.provider)
        return source.reports(device) if source is not None else frozenset()

    # ----- what a source read ------------------------------

    async def heard(self, device: Device, reading: CycleReading) -> CycleEvent | None:
        """Keep a reading, and tell whoever listens if it's a change. Returns the change."""
        word = reading.word or reading.state
        if not word:
            return None  # it can't tell, so what was known stays
        now = clock.now()
        before = self.db.one("SELECT state FROM device_states WHERE device_id = ?", (device.id,))
        self.kept.said(device.id, word, now)
        event = self._change(device, reading.state, before["state"] if before else None, now)
        if event is not None:
            if event.began:
                self.kept.started(device.id, now)
            elif event.ended:
                self.kept.ended(device.id, now)
            await self._tell(event)
        if reading.minutes_left is not None and reading.state == RUNNING:  # once it's a run
            self.ends_in(device, reading.minutes_left)
        return event

    def ends_in(self, device: Device, minutes: int) -> None:
        """F40b: the run that's going should end in `minutes`."""
        self.kept.ends_in(device.id, clock.now(), minutes)

    def _change(
        self, device: Device, state: str | None, before: str | None, now: datetime
    ) -> CycleEvent | None:
        if state is None:
            return None
        runs = device.appliance in CYCLES
        going = runs and self.kept.running(device.id)
        began = runs and state == RUNNING and not going
        ended = going and state != RUNNING
        if before is None:
            changed = began and device.appliance in FROM_FIRST
        elif (was := plain(before)) is None:  # it couldn't tell: only a run says what's new
            changed = began or ended
        else:
            changed = was != state
        if not changed:
            return None
        return CycleEvent(device.id, device.appliance, state, now, began, ended)

    async def _tell(self, event: CycleEvent) -> None:
        for appliances, listener in self._listeners:
            if event.appliance not in appliances:
                continue
            try:
                await listener(event)
            except Exception:
                log.exception("A machine's listener failed for %s", event)


def machines_of(services: Services) -> Machines:
    """The household's one `Machines`, made by whichever module asks first: any of them can be
    on without the others."""
    found = services.maybe(keys.machines)
    if found is None:
        found = Machines(services.store.db)
        services.provide(keys.machines, found)
    return found
