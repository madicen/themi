"""F20b: how the appliances are doing, when someone asks (Michael's bug #109).

"How much longer on the current wash cycle?" was answered "25 minutes left", and "And the
dryer?" "The dryer isn't running", both made up: no tool read the appliances. Now
`appliance_status` reads each one live (LG ThinQ for the washer and dryer, Home Connect for
the dishwasher, Roborock for the vacuum, V1, Tuya for the pet feeders, 32, CatGenie for the
litter box, CG1a, SmartHQ for the range's two ovens, OV2, LG ThinQ for the fridge,
FX2), keeps what it
saw as a poll would, and says the time left when the appliance reports it. One that can't be
read now is told as it was last seen, with the time, and one that was never seen says so.
Reading changes nothing in the house, so it isn't staged through the trust tiers.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from themi import clock
from themi.accounts import Device
from themi.core.services import Services
from themi.core.tools import ToolContext, tool
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.prompt import PromptFragment
from themi_home import home_groups, keys
from themi_home.groups import HOME
from themi_home.machine_readings import (
    FINISHED,
    RUNNING,
    CantRead,
    CycleReading,
    FeederReading,
    LitterReading,
    Reading,
    VacuumReading,
)
from themi_home.machine_words import day_words, minutes_words, time_words
from themi_home.machines import Machines, Owner, machines_of, plain

log = logging.getLogger(__name__)

APPLIANCES = ("washer", "dryer", "dishwasher", "vacuum", "feeder", "litter_box", "oven", "fridge")
IN_WORDS = ("vacuum", "feeder", "litter_box")  # their states are kept in words already
# What's said of one whose own module is off
UNREAD = {"fridge": "Themi doesn't read the fridge (the LG fridge module is off)."}
NONE_LINKED = (
    "No washer, dryer, dishwasher, vacuum, feeder, litter box, oven or fridge is linked to "
    "Themi, so "
    "Themi can't see them. An admin can link them on the website's Accounts page. Say so; "
    "don't guess how they're doing."
)
SAY_ONLY = (
    "That's all Themi can see of them: say it as it is, and never add a time or a state "
    "that isn't here."
)


class Appliances:
    def __init__(self, services: Services, machines: Machines) -> None:
        self.services = services
        self.machines = machines
        self.store = services.store
        self.db = services.store.db

    def install(self) -> None:
        self.services.provide(keys.appliances, self)
        self.services.tools.register(appliance_status)

    async def status(self, which: str) -> str:
        devices = [
            d
            for d in self.services.store.list_devices()
            if d.appliance in APPLIANCES and which in ("all", d.appliance)
        ]
        apart = self._apart(which)
        if not devices and not apart:
            if which == "all":
                return NONE_LINKED
            return f"No {which} is linked to Themi, so Themi can't see it. Say so; don't guess."
        lines = []
        for device in devices:
            owner = self.machines.owners.get(device.appliance or "")
            lines += [await self._line(device)] if owner is None else await owner.status(device)
        for owner in apart:
            lines += await owner.status(None)
        cooking = self.services.maybe(keys.cooking)
        timed = cooking is not None and cooking.timers is not None and cooking.timers.any_running()
        more = " For kitchen timers, use show_timers." if timed else ""  # F101f
        return "\n".join(lines) + "\n\n" + SAY_ONLY + more

    def at_a_glance(self) -> list[str] | None:
        """W2, the website's Home: what's worth knowing, from the states last seen (no reads,
        so the page never waits on an appliance). None when nothing is linked."""
        devices = [d for d in self.services.store.list_devices() if d.appliance in APPLIANCES]
        apart = self._apart("all")
        if not devices and not apart:
            return None
        states = {
            r["device_id"]: str(r["state"])
            for r in self.db.query("SELECT device_id, state FROM device_states")
        }
        lines = []
        for device in devices:
            state = states.get(device.id)
            if state is None:
                continue
            if device.appliance in IN_WORDS:
                lines.append(f"{device.name}: {state}")
                continue
            state = plain(state)
            if state == RUNNING:  # F40b, idea #196: when it'll finish, never when it began
                ends = self._ends(device)
                lines.append(f"{device.name}: running" + (f", done around {ends}" if ends else ""))
            elif state == FINISHED:
                ended = self._cycle(device, "ended_at")
                lines.append(f"{device.name}: finished" + (f" at {ended}" if ended else ""))
        for owner in apart:
            lines += owner.at_a_glance()
        return lines

    def _apart(self, which: str) -> list[Owner]:
        """The owners of machines that aren't in `devices` (the range's ovens)."""
        return [
            owner
            for appliance, owner in self.machines.owners.items()
            if owner.apart and which in ("all", appliance) and owner.linked()
        ]

    async def _line(self, device: Device) -> str:
        name = f"{device.name} ({device.appliance})"
        if device.appliance in UNREAD:  # its own module is off
            return f"{name}: {UNREAD[device.appliance]}"
        try:
            reading = await self.machines.read(device)
        except CantRead as exc:
            log.info("Couldn't read %s for a status question: %s", device.name, exc)
            return f"{name}: couldn't be read just now. {self._last_seen(device)}"
        if isinstance(reading, CycleReading) and reading.state is None:
            return f"{name}: couldn't be read just now. {self._last_seen(device)}"
        said = f"{name}, read just now: {self._words(device, reading)}."
        chores = self.machines.chores.get(device.appliance or "")  # F23d: and whose
        return " ".join([said, *(chores(device.id) if chores is not None else [])])

    def _words(self, device: Device, reading: Reading) -> str:
        if isinstance(reading, CycleReading):
            return self._cycle_words(device, reading)
        said = reading.word
        if isinstance(reading, VacuumReading):
            if reading.battery is not None:
                said += f", battery {reading.battery}%"
            if reading.problems:
                said += "; it needs a hand: " + "; ".join(reading.problems.values())
        elif isinstance(reading, FeederReading) and reading.last_fed is not None:
            at, portions = reading.last_fed
            said += f"; last fed {self._when(at)}, {portions} portion{'s' if portions != 1 else ''}"
        elif isinstance(reading, LitterReading):
            if reading.last_clean is not None:
                said += f"; last cleaned {self._when(reading.last_clean)}"
            if reading.settings:  # F63b
                said += f"; settings: {reading.settings}"
        return said

    def _when(self, moment: datetime) -> str:
        return time_words(self.store, moment) + day_words(self.store, moment)

    def _cycle_words(self, device: Device, reading: CycleReading) -> str:
        minutes = reading.minutes_left
        if reading.state == RUNNING:
            since = self._cycle(device, "started_at", open_only=True)
            said = "running" + (f" since {since}" if since else "")
            if minutes is None:
                return f"{said}; it doesn't say how long is left"
            done = time_words(self.store, clock.now() + timedelta(minutes=minutes))
            return f"{said}, {minutes_words(minutes)} left, done around {done}"
        if reading.state == FINISHED:
            ended = self._cycle(device, "ended_at")
            return "finished" + (f" at {ended}" if ended else "") + ", not running now"
        return "not running"

    def _last_seen(self, device: Device) -> str:
        row = self.db.one(
            "SELECT state, seen_at FROM device_states WHERE device_id = ?", (device.id,)
        )
        if row is None:
            return "Themi hasn't seen it yet, so its state isn't known."
        state = str(row["state"])
        seen = time_words(self.store, datetime.fromisoformat(row["seen_at"]))
        if device.appliance in IN_WORDS:
            return f"As of {seen} it was {state}."
        was = {RUNNING: "running", FINISHED: "finished"}.get(plain(state) or "", "not running")
        return f"As of {seen} it was {was}."

    def _cycle(self, device: Device, column: str, *, open_only: bool = False) -> str | None:
        """When its latest cycle started or ended, in words, if Themi saw it."""
        row = self.db.one(
            f"SELECT {column} AS at FROM appliance_cycles WHERE device_id = ?"
            + (" AND ended_at IS NULL" if open_only else f" AND {column} IS NOT NULL")
            + " ORDER BY id DESC LIMIT 1",
            (device.id,),
        )
        return time_words(self.store, datetime.fromisoformat(row["at"])) if row else None

    def _ends(self, device: Device) -> str | None:
        """F40b: when its running cycle should end, in words, if that's still ahead."""
        at = self.db.scalar(
            "SELECT ends_at FROM appliance_cycles WHERE device_id = ? AND ended_at IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (device.id,),
        )
        if not at or datetime.fromisoformat(str(at)) <= clock.now():
            return None
        return time_words(self.store, datetime.fromisoformat(str(at)))


