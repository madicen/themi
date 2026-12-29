"""FX1: the family's LG fridge, through the ThinQ link the washer and dryer use.

The module `lg_fridge` registers a reader with ThinQ's watcher: `DEVICE_REFRIGERATOR` maps
itself to the appliance `fridge`, and its reports and pushes come here instead of the
washer's run states. Each field is kept in `fridge_readings` (its latest value, when it
changed and when it was last seen), and every report or push marks the fridge heard from.
What the fridge has (its ThinQ profile) is read once and kept.

Read-only: the door, what each part is set to, the filters and the modes.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import Field

from themi import clock
from themi.accounts import Device
from themi.accounts.preferences import Preferences
from themi.channels.kinds import MessageKind
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import Module, ModuleContext, Outside, Said, icons
from themi_home import keys
from themi_home.connectors.thinq import ThinqError, ThinqWatcher
from themi_home.connectors.thinq.fridge import KIND, FridgeReading, fields, push_fields
from themi_home.groups import FRIDGE, HOME

if TYPE_CHECKING:
    from themi_home.fridge_controls import FridgeControls
    from themi_home.fridge_door import FridgeDoor
    from themi_home.fridge_filters import FridgeFilters

log = logging.getLogger(__name__)

APPLIANCE = "fridge"


class FridgePreferences(Preferences):
    """FX3: each person's say in the fridge's messages (on for everyone)."""

    module: ClassVar[str] = "lg_fridge"
    row: ClassVar[str] = "fridge"
    row_title: ClassVar[str] = "Messages from the fridge"
    fridge_alerts: bool = Field(
        default=True,
        title="Fridge alerts",
        description="A message when the fridge door is left open, or the fridge goes quiet.",
    )


@dataclass(frozen=True)
class Change:
    """FX1: what a report or push said about the fridge: the fields it named, those that
    changed (with what they were), and how it came."""

    device: Device
    said: dict[str, str]
    before: dict[str, str | None]  # changed fields only: their value before (None: new)
    how: str  # push or poll
    at: datetime


FridgeListener = Callable[[Change], Awaitable[None]]


class FridgeDevice:
    def __init__(self, services: Services, watcher: ThinqWatcher) -> None:
        self.services = services
        self.db = services.store.db
        self.watcher = watcher
        self.listeners: list[FridgeListener] = []
        self.door: FridgeDoor | None = None  # FX3
        self.filters: FridgeFilters | None = None  # FX4, with maintenance on
        self.controls: FridgeControls | None = None  # FX5

    def install(self) -> None:
        self.services.provide(keys.fridge_device, self)
        self.watcher.watch_kind(KIND, APPLIANCE, self)

    # ----- the fridge ------------------------------------------------------------------

    def device(self) -> Device | None:
        """The family's fridge (the first, if ThinQ has more than one)."""
        found = self.watcher.devices(APPLIANCE)
        return found[0] if found else None

    def values(self, device: Device | None = None) -> dict[str, str]:
        device = device or self.device()
        if device is None:
            return {}
        rows = self.db.query(
            "SELECT field, value FROM fridge_readings WHERE device_id = ?", (device.id,)
        )
        return {r["field"]: r["value"] for r in rows}

    def reading(self, device: Device | None = None) -> FridgeReading:
        return FridgeReading.from_fields(self.values(device))

    def changed_at(self, field: str, device: Device | None = None) -> datetime | None:
        device = device or self.device()
        if device is None:
            return None
        row = self.db.one(
            "SELECT changed_at FROM fridge_readings WHERE device_id = ? AND field = ?",
            (device.id, field),
        )
        return datetime.fromisoformat(row["changed_at"]) if row else None

    def heard(self, device: Device | None = None) -> tuple[datetime, str] | None:
        """When Themi last heard from the fridge, and how (push or poll)."""
        device = device or self.device()
        if device is None:
            return None
        row = self.db.one("SELECT * FROM fridge_heard WHERE device_id = ?", (device.id,))
        return (datetime.fromisoformat(row["heard_at"]), row["how"]) if row else None

    async def read_now(self) -> FridgeReading:
        """FX2: read it now and keep it, as a poll would. ThinqError when it can't."""
        device = self.device()
        if device is None:
            raise ThinqError("No fridge is linked through LG ThinQ.")
        report = await self.watcher.account.state(device.external_id)
        await self.report(device, report, "poll")
        return self.reading(device)

    async def profile(self, device: Device | None = None) -> dict[str, Any] | None:
        """What the fridge has (its ThinQ profile), read once and kept; None when there's
        no fridge or LG can't be asked yet."""
        device = device or self.device()
        if device is None:
            return None
        row = self.db.one("SELECT profile FROM fridge_profiles WHERE device_id = ?", (device.id,))
        if row is not None:
            found: dict[str, Any] = json.loads(row["profile"])
            return found
        try:
            answer = await self.watcher.account.profile(device.external_id)
        except ThinqError as exc:
            log.info("Couldn't read the fridge's profile: %s", exc)
            return None
        if not isinstance(answer, dict):
            return None
        self.db.execute(
            "INSERT OR REPLACE INTO fridge_profiles (device_id, profile, read_at) VALUES (?, ?, ?)",
            (device.id, json.dumps(answer), to_utc_iso(clock.now())),
        )
        return answer

    # ----- the watcher's reader (FX1) ---------------------------------------------------

    async def report(self, device: Device, report: Any, how: str) -> None:
        await self.saw(device, fields(report), how)

    async def push(self, device: Device, message: dict[str, Any]) -> None:
        await self.saw(device, push_fields(message), "push")

    async def saw(self, device: Device, said: dict[str, str], how: str) -> Change:
        """Keep what it said (a partial push changes only what it names), mark it heard
        from, and tell the listeners."""
        now = clock.now()
        at = to_utc_iso(now)
        known = self.values(device)
        before = {k: known.get(k) for k, v in said.items() if known.get(k) != v}
        for name, value in said.items():
            changed = at if name in before else None
            self.db.execute(
                "INSERT INTO fridge_readings (device_id, field, value, changed_at, seen_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(device_id, field) DO UPDATE SET "
                "value = excluded.value, seen_at = excluded.seen_at, "
                "changed_at = COALESCE(?, fridge_readings.changed_at)",
                (device.id, name, value, at, at, changed),
            )
        self.db.execute(
            "INSERT OR REPLACE INTO fridge_heard (device_id, heard_at, how) VALUES (?, ?, ?)",
            (device.id, at, how),
        )
        change = Change(device, said, before, how, now)
        for listener in self.listeners:
            try:
                await listener(change)
            except Exception:
                log.exception("A fridge listener failed")
        return change


