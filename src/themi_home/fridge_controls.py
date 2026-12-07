"""FX5: setting the fridge, through the trust tiers.

`fridge_control` stages one `fridge_control` action (Ask first; a rule can make it
automatic). It covers what this fridge's profile marks writable, of: express freeze, rapid
freeze and express fridge on or off; the set temperature of the fridge, freezer or
convertible drawer, in the household's unit and within the profile's range; and the
fresh-air filter's mode, one of the profile's words. The family's fridge (FX1) has express
freeze and the three set temperatures; the rest are refused in words. The door, the filters'
life, power save and sabbath are read-only.

Once a change is sent the fridge is read again, and the answer says what it reads now.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from themi.autonomy import ExecutionContext
from themi.core import keys
from themi.core.services import Services
from themi.core.tools import Proposal, ToolContext, ToolFailed, staged_tool
from themi_home.connectors.thinq.client import DeviceOffline, ThinqError
from themi_home.connectors.thinq.fridge import (
    Range,
    Writable,
    fresh_air_payload,
    switch_payload,
    temperature_payload,
    writable,
)
from themi_home.fridge_device import part_name

if TYPE_CHECKING:
    from themi_home.fridge_device import FridgeDevice

log = logging.getLogger(__name__)

CATEGORY, EXECUTOR = "fridge_control", "fridge.control"
# What a person calls each switch, by the report's field
SWITCH_WORDS = {
    "express_freeze": ("express_mode", "express freeze"),
    "rapid_freeze": ("rapid_freeze", "rapid freeze"),
    "express_fridge": ("express_fridge", "express fridge"),
}
PARTS = {
    "fridge": "FRIDGE",
    "refrigerator": "FRIDGE",
    "freezer": "FREEZER",
    "convertible": "CONVERTIBLE",
    "convertible drawer": "CONVERTIBLE",
    "flex drawer": "CONVERTIBLE",
    "drawer": "CONVERTIBLE",
}
MINUS = chr(0x2212)  # a real minus sign, as LG and the prompt write it


class ControlFailed(Exception):
    """The fridge didn't take it: the action fails, and can be tried again."""


class FridgeControls:
    def __init__(self, services: Services, fridge: FridgeDevice) -> None:
        self.services = services
        self.fridge = fridge

    def install(self) -> None:
        self.services.autonomy.executors.register(EXECUTOR)(self._execute)
        self.services.tools.register(fridge_control)

    async def writable(self) -> Writable:
        profile = await self.fridge.profile()
        if profile is None:
            raise _refuse(NO_PROFILE)
        return writable(profile)

    def unit(self, location: str) -> str:
        """The household's unit (the weather's), else what the fridge shows for that part."""
        weather = self.services.maybe(keys.weather)
        if weather is not None:
            return "C" if weather.settings.units == "C" else "F"
        shown = self.fridge.reading().set_to.get(location)
        return shown.unit if shown is not None and shown.unit in ("F", "C") else "F"

    def location(self, said: str) -> str | None:
        words = " ".join(said.lower().replace("the ", " ").split())
        if words in PARTS:
            return PARTS[words]
        if words and words == part_name(self.services, "CONVERTIBLE"):
            return "CONVERTIBLE"
        return next((loc for word, loc in PARTS.items() if word in words.split()), None)

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        device = self.fridge.device()
        if device is None or device.external_id != payload["device"]:
            raise ControlFailed("The fridge isn't linked any more.")
        try:
            await self.fridge.watcher.account.control(device.external_id, payload["control"])
        except DeviceOffline as exc:
            raise ControlFailed(
                "The fridge isn't connected right now, so nothing changed."
            ) from exc
        except ThinqError as exc:
            log.warning("The fridge didn't take a control: %s", exc)
            raise ControlFailed(f"LG didn't take it ({exc}).") from exc
        try:
            reading = await self.fridge.read_now()
        except ThinqError:
            return f"Sent: {payload['done']}. The fridge couldn't be read back just now."
        return f"{payload['done']} {self._reads_now(reading, payload)}"

    def _reads_now(self, reading: Any, payload: dict[str, Any]) -> str:
        what = payload["what"]
        if what in SWITCH_WORDS:
            field, words = SWITCH_WORDS[what]
            on = reading.modes.get(field)
            if on is None:
                return "The fridge didn't say, read back."
            return f"The fridge reads {words} {'on' if on else 'off'} now."
        if what == "temperature":
            where, unit = payload["location"], payload["unit"]
            shown = reading.set_to.get(where)
            found = shown.degrees(unit) if shown is not None else None
            name = part_name(self.services, where)
            if found is None:
                return f"The {name} didn't say, read back."
            return f"The {name} reads {degrees(*found)} now."
        mode = reading.fresh_air_filter
        return f"The fresh-air filter reads {mode} now." if mode else ""


