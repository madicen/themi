"""FX6: the fridge not heard from.

No report or push from the fridge for 2 hours, while LG still answers (other appliances'
reads, or LG saying the fridge isn't connected), is one message to each member with fridge
alerts on: it may have lost power or Wi-Fi. Once per outage; one line when it's heard from
again. LG being unreachable for every device (Themi's side or LG's) isn't the fridge's
outage and sends nothing. Both ride the `fridge_door` kind: time-critical, at once.

Too warm is skipped: the family's fridge reports no current temperature (FX1).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from themi import clock
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi_home.fridge_door import KIND

if TYPE_CHECKING:
    from themi_home.fridge_device import Change, FridgeDevice

QUIET_FOR = timedelta(hours=2)
# LG answered this recently: polls are hourly while pushes come in, every 5 minutes else
REACHED_WITHIN = timedelta(minutes=90)
CHECK_EVERY = timedelta(minutes=5)
KEEP = timedelta(days=30)
QUIET_TEXT = "Themi hasn't heard from the fridge for 2 hours. It may have lost power or Wi-Fi."
BACK_TEXT = "Themi can hear the fridge again."


class FridgeOffline:
    def __init__(self, services: Services, fridge: FridgeDevice) -> None:
        self.services = services
        self.db = services.store.db
        self.fridge = fridge

    def install(self) -> None:
        self.fridge.listeners.append(self.saw)

    def open_outage(self, device_id: int) -> int | None:
        row = self.db.one(
            "SELECT id FROM fridge_outages WHERE device_id = ? AND back_at IS NULL",
            (device_id,),
        )
        return int(row["id"]) if row else None

    def lg_answering(self, heard_at: datetime, now: datetime) -> bool:
        reached = self.fridge.watcher.reached_at
        return reached is not None and reached > heard_at and now - reached <= REACHED_WITHIN

    async def check(self) -> None:
        """Every 5 minutes: 2 hours quiet while LG answers is one message."""
        now = clock.now()
        self.db.execute(
            "DELETE FROM fridge_outages WHERE back_at IS NOT NULL AND back_at < ?",
            (to_utc_iso(now - KEEP),),
        )
        device = self.fridge.device()
        heard = self.fridge.heard(device) if device is not None else None
        if device is None or heard is None or self.open_outage(device.id) is not None:
            return
        heard_at = heard[0]
        if now - heard_at < QUIET_FOR or not self.lg_answering(heard_at, now):
            return
        outage_id = self.db.execute(
            "INSERT INTO fridge_outages (device_id, heard_at, told_at) VALUES (?, ?, ?)",
            (device.id, to_utc_iso(heard_at), to_utc_iso(now)),
        )
        told = await self._tell(QUIET_TEXT, f"fridge-quiet-{outage_id}")
        self.db.execute(
            "UPDATE fridge_outages SET told = ? WHERE id = ?", (json.dumps(told), outage_id)
        )

    async def saw(self, change: Change) -> None:
        """Heard from again: the outage is over, and those told hear so."""
        row = self.db.one(
            "SELECT * FROM fridge_outages WHERE device_id = ? AND back_at IS NULL",
            (change.device.id,),
        )
        if row is None:
            return
        self.db.execute(
            "UPDATE fridge_outages SET back_at = ? WHERE id = ?",
            (to_utc_iso(change.at), row["id"]),
        )
        told = set(json.loads(row["told"]))
        await self._tell(BACK_TEXT, f"fridge-quiet-{row['id']}-back", only=told)

    async def _tell(self, text: str, key: str, only: set[int] | None = None) -> list[int]:
        from themi_home.fridge_device import FridgePreferences

        told: list[int] = []
        for member in self.services.store.list_members():
            if only is not None:
                if member.id not in only:
                    continue
            elif not self.services.store.preferences(member.id, FridgePreferences).fridge_alerts:
                continue
            await self.services.outbox.send(
                member, text, priority=Priority.URGENT, kind=KIND, dedupe_key=key
            )
            told.append(member.id)
        return told