def part_name(services: Services, location: str) -> str:
    """FX2: the fridge's parts in the family's words: the convertible drawer is the
    Leftovers place whose words include "flex drawer" (FR1), when there is one."""
    if location == "CONVERTIBLE":
        leftovers = services.maybe(keys.leftovers)
        if leftovers is not None:
            for place in leftovers.places():
                if "flex drawer" in place.phrases:
                    return place.name.lower()
        return "convertible drawer"
    return location.lower()


class LgFridgeModule(Module):
    """FX1: the LG fridge, read through LG ThinQ."""

    name = "lg_fridge"
    title = "Fridge (LG ThinQ)"
    group = FRIDGE
    icon = icons.FRIDGE
    actions = ("fridge_control",)
    on_shared_screens = ("fridge_control",)  # CH4
    also_in = (HOME,)
    summary = "Reads the LG fridge: its door, what it's set to, and its filters."
    outside = Outside("LG's ThinQ cloud")
    sample = (
        Said("The fridge door has been open 5 minutes."),
        Said("got it", me=True),
        Said("The fridge door is shut now."),
    )
    cost = "Free"
    kind = "connector"
    website = "Uses the LG ThinQ token added for the washer and dryer (/accounts)."
    requires = ("thinq",)
    optional = ("maintenance", "buying")  # FX4: installed after them, so the filters join
    migrations = Path(__file__).parent / "fridge_device_schema"
    ownership = own.tables(  # MG1
        {
            "fridge_door_openings": own.HOUSEHOLD,
            "fridge_filter_items": own.HOUSEHOLD,
            "fridge_heard": own.HOUSEHOLD,
            "fridge_outages": own.HOUSEHOLD,
            "fridge_profiles": own.HOUSEHOLD,
            "fridge_readings": own.HOUSEHOLD,
        }
    )
    # FX3: the door left open; nothing about anyone's energy, sent at once (urgent)
    message_kinds = (MessageKind("fridge_door", "neither"),)
    preferences = FridgePreferences

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.fridge_door import CHECK_EVERY, FridgeDoor

        fridge = ctx.provide(FridgeDevice(ctx.services, ctx.services.get(keys.thinq)))
        fridge.install()
        from themi_home.fridge_status import FridgeStatus
        from themi_home.machines import machines_of

        machines_of(ctx.services).owners[APPLIANCE] = FridgeStatus(ctx.services, fridge)
        fridge.door = FridgeDoor(ctx.services, fridge)  # FX3
        fridge.door.install()
        ctx.periodic("fridge.door", CHECK_EVERY, fridge.door.check)
        from themi_home.fridge_wall import wall_part

        ctx.wall(wall_part(fridge.door))
        from themi_home.fridge_controls import FridgeControls

        fridge.controls = FridgeControls(ctx.services, fridge)  # FX5
        fridge.controls.install()
        from themi_home.fridge_offline import CHECK_EVERY as QUIET_CHECK
        from themi_home.fridge_offline import FridgeOffline

        offline = FridgeOffline(ctx.services, fridge)  # FX6
        offline.install()
        ctx.periodic("fridge.offline", QUIET_CHECK, offline.check)
        maintenance = ctx.services.maybe(keys.maintenance)
        if maintenance is not None:  # FX4
            from themi_home.fridge_filters import FridgeFilters

            fridge.filters = FridgeFilters(ctx.services, fridge, maintenance)
            fridge.filters.install()
