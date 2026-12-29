"""IN17a: what Home Assistant's states mean, as readings any brand could have made, and which
of its entities an admin may choose from.

https://www.home-assistant.io/docs/configuration/state_object/ (read 2026-12-29): `unavailable`
is a device that isn't answering, `unknown` a state it hasn't got. Neither is news of a machine.
A washer's words are its brand's, so one that isn't here is asked about.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime

from themi_home.connectors.homeassistant.account import LEFT, STATE, WHY
from themi_home.connectors.homeassistant.link import Entity
from themi_home.machine_readings import (
    AWAY_WORD,
    CLEANING,
    DOCKED,
    FAULT,
    FINISHED,
    IDLE,
    NOT_DOCKED,
    PAUSED,
    PAUSED_WORD,
    RETURNING,
    RUNNING,
    VacuumReading,
)

UNAVAILABLE, UNKNOWN = "unavailable", "unknown"
KINDS = {
    "washer": "Washer",
    "dryer": "Dryer",
    "dishwasher": "Dishwasher",
    "vacuum": "Robot vacuum",
}
# What each kind is asked for; the first is needed
ROLES = {
    "washer": (STATE, LEFT),
    "dryer": (STATE, LEFT),
    "dishwasher": (STATE, LEFT),
    "vacuum": (STATE, WHY),
}

_RUNNING = """
    on run running active in_use in_progress washing prewash pre_wash main_wash soaking rinsing
    rinse spinning spin drying cooling cooldown detecting sensing pause paused heating
"""
_FINISHED = "finished finish end ended complete completed done program_ended cycle_complete"
_IDLE = """
    off idle ready inactive standby stand_by stopped not_running power_off poweroff initial
    delayed_start delayedstart reserved aborting cancelled canceled
"""
WORDS = {
    **dict.fromkeys(_RUNNING.split(), RUNNING),
    **dict.fromkeys(_FINISHED.split(), FINISHED),
    **dict.fromkeys(_IDLE.split(), IDLE),
}

VACUUM_SEES = frozenset({FAULT, NOT_DOCKED})
NEEDS_HELP = "it needs help"
_VACUUM = {  # its state, and the words it's kept as
    "cleaning": (CLEANING, "cleaning"),
    "returning": (RETURNING, "returning to its dock"),
    "docked": (DOCKED, "on its dock"),
    "paused": (PAUSED, PAUSED_WORD),
    "idle": (IDLE, AWAY_WORD),
    "error": (None, "stopped with a problem"),
}
NO_REASON = {"", "none", "no_error", "ok", "off", "on", "0", UNAVAILABLE, UNKNOWN}


def plain_word(state: str) -> str:
    return re.sub(r"[\s\-]+", "_", state.strip().lower())


def answers(entity: Entity | None) -> bool:
    return entity is not None and entity.state != UNAVAILABLE


def is_number(state: str) -> bool:
    try:
        float(state)
    except ValueError:
        return False
    return True


def minutes_left(entity: Entity | None, now: datetime) -> int | None:
    """From a number with its unit, a time it ends, or a length ("1:05:00"). None: can't tell."""
    if entity is None or entity.state in (UNAVAILABLE, UNKNOWN):
        return None
    state, unit = entity.state.strip(), str(entity.attributes.get("unit_of_measurement") or "")
    if is_number(state):
        each = {"s": 1 / 60, "min": 1.0, "h": 60.0}.get(unit)
        left = round(float(state) * each) if each else -1
    elif re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", state):
        parts = [int(p) for p in state.split(":")]
        left = parts[0] * 60 + parts[1]
    else:
        try:
            ends = datetime.fromisoformat(state)
        except ValueError:
            return None
        if ends.tzinfo is None:
            return None
        left = round((ends - now).total_seconds() / 60)
    return left if 0 <= left <= 24 * 60 else None


def vacuum_reading(vacuum: Entity, why: Entity | None) -> VacuumReading | None:
    """None when it can't tell. A vacuum there says "error" and never which; `why` is another
    entity that may. Nothing there says it's out of water or jammed."""
    known = _VACUUM.get(vacuum.state)
    if known is None:
        return None
    state, word = known
    problems: dict[str, str] = {}
    if vacuum.state == "error":
        reason = "" if why is None or plain_word(why.state) in NO_REASON else why.state
        words = reason.replace("_", " ").strip()[:80]
        problems[FAULT] = f"it says \u201c{words}\u201d" if words else NEEDS_HELP
    elif vacuum.state == "idle":
        problems[NOT_DOCKED] = "it stopped away from the dock"
    battery = vacuum.attributes.get("battery_level")
    return VacuumReading(
        word, problems, VACUUM_SEES, state, battery if isinstance(battery, int) else None
    )


# ----- choosing ------------------------------

# About people, not machines: each would need a plan of its own, so none is offered
_ABOUT_PEOPLE = re.compile(
    r"presence|occupancy|motion|sleep|activity|person|geocoded|steps|heart|location|asleep|awake"
)
_PEOPLE_CLASSES = {"motion", "occupancy", "presence", "moving", "sound"}
_LOOKS_LIKE = {
    "washer": r"wash|laundry",
    "dryer": r"dryer|tumble",
    "dishwasher": r"dish",
    "vacuum": r"vac|robot|roomba|hoover",
}
_SAYS = {
    STATE: r"state|status|phase|operation|running|job|run",
    LEFT: r"left|remain|finish|end|complet",
    WHY: r"error|fault|problem",
}


def offered(entities: Iterable[Entity], role: str, appliance: str) -> list[Entity]:
    """The entities that could say this of a machine, the likely ones first."""
    fits = [e for e in entities if _could_say(e, role, appliance)]
    return sorted(fits, key=lambda e: (not likely(e, role, appliance), e.name.casefold()))


def likely(entity: Entity, role: str, appliance: str) -> bool:
    text = f"{entity.entity_id} {entity.name}".lower()
    if not re.search(_LOOKS_LIKE[appliance], text):
        return False
    if appliance == "washer" and "dish" in text:
        return False
    if role == STATE and appliance == "vacuum":
        return True
    return bool(re.search(_SAYS[role], text))


def _could_say(entity: Entity, role: str, appliance: str) -> bool:
    kind = str(entity.attributes.get("device_class") or "")
    if kind in _PEOPLE_CLASSES or _ABOUT_PEOPLE.search(f"{entity.entity_id} {entity.name}".lower()):
        return False
    if role == STATE and appliance == "vacuum":
        return entity.domain == "vacuum"
    if role == STATE:
        if entity.domain == "binary_sensor":
            return kind in ("", "running", "power")
        return entity.domain == "sensor" and _is_words(entity)
    if role == LEFT:
        unit = entity.attributes.get("unit_of_measurement")
        return entity.domain == "sensor" and (
            kind in ("duration", "timestamp")
            or unit in ("s", "min", "h")
            or bool(re.search(r"remain|time_left|finish", entity.entity_id))
        )
    return entity.domain == "sensor" and _is_words(entity)


def _is_words(entity: Entity) -> bool:
    """It says words, not a number or a time."""
    has_unit = entity.attributes.get("unit_of_measurement") is not None
    kind = entity.attributes.get("device_class")
    return not has_unit and kind in (None, "", "enum") and not is_number(entity.state)
