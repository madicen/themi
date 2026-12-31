"""IN16a, IN16b: what the household's machines say, whichever brand they are.

A brand's connector is a `Source`: it reads a machine and hands over a reading in plain terms
(`themi_home.machine_readings`). `Machines` compares that with what was kept, keeps it, and
tells the features once what changed: the laundry, the dishwasher's check-offs and the
vacuum's, feeders' and litter box's chores listen here, never to a brand.

- "Can't tell" is its own answer. It changes nothing: a run that was going is still going, and
  a problem its source can't see stays as it was.
- A reading is a state; a `CycleEvent` or a `ProblemEvent` is a change.
- The first reading of a machine is only the starting point, except where a run already going
  is news too (`FROM_FIRST`).
- A source that can't be reached raises `CantRead`, and the last reading stays, with its time.

IN16c: a machine two services have is one device, read from the one an admin chose. Whether a
newly linked one is a machine they have is asked, never guessed from its name.

The oven and the fridge keep their own code: each has one brand and many details. Asked how
they are, the module that owns one answers (`Owner`).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol

from themi import clock
from themi_home import keys
from themi_home.connectors.device_log import DeviceLog
from themi_home.machine_readings import (
    FINISHED,
    IDLE,
    PART,
    RUNNING,
    WHERE_KINDS,
    CantRead,
    CycleReading,
    NeedsReading,
    Reading,
    VacuumReading,
    table_of,
)

if TYPE_CHECKING:
    from themi.accounts import AccountStore, Device, DeviceSource
    from themi.accounts.store import Actor
    from themi.core.services import Services

log = logging.getLogger(__name__)

CYCLES = ("washer", "dryer", "dishwasher")  # the machines that run a load, start to end
FROM_FIRST = ("dishwasher",)  # one that's running when it's first seen has started

# What a source can report of one of those
STATE, MINUTES_LEFT = "state", "minutes_left"

# A machine's last state is kept as its brand says it, which is what Accounts shows. LG's are
# kept as the three; Home Connect's are these, and its few others mean it isn't running.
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


@dataclass(frozen=True)
class CycleEvent:
    device_id: int
    appliance: str | None  # None while nobody has said what it is
    state: str
    at: datetime
    began: bool = False  # a run started
    ended: bool = False  # the run that was going is over


@dataclass(frozen=True)
class ProblemEvent:
    """A problem starting, or in new words, or (`gone`) no longer shown. `room`: where a
    vacuum is, when its map says."""

    device_id: int
    kind: str
    detail: str
    at: datetime
    gone: bool = False
    room: str | None = None
    batch: tuple[str, ...] = ()  # F115: the worn parts found by the same read, this one too


class Source(Protocol):
    """One brand's (or one hub's) way of reading machines."""

    provider: str  # as in `devices`
    name: str  # as a person knows it ("LG ThinQ")

    def reports(self, device: Device) -> frozenset[str]:
        """Which parts of a reading, or kinds of problem, it can fill in for this machine."""
        ...

    async def read(self, device: Device) -> Reading:
        """How it is now, kept as a scheduled reading would be. `CantRead` when it can't."""
        ...


class VacuumSource(Source, Protocol):
    """One that can send a vacuum somewhere. `CantRead` when it can't be reached."""

    clears_alerts: bool  # it can clear what the vacuum goes on showing (`resolve`)
    resets_parts: bool  # it can set a part's counter back to new (`reset_part`)

    async def read(self, device: Device) -> VacuumReading: ...

    async def resolve(self, device: Device, code: int) -> None:
        """Clear the alert it shows."""
        ...

    async def reset_part(self, device: Device, part: str) -> None:
        """F115: the part (its words) is new or clean: count its wear from nothing."""
        ...

    async def send_home(self, device: Device) -> None: ...

    async def start_clean(self, device: Device) -> None: ...


class Owner(Protocol):
    """The module that owns a machine with code of its own (the oven, the fridge)."""

    apart: bool  # it isn't one of `devices`

    def linked(self) -> bool: ...

    async def status(self, device: Device | None) -> list[str]:
        """How each is now, a line each."""
        ...

    def at_a_glance(self) -> list[str]:
        """What's worth knowing on Home, from what was last seen."""
        ...