@tool(
    "appliance_status",
    "How the washer, dryer, dishwasher, robot vacuum, pet feeder, litter box, oven or fridge "
    "is doing right now: running or not, the time left when the appliance says, what the "
    "vacuum needs, the feeder's food and last feeding, the litter box's sani-solution, errors "
    "and last clean, each oven's mode, temperature, timer and probe, and the fridge's door, "
    "what it and the freezer are set to, and its filters. Use it for any question about them "
    "('how long on the wash?', 'is the dryer done?', 'where's the vacuum?', 'has the cat been "
    "fed?', 'is the litter box ok?', 'is the oven still on?', 'is the fridge door shut?', "
    "'what's the freezer set to?'); never answer those from memory or the conversation. "
    "What's in the fridge (food) is show_fridge, not this.",
    {
        "appliance": {
            "type": "string",
            "enum": [*APPLIANCES, "all"],
            "description": "The one they asked about, or 'all'.",
        },
    },
)
async def appliance_status(ctx: ToolContext, args: dict[str, Any]) -> str:
    appliances = ctx.services.maybe(keys.appliances)
    if appliances is None:
        return NONE_LINKED
    return await appliances.status(args["appliance"])


# CR8a: the system prompt's rules about this module's feature.
PROMPT_RULES = (
    PromptFragment(
        "appliances.how-the-washer-dryer",
        "speak",
        80,
        """\
- How the washer, dryer, dishwasher, robot vacuum, oven or fridge is doing (running, done,
  time left, stuck, on, preheated, the fridge door, what it's set to) comes only from
  appliance_status, asked each time: never from memory or the conversation.""",
    ),
)


class AppliancesModule(Module):
    """F20b: asked how the appliances are doing, it reads them."""

    name = "appliances"
    title = "Appliances"
    group = HOME
    icon = icons.WASHER
    summary = "Answers how the washer, dryer, dishwasher and other appliances are doing."
    outside = STAYS_HOME
    sample = (
        Said("is the dryer done?", me=True),
        Said("Not yet. It's running, and should be done around 4:15 pm."),
    )
    tool_groups = (home_groups.DEVICES,)

    def install(self, ctx: ModuleContext) -> None:
        ctx.prompt(*PROMPT_RULES)
        appliances = ctx.provide(Appliances(ctx.services, machines_of(ctx.services)))
        appliances.install()
        ctx.dashboard_panel(  # CR17a: what's running, when anything is linked
            "dashboard/around_the_house.html",
            30,
            values=lambda _member: {"around_the_house": appliances.at_a_glance()},
        )
