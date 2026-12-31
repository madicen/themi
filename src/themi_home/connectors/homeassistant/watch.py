"""IN17a: reading the household's machines through its Home Assistant.

One connection stays open, subscribed to the entities an admin chose for the machines that are
read from here, and to nothing else. `poll` looks after it once a minute: it opens it again when
it has dropped (Home Assistant sends every state then, so nothing needs catching up), and again
when what's chosen has changed.

- Unavailable: the machine isn't answering, so its last reading stays.
- An entity that's gone: told once, after `GONE_AFTER`, since a Home Assistant that's starting
  hasn't got everything yet. The machine's row on Accounts asks for another.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta

from themi import clock
from themi.accounts import AccountStore, Device, Member
from themi.localtime import to_utc_iso
from themi_home.connectors.homeassistant import readings
from themi_home.connectors.homeassistant.account import (
    LEFT,
    PROVIDER,
    STATE,
    WHY,
    HomeAssistantAccount,
    Machine,
)
from themi_home.connectors.homeassistant.link import (
    GO_HOME,
    START,
    Changes,
    Entity,
    HomeAssistantError,
    Link,
    TokenRefused,
)
from themi_home.machine_readings import CantRead, CycleReading, Reading, VacuumReading
from themi_home.machines import MINUTES_LEFT, Machines
from themi_home.machines import STATE as REPORTS_STATE

log = logging.getLogger(__name__)

GONE_AFTER = timedelta(minutes=15)
LONGEST_WORD, MOST_WORDS = 60, 20

Told = Callable[[str, str], Awaitable[None]]  # the words for an admin, and what makes it one


class HomeAssistantWatcher:
    provider = PROVIDER
    name = "Home Assistant"

    def __init__(
        self, store: AccountStore, account: HomeAssistantAccount, machines: Machines, tell: Told
    ) -> None:
        self.store = store
        self.account = account
        self.machines = machines
        self._tell = tell  # the admins
        self._link: Link | None = None
        self._subscribed: frozenset[str] = frozenset()
        self._now: dict[str, Entity] = {}  # the chosen entities, as last said
        self._changing = asyncio.Lock()
        machines.add(self)

    # ----- linking and choosing (the Accounts page) ------------------------------

    async def link(self, by: Member, address: str, token: str) -> None:
        await self.account.link(by, address, token)
        await self._drop()
        await self.poll()

    async def unlink(self) -> None:
        await self._drop()
        self.account.unlink()

    async def offered(self) -> list[Entity]:
        """What an admin chooses from: read now, for the page, and not kept."""
        link = await self.account.open()
        try:
            return await link.states()
        finally:
            await link.close()

    async def add(
        self, by: Member, name: str, appliance: str, entities: dict[str, str]
    ) -> Device | None:
        """A machine an admin chose. None when it may be one the household has."""
        with self.store.db.transaction():
            machine_id = self.account.add(name, appliance)
            self.account.choose(machine_id, entities)
            device = self.machines.link(by, PROVIDER, str(machine_id), name, appliance)
        await self.poll()
        return device

    async def choose(self, machine_id: int, entities: dict[str, str]) -> None:
        self.account.choose(machine_id, entities)
        await self.poll()

    async def remove(self, machine_id: int) -> None:
        self.account.remove(machine_id)
        await self.poll()

    async def say(self, machine_id: int, word: str, means: str) -> bool:
        """What a word means; the machine's reading changes with it."""
        if not self.account.say(machine_id, word, means):
            return False
        for device, machine in self._read_here():
            if machine.id == machine_id:
                await self._saw(device, machine)
        return True

    def connected(self) -> bool:
        return self._link is not None and self._link.alive

    # ----- the connection ------------------------------

    async def poll(self) -> int:
        """Scheduler job: keep the connection open, on what's chosen. Returns how many
        entities it's on."""
        async with self._changing:
            if not self.account.linked() or self.account.problem():
                return 0
            wanted = frozenset(
                e.entity_id for _, m in self._read_here() for e in m.entities.values()
            )
            try:
                await self._keep_open(wanted)
            except TokenRefused as exc:
                await self._refused(str(exc))
                return 0
            except HomeAssistantError as exc:
                log.warning("Home Assistant: %s", exc)
                await self._close()
                return 0
            for entity_id in wanted:
                if entity_id not in self._now:
                    self.account.missing(entity_id)
        await self._tell_gone()
        return len(wanted)

    async def close(self) -> None:
        await self._drop()

    async def _keep_open(self, wanted: frozenset[str]) -> None:
        if self._link is not None and self._link.alive and wanted == self._subscribed:
            try:
                await self._link.ping()
                return
            except HomeAssistantError:
                pass  # it had dropped: opened again now
        await self._close()
        if not wanted:
            return
        self._link = await self.account.open()
        self._subscribed = wanted
        await self._link.subscribe(wanted, self._changed)
        await self._link.ping()  # its first states have come before the answer

    async def _drop(self) -> None:
        async with self._changing:
            await self._close()

    async def _close(self) -> None:
        link, self._link = self._link, None
        self._subscribed, self._now = frozenset(), {}
        if link is not None:
            await link.close()

    async def _refused(self, why: str) -> None:
        await self._close()
        if self.account.broken(why):
            await self._tell(
                "Home Assistant no longer accepts Themi's token, so Themi can't read the "
                "machines it has. An admin can link it again on the website's Accounts page.",
                "token",
            )

    # ----- what it says ------------------------------

    def _read_here(self) -> list[tuple[Device, Machine]]:
        """The machines read from here now, not those read from somewhere else."""
        mine = {str(m.id): m for m in self.account.machines()}
        return [
            (d, mine[d.external_id])
            for d in self.store.list_devices()
            if d.provider == PROVIDER and d.external_id in mine
        ]

    async def _changed(self, changes: Changes) -> None:
        for entity in changes.now:
            if entity.entity_id in self._subscribed:
                self._now[entity.entity_id] = entity
                self.account.there(entity.entity_id)
        for entity_id in changes.gone:
            self._now.pop(entity_id, None)
            self.account.missing(entity_id)
        touched = {e.entity_id for e in changes.now}
        for device, machine in self._read_here():
            if any(c.entity_id in touched for c in machine.entities.values()):
                await self._saw(device, machine)

    async def _saw(self, device: Device, machine: Machine) -> Reading | None:
        reading = self._reading(machine)
        if isinstance(reading, VacuumReading):
            await self.machines.needs(device, reading)
        elif isinstance(reading, CycleReading):
            await self.machines.heard(device, reading)
        return reading

    def _reading(self, machine: Machine) -> Reading | None:
        """None when it isn't answering."""
        state = self._entity(machine, STATE)
        if state is None or not readings.answers(state):
            return None
        if machine.appliance == "vacuum":
            return readings.vacuum_reading(state, self._entity(machine, WHY))
        left = readings.minutes_left(self._entity(machine, LEFT), clock.now())
        return CycleReading(self._means(machine, state.state), left)

    def _entity(self, machine: Machine, role: str) -> Entity | None:
        chosen = machine.entities.get(role)
        return self._now.get(chosen.entity_id) if chosen is not None else None

    def _means(self, machine: Machine, said: str) -> str | None:
        """Running, finished or idle; None when it can't tell, or nobody has said."""
        word = readings.plain_word(said)[:LONGEST_WORD]
        if word in ("", readings.UNKNOWN) or readings.is_number(said):
            return None
        means = self.account.means(machine.id, word) or readings.WORDS.get(word)
        if means is None and len(self.account.unknown_words(machine.id)) < MOST_WORDS:
            self.account.met(machine.id, word)
        return means

    async def _tell_gone(self) -> None:
        names = {m.id: m.name for m in self.account.machines()}
        before = to_utc_iso(clock.now() - GONE_AFTER)
        for gone in self.account.newly_gone(before):
            await self._tell(
                f"Home Assistant doesn't have {gone.entity_id} any more, which Themi read for "
                f"{names[gone.machine_id]}. An admin can choose another on the website's "
                "Accounts page.",
                f"{gone.machine_id}-{gone.entity_id}",
            )

    def reports(self, device: Device) -> frozenset[str]:
        machine = next(
            (m for m in self.account.machines() if str(m.id) == device.external_id), None
        )
        if machine is None:
            return frozenset()
        if machine.appliance == "vacuum":
            return readings.VACUUM_SEES
        return frozenset({REPORTS_STATE, *((MINUTES_LEFT,) if LEFT in machine.entities else ())})

    # ----- working the vacuum (IN17b) ------------------------------

    clears_alerts = False
    resets_parts = False

    async def resolve(self, device: Device, code: int) -> None:
        raise CantRead("Home Assistant has no way to clear an alert")

    async def reset_part(self, device: Device, part: str) -> None:
        raise CantRead("Home Assistant has no way to reset a part's counter")

    async def send_home(self, device: Device) -> None:
        await self._tell_vacuum(device, GO_HOME)

    async def start_clean(self, device: Device) -> None:
        await self._tell_vacuum(device, START)

    async def _tell_vacuum(self, device: Device, action: str) -> None:
        """Only one read from here, and only when it's answering: Home Assistant can say it
        did something to a vacuum that isn't there."""
        machine = next((m for d, m in self._read_here() if d.id == device.id), None)
        if self._link is None or not self._link.alive:
            raise CantRead("Home Assistant isn't answering")
        state = self._entity(machine, STATE) if machine is not None else None
        if state is None or not readings.answers(state):
            raise CantRead("it isn't answering Home Assistant")
        try:
            await self._link.tell_vacuum(state.entity_id, action)
        except HomeAssistantError as exc:
            raise CantRead(str(exc).rstrip(".")) from exc

    # ----- asked (`themi_home.machines.Source`) ------------------------------

    async def read(self, device: Device) -> Reading:
        """What it says now. The connection has every change, so nothing is asked for."""
        machine = next((m for d, m in self._read_here() if d.id == device.id), None)
        if not self.connected():
            raise CantRead("Home Assistant isn't answering")
        reading = await self._saw(device, machine) if machine is not None else None
        if reading is None:
            raise CantRead("it isn't answering Home Assistant")
        return reading
