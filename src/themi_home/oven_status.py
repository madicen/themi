"""OV2: how the range's ovens are doing, for `appliance_status` and Home. IN16b: apart from
the machines whose brands share a reading."""

from __future__ import annotations

import logging

from themi.accounts import AccountStore, Device
from themi_home.connectors.smarthq import Oven, OvenReading, OvenWatcher, SmartHQError
from themi_home.connectors.smarthq.events import state_words
from themi_home.machine_words import minutes_words, time_words

log = logging.getLogger(__name__)


class OvenStatus:
    apart = True  # a range's ovens are SmartHQ's own list

    def __init__(self, store: AccountStore, watcher: OvenWatcher) -> None:
        self.store = store
        self.watcher = watcher

    def _ovens(self) -> list[Oven]:
        return self.watcher.ovens() if self.watcher.account.linked() else []

    def linked(self) -> bool:
        return bool(self._ovens())

    async def status(self, device: Device | None = None) -> list[str]:
        return [await self._line(oven) for oven in self._ovens()]

    def at_a_glance(self) -> list[str]:
        """Only one that's on."""
        lines = []
        for oven in self._ovens():
            last = self.watcher.last(oven)
            if last is not None and last.on:
                lines.append(f"{oven.title}: {state_words(last)}")
        return lines

    async def _line(self, oven: Oven) -> str:
        """What it's doing, its timer and its probe."""
        name = f"{oven.title} (oven)"
        try:
            reading = await self.watcher.read(oven)
        except SmartHQError as exc:
            log.info("Couldn't read the %s for a status question: %s", oven.name, exc)
            last = self.watcher.last(oven)
            if last is None or last.read_at is None:
                return f"{name}: couldn't be read just now, and Themi hasn't seen it yet."
            seen = time_words(self.store, last.read_at)
            return f"{name}: couldn't be read just now. As of {seen} it was {state_words(last)}."
        return f"{name}, read just now: {_words(reading)}."


def _words(reading: OvenReading) -> str:
    said = state_words(reading)
    if reading.cook_minutes_left:
        said += f", {minutes_words(reading.cook_minutes_left)} left on its cook time"
    if reading.timer_minutes:
        said += f"; its kitchen timer has about {minutes_words(reading.timer_minutes)} left"
    if reading.probe_f is not None:
        said += f"; the probe reads {reading.probe_f}°F"
    return said