CycleListener = Callable[[CycleEvent], Awaitable[None]]
ProblemListener = Callable[[ProblemEvent], Awaitable[None]]
ReadingListener = Callable[["Device", Any], Awaitable[None]]  # its appliance's reading
Room = Callable[[], Awaitable[str | None]]


class Machines:
    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.kept = DeviceLog(store.db)
        self.sources: dict[str, Source] = {}
        self.owners: dict[str, Owner] = {}  # by appliance
        # By appliance: the open chores for one, in words, for when someone asks how it is
        self.chores: dict[str, Callable[[int], list[str]]] = {}
        self._cycles: list[tuple[frozenset[str], CycleListener]] = []
        self._problems: list[tuple[str, ProblemListener]] = []
        self._readings: list[tuple[str, ReadingListener]] = []

    def add(self, source: Source) -> None:
        self.sources[source.provider] = source

    def listen(self, appliances: Iterable[str], listener: CycleListener) -> None:
        """A run beginning or ending."""
        self._cycles.append((frozenset(appliances), listener))

    def on_problem(self, appliance: str, listener: ProblemListener) -> None:
        """A problem starting or going."""
        self._problems.append((appliance, listener))

    def on_reading(self, appliance: str, listener: ReadingListener) -> None:
        """Every reading of one, before what changed."""
        self._readings.append((appliance, listener))

    # ----- linking (IN16c) ------------------------------

    def linked(self, provider: str) -> set[str]:
        """The ids of the machines already linked there, read from it or not."""
        return {s.external_id for s in self.store.device_sources() if s.provider == provider}

    def link(
        self, by: Actor, provider: str, external_id: str, name: str, appliance: str | None
    ) -> Device | None:
        """A machine a service has that isn't linked yet. None when it may be one the household
        already has: nothing reads it until an admin says (`waiting`)."""
        if appliance is None or not self.could_be(provider, appliance):
            return self.store.add_device(by, provider, external_id, name, appliance)
        self.store.add_waiting_source(by, provider, external_id, name, appliance)
        return None

    def map(self, by: Actor, device: Device, appliance: str | None) -> Device | None:
        """What a linked device is, now that it's known. None as in `link`."""
        new = device.appliance is None and appliance is not None
        if new and appliance and self.could_be(device.provider, appliance):
            self.store.source_waits(by, device.id, appliance)
            return None
        return self.store.set_device_appliance(by, device.id, appliance)

    def could_be(self, provider: str, appliance: str) -> list[Device]:
        """The household's machines that one of `provider`'s could be: the same kind, and not
        one it has already."""
        has = {s.device_id for s in self.store.device_sources() if s.provider == provider}
        return [
            d for d in self.store.list_devices() if d.appliance == appliance and d.id not in has
        ]

    def waiting(self) -> list[DeviceSource]:
        """The ones an admin hasn't said about."""
        return [s for s in self.store.device_sources() if s.device_id is None]

    def service(self, provider: str) -> str:
        """What a person calls it ("LG ThinQ")."""
        source = self.sources.get(provider)
        return source.name if source is not None else provider.replace("_", " ").title()

    def ways(self, device: Device) -> list[DeviceSource]:
        """Every way it can be read, the chosen one too."""
        return [s for s in self.store.device_sources() if s.device_id == device.id]

    def unread(self, provider: str) -> list[DeviceSource]:
        """What a service has that isn't read from it."""
        read = {(d.provider, d.external_id) for d in self.store.list_devices()}
        return [
            s
            for s in self.store.device_sources()
            if s.provider == provider and (s.provider, s.external_id) not in read
        ]

    def could_report(self, device: Device, way: DeviceSource) -> frozenset[str] | None:
        """What it would say of the machine, read that way. None when what reads it is off."""
        source = self.sources.get(way.provider)
        if source is None:
            return None
        return source.reports(replace(device, provider=way.provider, external_id=way.external_id))

    # ----- asking ------------------------------

    def devices(self, appliance: str) -> list[Device]:
        """The ones something that's on can read."""
        return [
            d
            for d in self.store.list_devices()
            if d.appliance == appliance and d.provider in self.sources
        ]

    async def read(self, device: Device) -> Reading:
        return await self._source(device).read(device)

    def reports(self, device: Device) -> frozenset[str]:
        source = self.sources.get(device.provider)
        return source.reports(device) if source is not None else frozenset()

    def vacuum(self, device: Device) -> VacuumSource:
        """What works this vacuum."""
        return self._source(device)  # type: ignore[return-value]

    def word(self, device: Device) -> str | None:
        """How it was when last read, in the words it's kept as."""
        return self.kept.word(device.id)

    def problems(self, device: Device) -> dict[str, str]:
        """The problems a vacuum had when last read."""
        return self.kept.problems(VacuumReading.TABLE, device.id) or {}

    def _source(self, device: Device) -> Source:
        source = self.sources.get(device.provider)
        if source is None:
            raise CantRead("nothing that's on reads it")
        return source

    # ----- a load's run ------------------------------

    async def heard(self, device: Device, reading: CycleReading) -> CycleEvent | None:
        """Keep a reading, and tell whoever listens if it's a change. Returns the change."""
        word = reading.word or reading.state
        if not word:
            return None  # it can't tell, so what was known stays
        now = clock.now()
        before = self.kept.word(device.id)
        self.kept.said(device.id, word, now)
        event = self._change(device, reading.state, before, now)
        if event is not None:
            if event.began:
                self.kept.started(device.id, now)
            elif event.ended:
                self.kept.ended(device.id, now)
            for appliances, listener in self._cycles:
                if event.appliance in appliances:
                    await _tell(listener(event), event)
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

    # ----- what needs a person ------------------------------

    async def needs(self, device: Device, reading: NeedsReading, room: Room | None = None) -> int:
        """Keep a reading, and tell whoever listens which problems started or went. Returns
        how many. `room` asks where a vacuum is, for a problem that's about that."""
        now = clock.now()
        self.kept.said(device.id, reading.word, now)
        for appliance, told in self._readings:
            if appliance == device.appliance:
                await _tell(told(device, reading), "a reading")
        before = self.kept.problems(reading.TABLE, device.id)
        shown = dict(reading.problems)
        for kind, detail in (before or {}).items():
            if kind not in reading.sees:  # not seeing it isn't its being fixed
                shown.setdefault(kind, detail)
        self.kept.keep(reading.TABLE, device.id, shown, reading.kept(), now)
        if before is None:  # the starting point
            return 0
        events = [
            ProblemEvent(device.id, kind, detail, now, gone=True)
            for kind, detail in before.items()
            if kind not in shown
        ]
        for kind, detail in shown.items():
            if kind in before and (before[kind] == detail or not reading.RETELLS):
                continue
            where = await room() if room is not None and kind in WHERE_KINDS else None
            events.append(ProblemEvent(device.id, kind, detail, now, room=where))
        await self._tell_problems(device, events)
        return len(events)

    def settled(self, device_id: int, kind: str, words: str = "") -> bool:
        """A person saw to a problem. True when what reads the machine now can't tell about
        that kind, so nothing would ever say it's gone: it is. `words`: which worn part."""
        device = next((d for d in self.store.list_devices() if d.id == device_id), None)
        if device is None or device.provider not in self.sources or kind in self.reports(device):
            return False
        if kind == PART:
            self.kept.forget_part(device_id, words)
        elif table := table_of(device.appliance):
            self.kept.forget_problem(table, device_id, kind)
        return True

    async def worn(self, device: Device, low: dict[str, str]) -> int:
        """A vacuum's parts that are nearly worn out (name -> words), read now and then. Ones
        worn already at the first read are told too (F115): unlike a problem, nothing on the
        robot shows them, and they'd never change into news."""
        before = self.kept.parts(device.id, low)
        if before is None:
            return 0
        now = clock.now()
        new = tuple(part for name, part in low.items() if name not in before)
        events = [
            ProblemEvent(device.id, PART, part, now, gone=True)
            for name, part in before.items()
            if name not in low
        ] + [ProblemEvent(device.id, PART, part, now, batch=new) for part in new]
        await self._tell_problems(device, events)
        return len(events)

    async def _tell_problems(self, device: Device, events: list[ProblemEvent]) -> None:
        for event in events:
            for appliance, listener in self._problems:
                if appliance == device.appliance:
                    await _tell(listener(event), event)


async def _tell(telling: Awaitable[None], what: object) -> None:
    try:
        await telling
    except Exception:
        log.exception("A machine's listener failed for %s", what)


def machines_of(services: Services) -> Machines:
    """The household's one `Machines`, made by whichever module asks first: any of them can be
    on without the others."""
    found = services.maybe(keys.machines)
    if found is None:
        found = Machines(services.store)
        services.provide(keys.machines, found)
    return found
