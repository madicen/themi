"""Reading the dishwasher from Home Connect (H1; IN16a: apart from what a run checks off).

The `devices.dishwasher` job reads it every 5 minutes: about 290 of Home Connect's 1000 calls a
day. Its states are kept in Home Connect's own words; `themi_home.machines` says what they mean
and what changed.
"""

from __future__ import annotations

import logging

from themi.accounts import AccountStore, Device, Member
from themi_home.connectors.homeconnect.client import (
    RUN,
    ApplianceOffline,
    HomeConnectAccount,
    HomeConnectError,
    RateLimited,
)
from themi_home.machines import (
    MINUTES_LEFT,
    OFFLINE,
    STATE,
    CantRead,
    CycleReading,
    Machines,
    plain,
)

log = logging.getLogger(__name__)

APPLIANCES = {"Dishwasher": "dishwasher", "Washer": "washer", "Dryer": "dryer"}


class HomeConnectWatcher:
    provider = "home_connect"

    def __init__(
        self, store: AccountStore, account: HomeConnectAccount, machines: Machines
    ) -> None:
        self.store = store
        self.account = account
        self.machines = machines
        machines.add(self)

    async def add_appliances(self, by: Member) -> list[Device]:
        """After a link: Home Connect's appliances become devices (new ones only)."""
        known = {d.external_id for d in self.devices()}
        added = []
        for appliance in await self.account.appliances():
            if appliance.ha_id in known:
                continue
            added.append(
                self.store.add_device(
                    by,
                    self.provider,
                    appliance.ha_id,
                    appliance.name,
                    APPLIANCES.get(appliance.kind),
                )
            )
        return added

    def devices(self, appliance: str | None = None) -> list[Device]:
        return [
            d
            for d in self.store.list_devices()
            if d.provider == self.provider and (appliance is None or d.appliance == appliance)
        ]

    def reports(self, device: Device) -> frozenset[str]:
        return frozenset({STATE, MINUTES_LEFT})

    async def poll(self) -> int:
        """Scheduler job: read each dishwasher's state. Returns how many cycles started."""
        if not self.account.linked():
            return 0
        started = 0
        for device in self.devices("dishwasher"):
            try:
                word = await self.account.operation_state(device.external_id)
            except ApplianceOffline:
                word = OFFLINE
            except RateLimited as exc:
                log.warning("Home Connect asked to wait %s; the dishwasher read waits", exc.wait)
                return started
            except HomeConnectError as exc:
                log.warning("Couldn't read the dishwasher: %s", exc)
                return started
            change = await self.machines.heard(device, CycleReading(plain(word), word=word))
            if change is not None and change.began:
                started += 1
            if word == RUN and self.machines.kept.end_unknown(device.id):  # F40b: once a cycle
                try:
                    minutes = await self._minutes_left(device)
                except HomeConnectError as exc:
                    log.info("Couldn't read the dishwasher's time left: %s", exc)
                    continue
                if minutes is not None:
                    self.machines.ends_in(device, minutes)
        return started

    async def read(self, device: Device) -> CycleReading:
        """F20b, asked how it's doing: its state read now (and kept, as a poll would), and
        the minutes left while it runs."""
        try:
            word = await self.account.operation_state(device.external_id)
            await self.machines.heard(device, CycleReading(plain(word), word=word))
            minutes = await self._minutes_left(device) if word == RUN else None
        except HomeConnectError as exc:
            raise CantRead(str(exc)) from exc
        if minutes is not None:
            self.machines.ends_in(device, minutes)  # F40b
        return CycleReading(plain(word), minutes, word)

    async def _minutes_left(self, device: Device) -> int | None:
        seconds = await self.account.seconds_left(device.external_id)
        return None if seconds is None else round(seconds / 60)
