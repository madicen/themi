"""FX1: the LG fridge's report, as Themi keeps it.

Read from the family's fridge on 2026-12-07 (`tests/fixtures/thinq_fridge/`): a report has
the door (`doorStatus`, location MAIN only, OPEN or CLOSE), the set temperature of the
FRIDGE, FREEZER and CONVERTIBLE drawer (`temperatureInUnits`, in °F and °C, with the unit
the fridge shows; the older `temperature` list says the same in the shown unit), the water
and fresh-air filters' percent left, express freeze (`refrigeration.expressMode`), power
save and sabbath. It reports no current temperature: only what each part is set to.

A report becomes flat fields (`door`, `set.FREEZER.F`, `water_filter_percent`, ...), so a
status push that names only the door changes only the door. A push code is a field too:
`DOOR_IS_OPEN` is the door open, `TIME_TO_CHANGE_WATER_FILTER` the water filter asking for
a change.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

KIND = "DEVICE_REFRIGERATOR"
LOCATIONS = ("FRIDGE", "FREEZER", "CONVERTIBLE")
UNITS = ("F", "C")
OPEN, SHUT = "open", "shut"
DOOR_WORDS = {"OPEN": OPEN, "CLOSE": SHUT, "CLOSED": SHUT}
REPLACE, OK = "REPLACE", "OK"

# The fridge's own push codes (its profile's `notification.push`), as fields.
PUSH_FIELDS: dict[str, dict[str, str]] = {
    "DOOR_IS_OPEN": {"door": "OPEN"},
    "TIME_TO_CHANGE_WATER_FILTER": {"water_filter_state": REPLACE},
    "WATER_FILTER_RESET_COMPLETE": {"water_filter_state": OK},
    "TIME_TO_CHANGE_FILTER": {"fresh_air_filter_state": REPLACE},
    "FILTER_RESET_COMPLETE": {"fresh_air_filter_state": OK},
    "FROZEN_IS_COMPLETE": {"express_mode": "false"},
}
# The on-or-off settings, by field: refrigeration's, and the read-only ones LG reports.
MODES = {
    "express_mode": ("refrigeration", "expressMode"),
    "rapid_freeze": ("refrigeration", "rapidFreeze"),
    "express_fridge": ("refrigeration", "expressFridge"),
    "power_save": ("powerSave", "powerSaveEnabled"),
    "sabbath": ("sabbath", "sabbathMode"),
    "eco": ("ecoFriendly", "ecoFriendlyMode"),
}
FILTERS = {
    "water_filter_percent": ("waterFilterInfo", "waterFilter1RemainPercent"),
    "water_filter_state": ("waterFilterInfo", "waterFilterState"),
    "fresh_air_filter_percent": ("refrigeration", "freshAirFilterRemainPercent"),
    "fresh_air_filter": ("refrigeration", "freshAirFilter"),
}


def _word(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _located(items: Any) -> list[dict[str, Any]]:
    return [i for i in (items if isinstance(items, list) else [items]) if isinstance(i, dict)]


def fields(report: Any) -> dict[str, str]:
    """A state report (read or pushed) as flat fields; what it doesn't name is left out."""
    if not isinstance(report, dict):
        return {}
    found: dict[str, str] = {}
    for door in _located(report.get("doorStatus")):
        if door.get("locationName", "MAIN") == "MAIN" and door.get("doorState"):
            found["door"] = str(door["doorState"]).upper()
    for place in _located(report.get("temperatureInUnits")):
        where = str(place.get("locationName") or "").upper()
        if where not in LOCATIONS:
            continue
        for unit in UNITS:
            value = place.get(f"targetTemperature{unit}")
            if isinstance(value, int | float) and not isinstance(value, bool):
                found[f"set.{where}.{unit}"] = str(int(value))
        if place.get("unit") in UNITS:
            found[f"unit.{where}"] = str(place["unit"])
    for place in _located(report.get("temperature")):  # the shown unit only: a fallback
        where = str(place.get("locationName") or "").upper()
        unit, value = place.get("unit"), place.get("targetTemperature")
        if where in LOCATIONS and unit in UNITS and isinstance(value, int | float):
            found.setdefault(f"set.{where}.{unit}", str(int(value)))
            found.setdefault(f"unit.{where}", str(unit))
    for name, (part, key) in (MODES | FILTERS).items():
        section = report.get(part)
        if isinstance(section, dict) and section.get(key) is not None:
            found[name] = _word(section[key])
    return found


def push_fields(message: Mapping[str, Any]) -> dict[str, str]:
    """A push as fields: a status push's report, or what a push code means."""
    if message.get("pushType") == "DEVICE_STATUS":
        return fields(message.get("report"))
    if message.get("pushType") == "DEVICE_PUSH":
        return dict(PUSH_FIELDS.get(str(message.get("pushCode") or "").upper(), {}))
    return {}


@dataclass(frozen=True)
class SetTemperature:
    """What one part is set to (not what it is: the fridge doesn't say)."""

    location: str
    f: int | None
    c: int | None
    unit: str  # the unit the fridge shows

    def degrees(self, unit: str | None = None) -> tuple[int, str] | None:
        """In this unit (the fridge's own by default), or the other one if that's all."""
        want = unit or self.unit
        order = (want, "C" if want == "F" else "F")
        for u in order:
            value = self.f if u == "F" else self.c
            if value is not None:
                return value, u
        return None