NO_FRIDGE = "No fridge is linked through LG ThinQ."
NO_PROFILE = "Themi couldn't ask LG what this fridge can set just now. Try again in a bit."


def degrees(n: int, unit: str) -> str:
    return f"{MINUS if n < 0 else ''}{abs(n)}°{unit}"


def range_words(name: str, r: Range, unit: str) -> str:
    if r.skipped:
        values = [degrees(n, unit).removesuffix(f"°{unit}") for n in r.values()]
        listed = ", ".join(values[:-1]) + f" or {values[-1]}" if len(values) > 1 else values[0]
        return f"The {name} takes {listed}°{unit}."
    low, high = degrees(r.low, unit).removesuffix(f"°{unit}"), degrees(r.high, unit)
    return f"The {name} goes from {low} to {high}."


def _refuse(said: str) -> ToolFailed:
    return ToolFailed(said, reply=said)


@staged_tool(
    "fridge_control",
    "Change a setting on the family's LG fridge, when they ask: express freeze, rapid "
    "freeze or express fridge on or off ('turn on express freeze, we just did a big shop'), "
    "what the fridge, freezer or flex drawer is set to ('set the fridge to 36'), or the "
    "fresh-air filter's mode. setting: which. on: for the on-or-off settings. part: "
    "'fridge', 'freezer' or the drawer as they called it. degrees: the number they said. "
    "unit: 'F' or 'C' if they said, else ''. mode: the fresh-air filter's mode word. It "
    "waits for their yes. The door and the filters' life can't be set.",
    {
        "setting": {
            "type": "string",
            "enum": [*SWITCH_WORDS, "temperature", "fresh_air_filter"],
        },
        "on": {"type": "boolean", "default": True},
        "part": {"type": "string", "default": ""},
        "degrees": {"type": "integer", "default": 0},
        "unit": {"type": "string", "enum": ["", "F", "C"], "default": ""},
        "mode": {"type": "string", "default": ""},
    },
)
async def fridge_control(ctx: ToolContext, args: dict[str, Any]) -> Proposal:
    fridge = ctx.services.maybe(keys.fridge_device)
    controls = fridge.controls if fridge is not None else None
    device = fridge.device() if fridge is not None else None
    if fridge is None or controls is None or device is None:
        raise _refuse(NO_FRIDGE)
    can = await controls.writable()
    what = str(args["setting"])
    payload: dict[str, Any] = {"device": device.external_id, "what": what}
    if what in SWITCH_WORDS:
        field, words = SWITCH_WORDS[what]
        if field not in can.switches:
            raise _refuse(f"This fridge has no {words} that Themi can set.")
        on = bool(args.get("on", True))
        summary = f"Turn {'on' if on else 'off'} the fridge's {words}"
        payload |= {
            "control": switch_payload(field, on),
            "done": f"Turned {words} {'on' if on else 'off'}.",
        }
    elif what == "temperature":
        where = controls.location(str(args.get("part") or "fridge"))
        if where is None or where not in can.temperatures:
            raise _refuse(
                f"This fridge has no {args.get('part') or 'part'} whose temperature Themi can set."
            )
        name = part_name(ctx.services, where)
        unit = str(args.get("unit") or "") or controls.unit(where)
        ranges = can.temperatures[where]
        if unit not in ranges:
            raise _refuse(f"The {name} can't be set in °{unit}.")
        n = int(args.get("degrees") or 0)
        if not ranges[unit].allows(n):
            raise _refuse(range_words(name, ranges[unit], unit))
        summary = f"Set the {name} to {degrees(n, unit)}"
        payload |= {
            "control": temperature_payload(where, unit, n),
            "location": where,
            "unit": unit,
            "done": f"Set the {name} to {degrees(n, unit)}.",
        }
    else:
        if not can.fresh_air_words:
            raise _refuse("This fridge's fresh-air filter has no setting Themi can change.")
        said = str(args.get("mode") or "").strip()
        word = next((w for w in can.fresh_air_words if w.lower() == said.lower()), None)
        if word is None:
            listed = ", ".join(w.lower() for w in can.fresh_air_words)
            raise _refuse(f"The fresh-air filter's settings are {listed}.")
        summary = f"Set the fridge's fresh-air filter to {word.lower()}"
        payload |= {
            "control": fresh_air_payload(word),
            "done": f"Set the fresh-air filter to {word.lower()}.",
        }
    return Proposal(CATEGORY, summary, EXECUTOR, payload)
