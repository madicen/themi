"""The family's LG appliances, watched: pushes when they come, polling otherwise (30).

- `devices.thinq_push`, every minute: keeps the push connection up and handles what it
  brought.
- `devices.thinq`, every 5 minutes: reads each appliance while pushes aren't coming in
  (about 580 calls a day for a washer and a dryer), and once an hour even when they are,
  in case one went missing.

Each appliance's last state is kept (`device_states`); a change becomes an
`ApplianceEvent` for the listeners (the laundry, 31). The first state seen for an
appliance only sets the starting point, so linking doesn't announce an old load.

FX1: an appliance that isn't a run state (the fridge) has a reader of its own, registered
with the LG kind that maps to it (`watch_kind`). Its reports and pushes go to the reader
instead; one account, one push connection and one poll cover them all.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any, Protocol

from themi import clock
from themi.accounts import SYSTEM, AccountStore, Device, Member
from themi.localtime import to_utc_iso
from themi.storage.db import Database
from themi_home.connectors.thinq.client import (
    DeviceOffline,
    RateLimited,
    ThinqAccount,
    ThinqError,
    TokenRejected,
)
from themi_home.connectors.thinq.events import (
    RUNNING,
    TOWER,
    ApplianceEvent,
    minutes_left,
    parts,
    push_minutes,
    read_push,
    read_report,
)
from themi_home.connectors.thinq.push import ThinqPush

log = logging.getLogger(__name__)

PROVIDER = "lg_thinq"
SAFETY_POLL = timedelta(hours=1)  # while pushes come in

ApplianceListener = Callable[[ApplianceEvent], Awaitable[None]]


class DeviceReader(Protocol):
    """FX1: what reads an appliance that has no run state (the fridge)."""

    async def report(self, device: Device, report: Any, how: str) -> None: ...

    async def push(self, device: Device, message: dict[str, Any]) -> None: ...


class ThinqWatcher:
    def __init__(self, store: AccountStore, account: ThinqAccount, push: ThinqPush) -> None:
        self.store = store
        self.db = store.db
        self.account = account
        self.push = push
        self.listeners: list[ApplianceListener] = []
        self._last_poll: datetime | None = None
        self.readers: dict[str, DeviceReader] = {}  # FX1: appliance -> its own reader
        self.kinds: dict[str, str] = {}  # FX1: LG kind -> appliance, for those readers
        self._mapped = False
        # FX6: when LG last answered a read (a report, or "not connected"): the fridge going
        # quiet while LG answers is the fridge's outage, not LG's
        self.reached_at: datetime | None = None

    def watch_kind(self, lg_kind: str, appliance: str, reader: DeviceReader) -> None:
        """FX1: LG's `lg_kind` is `appliance`, read by `reader` (a module that's on)."""
        self.kinds[lg_kind] = appliance
        self.readers[appliance] = reader

    def reader_for(self, device: Device | None) -> DeviceReader | None:
        return self.readers.get(device.appliance or "") if device is not None else None

    # ----- linking (the Accounts page) -------------------------------------------------

    async def link(self, by: Member, token: str, country: str) -> list[Device]:
        """Keep the token and add the appliances it can see (new ones only)."""
        found = await self.account.link(by, token, country)
        self.push.reset()
        known = {d.external_id for d in self.devices()}
        added = []
        for device in found:
            for part in parts(device):
                if part.external_id not in known:
                    appliance = part.appliance or self.kinds.get(device.kind)
                    added.append(
                        self.store.add_device(by, PROVIDER, part.external_id, part.name, appliance)
                    )
        self._mapped = True
        return added

    async def map_kinds(self) -> None:
        """FX1: an appliance linked before its module was on ("Not used") maps itself now:
        one list of LG's devices, once."""
        if self._mapped or not self.kinds:
            return
        try:
            found = await self.account.devices()
        except ThinqError as exc:
            log.info("Couldn't list LG's appliances to map them: %s", exc)
            return
        self._mapped = True
        unmapped = {d.external_id: d for d in self.devices() if d.appliance is None}
        for device in found:
            mine = unmapped.get(device.device_id)
            if mine is not None and device.kind in self.kinds:
                self.store.set_device_appliance(SYSTEM, mine.id, self.kinds[device.kind])

    async def unlink(self) -> None:
        self.push.reset()
        await self.account.unlink()

    def devices(self, appliance: str | None = None) -> list[Device]:
        return [
            d
            for d in self.store.list_devices()
            if d.provider == PROVIDER and (appliance is None or d.appliance == appliance)
        ]

    def states(self) -> dict[int, str]:
        ids = {d.id for d in self.devices()}
        rows = self.db.query("SELECT device_id, state FROM device_states")
        return {r["device_id"]: r["state"] for r in rows if r["device_id"] in ids}

    # ----- the jobs ---------------------------------------------------------------------

    async def listen(self) -> int:
        """Scheduler job: keep pushes coming and handle them. Returns how many events."""
        if not self.account.linked():
            return 0
        await self.push.keep_up(sorted(_lg_ids(self.devices())))
        events = 0
        for message in self.push.drain():
            device = self._device(str(message.get("deviceId") or ""))
            reader = self.reader_for(device)
            if reader is not None and device is not None:  # FX1: the fridge's own
                await reader.push(device, message)
                continue
            minutes = push_minutes(message)  # F40b: a status push can carry LG's timer
            states = read_push(message)
            for external_id, state in states.items():
                events += await self._saw(external_id, state, minutes.get(external_id))
            for external_id, left in minutes.items():  # a timer-only push: a running cycle's
                device = next((d for d in self.devices() if d.external_id == external_id), None)
                if external_id not in states and device is not None:
                    note_ends(self.db, device.id, clock.now(), left)
        return events

    async def poll(self) -> int:
        """Scheduler job: read each appliance, unless pushes are covering it. Returns how
        many events."""
        if not self.account.linked():
            return 0
        now = clock.now()
        if (
            self.push.connected()
            and self._last_poll is not None
            and now < self._last_poll + SAFETY_POLL
        ):
            return 0
        self._last_poll = now
        await self.map_kinds()
        events = 0
        for lg_id, kind in sorted(_lg_ids(self.devices()).items()):
            try:
                report = await self.account.state(lg_id)
            except DeviceOffline:
                self.reached_at = clock.now()  # LG answered: it's the appliance that's away
                continue  # says nothing either way
            except RateLimited as exc:
                log.warning("LG ThinQ asked to wait %s; the laundry read waits", exc.wait)
                return events
            except TokenRejected as exc:
                log.warning("LG ThinQ turned down the token: %s", exc)
                return events
            except ThinqError as exc:
                log.warning("Couldn't read an LG appliance: %s", exc)
                continue
            self.reached_at = clock.now()
            device = self._device(lg_id)
            reader = self.reader_for(device)
            if reader is not None and device is not None:  # FX1: the fridge's own
                await reader.report(device, report, "poll")
                continue
            minutes = minutes_left(lg_id, kind, report)
            for external_id, state in read_report(lg_id, kind, report).items():
                events += await self._saw(external_id, state, minutes.get(external_id))
        return events

    async def read(self, device: Device) -> tuple[str | None, int | None]:
        """F20b, asked how it's doing: the appliance's state read now (and kept, as a poll
        would) and its minutes left, if LG says. ThinqError when it can't be read."""
        lg_id, _, part = device.external_id.partition(":")
        kind = TOWER if part else ""
        report = await self.account.state(lg_id)
        state = read_report(lg_id, kind, report).get(device.external_id)
        minutes = minutes_left(lg_id, kind, report).get(device.external_id)
        if state is not None:
            await self._saw(device.external_id, state, minutes)
        return state, minutes

    def _device(self, external_id: str) -> Device | None:
        return next((d for d in self.devices() if d.external_id == external_id), None)

    async def _saw(self, external_id: str, state: str, minutes: int | None = None) -> int:
        device = next((d for d in self.devices() if d.external_id == external_id), None)
        if device is None:
            return 0
        before = self.db.one("SELECT state FROM device_states WHERE device_id = ?", (device.id,))
        now = clock.now()
        self.db.execute(
            "INSERT INTO device_states (device_id, state, seen_at) VALUES (?, ?, ?) "
            "ON CONFLICT(device_id) DO UPDATE SET state = excluded.state, "
            "seen_at = excluded.seen_at",
            (device.id, state, to_utc_iso(now)),
        )
        changed = before is not None and before["state"] != state
        if changed:
            event = ApplianceEvent(device.id, device.appliance, state, now)
            for listener in self.listeners:
                try:
                    await listener(event)
                except Exception:
                    log.exception("An appliance listener failed for %s", event)
        if minutes is not None and state == RUNNING:  # F40b: after the cycle is opened
            note_ends(self.db, device.id, now, minutes)
        return 1 if changed else 0


def note_ends(db: Database, device_id: int, now: datetime, minutes: int) -> None:
    """F40b: the running cycle should end `minutes` from now (the latest read wins)."""
    db.execute(
        "UPDATE appliance_cycles SET ends_at = ? WHERE device_id = ? AND ended_at IS NULL",
        (to_utc_iso(now + timedelta(minutes=minutes)), device_id),
    )


def _lg_ids(devices: list[Device]) -> dict[str, str]:
    """LG's device ids behind Themi's devices, and whether each is a WashTower."""
    found: dict[str, str] = {}
    for device in devices:
        lg_id, _, part = device.external_id.partition(":")
        found[lg_id] = TOWER if part else ""
    return found
