"""FX2: how the fridge is, for `appliance_status`. IN16b: apart from the machines whose brands
share a reading."""

from __future__ import annotations

import logging

from themi.accounts import Device
from themi.core.services import Services
from themi_home.connectors.thinq import ThinqError
from themi_home.connectors.thinq.fridge import FridgeReading
from themi_home.fridge_device import FridgeDevice, part_name
from themi_home.machine_words import day_words, time_words

log = logging.getLogger(__name__)


class FridgeStatus:
    apart = False

    def __init__(self, services: Services, fridge: FridgeDevice) -> None:
        self.services = services
        self.store = services.store
        self.fridge = fridge

    def linked(self) -> bool:
        return self.fridge.device() is not None

    async def status(self, device: Device | None) -> list[str]:
        return [await self._line(device)] if device is not None else []

    def at_a_glance(self) -> list[str]:
        return []  # its door and filters have messages of their own

    async def _line(self, device: Device) -> str:
        """Its door, what each part is set to, its filters and express
        freeze; as last seen when LG can't be reached."""
        fridge, name = self.fridge, f"{device.name} ({device.appliance})"
        try:
            reading = await fridge.read_now()
        except ThinqError as exc:
            log.info("Couldn't read the fridge for a status question: %s", exc)
            heard = fridge.heard(device)
            if heard is None or not fridge.values(device):
                return f"{name}: couldn't be read just now, and Themi hasn't seen it yet."
            seen = time_words(self.store, heard[0]) + day_words(self.store, heard[0])
            return (
                f"{name}: couldn't be read just now. As of {seen}: "
                f"{self._words(device, fridge.reading(device))}."
            )
        return f"{name}, read just now: {self._words(device, reading)}."

    def _words(self, device: Device, reading: FridgeReading) -> str:
        parts, fridge = [], self.fridge
        if reading.door is not None:
            since = fridge.changed_at("door", device)
            parts.append(
                f"the door is {reading.door}"
                + (
                    f" (since {time_words(self.store, since)}{day_words(self.store, since)})"
                    if since
                    else ""
                )
            )
        unit = next((t.unit for t in reading.set_to.values()), "F")
        temps = []
        for where, temp in reading.set_to.items():
            degrees = temp.degrees(unit)
            if degrees is not None:
                temps.append(f"the {part_name(self.services, where)} {degrees[0]}°{degrees[1]}")
        if temps:
            parts.append(
                "set to: " + ", ".join(temps) + " (what each part is set to; the fridge "
                "doesn't report its actual temperature, so never say it is that cold)"
            )
        for label, percent, state in (
            ("water filter", reading.water_filter_percent, reading.water_filter_state),
            ("fresh-air filter", reading.fresh_air_filter_percent, reading.fresh_air_filter_state),
        ):
            if percent is not None or state == "REPLACE":
                said = f"the {label}" + (
                    f" has about {percent}% left" if percent is not None else ""
                )
                if state == "REPLACE":
                    said += " (the fridge says it's time to change it)"
                parts.append(said)
        if reading.modes.get("express_mode"):
            parts.append("express freeze is on")
        return "; ".join(parts) or "it hasn't said anything Themi can read"