@dataclass(frozen=True)
class FridgeReading:
    door: str | None = None  # open, shut, or None: not seen
    set_to: dict[str, SetTemperature] = field(default_factory=dict)
    water_filter_percent: int | None = None
    water_filter_state: str | None = None  # REPLACE when the fridge asks for a change
    fresh_air_filter_percent: int | None = None
    fresh_air_filter_state: str | None = None
    fresh_air_filter: str | None = None  # its mode word, on a model that has one
    modes: dict[str, bool] = field(default_factory=dict)

    @classmethod
    def from_fields(cls, values: Mapping[str, str]) -> FridgeReading:
        def number(name: str) -> int | None:
            try:
                return int(float(values[name])) if name in values else None
            except ValueError:
                return None

        set_to = {}
        for where in LOCATIONS:
            f, c = number(f"set.{where}.F"), number(f"set.{where}.C")
            if f is not None or c is not None:
                unit = values.get(f"unit.{where}") or ("F" if f is not None else "C")
                set_to[where] = SetTemperature(where, f, c, unit)
        return cls(
            door=DOOR_WORDS.get(values.get("door", "").upper()),
            set_to=set_to,
            water_filter_percent=number("water_filter_percent"),
            water_filter_state=values.get("water_filter_state"),
            fresh_air_filter_percent=number("fresh_air_filter_percent"),
            fresh_air_filter_state=values.get("fresh_air_filter_state"),
            fresh_air_filter=values.get("fresh_air_filter"),
            modes={m: values[m] == "true" for m in MODES if m in values},
        )


def reading(report: Any) -> FridgeReading:
    return FridgeReading.from_fields(fields(report))


# ----- FX5: what can be set, and the payloads -------------------------------------------

# The switches a person may set, by field (the rest of MODES are read-only in LG's SDK).
SWITCHES = ("express_mode", "rapid_freeze", "express_fridge")
TARGET = {"F": "targetTemperatureF", "C": "targetTemperatureC"}


@dataclass(frozen=True)
class Range:
    """A writable temperature's range, from the profile: min to max in steps, but not the
    `except` values (the real convertible drawer skips 31, 32, 34, 35, 36, 38, 39, 40°F)."""

    low: int
    high: int
    step: int = 1
    skipped: tuple[int, ...] = ()

    def allows(self, n: int) -> bool:
        return (
            self.low <= n <= self.high
            and (n - self.low) % max(self.step, 1) == 0
            and n not in self.skipped
        )

    def values(self) -> list[int]:
        return [n for n in range(self.low, self.high + 1) if self.allows(n)]


@dataclass(frozen=True)
class Writable:
    """FX5: what this fridge's profile marks writable."""

    switches: tuple[str, ...] = ()  # of SWITCHES
    temperatures: dict[str, dict[str, Range]] = field(default_factory=dict)  # LOC: unit: range
    fresh_air_words: tuple[str, ...] = ()  # the fresh-air filter's modes, when writable


def _writes(prop: Any) -> bool:
    return isinstance(prop, dict) and "w" in (prop.get("mode") or [])


def _range(prop: Any) -> Range | None:
    w = prop.get("value", {}).get("w") if _writes(prop) else None
    if not isinstance(w, dict) or "min" not in w or "max" not in w:
        return None
    skipped = tuple(int(n) for n in w.get("except") or [])
    return Range(int(w["min"]), int(w["max"]), int(w.get("step") or 1), skipped)


def writable(profile: Any) -> Writable:
    props = profile.get("property", {}) if isinstance(profile, dict) else {}
    props = props if isinstance(props, dict) else {}
    refrigeration = props.get("refrigeration") or {}
    switches = tuple(name for name in SWITCHES if _writes(refrigeration.get(MODES[name][1])))
    temperatures: dict[str, dict[str, Range]] = {}
    for place in _located(props.get("temperatureInUnits")):
        where = str(place.get("locationName") or "").upper()
        if where not in LOCATIONS:
            continue
        ranges = {u: r for u in UNITS if (r := _range(place.get(TARGET[u]))) is not None}
        if ranges:
            temperatures[where] = ranges
    fresh = refrigeration.get("freshAirFilter")
    words: tuple[str, ...] = ()
    if isinstance(fresh, dict) and _writes(fresh):
        found = fresh.get("value", {}).get("w") or []
        words = tuple(str(w) for w in found) if isinstance(found, list) else ()
    return Writable(switches, temperatures, words)


def switch_payload(name: str, on: bool) -> dict[str, Any]:
    return {"refrigeration": {MODES[name][1]: on}}


def temperature_payload(location: str, unit: str, degrees: int) -> dict[str, Any]:
    return {"temperatureInUnits": {"locationName": location, TARGET[unit]: degrees}}


def fresh_air_payload(word: str) -> dict[str, Any]:
    return {"refrigeration": {"freshAirFilter": word}}


def allowed_payload(payload: Any) -> bool:
    """The only payloads Themi sends a fridge (FX5): one switch on or off, one part's set
    temperature, or the fresh-air filter's mode. Anything else is refused before it leaves."""
    if not isinstance(payload, dict) or len(payload) != 1:
        return False
    ((key, body),) = payload.items()
    if not isinstance(body, dict):
        return False
    if key == "refrigeration" and len(body) == 1:
        ((name, value),) = body.items()
        if name in {MODES[s][1] for s in SWITCHES}:
            return isinstance(value, bool)
        return name == "freshAirFilter" and isinstance(value, str) and bool(value)
    if key == "temperatureInUnits" and len(body) == 2:
        target = [k for k in body if k in TARGET.values()]
        value = body.get(target[0]) if len(target) == 1 else None
        return (
            body.get("locationName") in LOCATIONS
            and isinstance(value, int)
            and not isinstance(value, bool)
        )
    return False
