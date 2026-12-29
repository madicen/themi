"""IN16a, IN16b: how a machine is, in plain terms, whichever brand read it.

Two sorts. A washer, dryer or dishwasher runs a load (`CycleReading`). A vacuum, feeder or
litter box needs a person now and then (`VacuumReading`, `FeederReading`, `LitterReading`):
its reading has the problems it shows, each a kind and the words for it, and `sees`, the
kinds its source can report. A kind that isn't in `sees` is "can't tell", never "fine".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar

RUNNING, FINISHED, IDLE = "running", "finished", "idle"

# A vacuum's problems: trapped; a brush or filter caught; the dock's tanks; a dustbin or filter
# out; not back on its dock; anything else it reports; a part nearly worn out.
STUCK, JAMMED, WATER_EMPTY, WATER_FULL, BIN = "stuck", "jammed", "water_empty", "water_full", "bin"
NOT_DOCKED, FAULT, PART = "not_docked", "fault", "part"
VACUUM_KINDS = frozenset({STUCK, JAMMED, WATER_EMPTY, WATER_FULL, BIN, NOT_DOCKED, FAULT})
WHERE_KINDS = (STUCK, NOT_DOCKED)  # the problems worth a room

# A vacuum's states. "Idle" is stopped somewhere, not on its dock.
CLEANING, RETURNING, DOCKED, PAUSED = "cleaning", "returning", "docked", "paused"
# The words two of them are kept as, whoever reads it: it's sitting off its dock.
AWAY_WORD, PAUSED_WORD = "away from its dock", "paused"

# A feeder's: its food (low, or out), the food stuck, anything else (JAMMED and FAULT, above).
FOOD = "food"
FOOD_LOW, FOOD_OUT = "running low on food", "out of food"
FEEDER_KINDS = frozenset({FOOD, JAMMED, FAULT})

# A litter box's: an error, an alert its app was sent, its sani-solution (low, or out). The
# granules are the household's own count, never a reading's.
ERROR, ALERT, SOLUTION, GRANULES = "error", "alert", "solution", "granules"
SOLUTION_LOW, SOLUTION_OUT = "running low on sani-solution", "out of sani-solution"
LITTER_KINDS = frozenset({ERROR, ALERT, SOLUTION})


class CantRead(Exception):
    """The machine couldn't be read or reached now; the message says why."""


@dataclass(frozen=True)
class CycleReading:
    """A washer, dryer or dishwasher, now. None is "can't tell", never "no"."""

    state: str | None
    minutes_left: int | None = None
    word: str = ""  # the brand's own word for the state, when it's kept as that


@dataclass(frozen=True)
class NeedsReading:
    """A machine that needs a person now and then."""

    word: str  # how it is, in words, as it's kept and shown
    problems: dict[str, str] = field(default_factory=dict)  # kind -> words
    sees: frozenset[str] = frozenset()  # the kinds it can tell about

    # The same problem in other words is told again (running low, then out)
    RETELLS: ClassVar[bool] = True
    TABLE: ClassVar[str] = ""  # where what it last showed is kept

    def kept(self) -> dict[str, Any]:
        """What else of it is kept, by column."""
        return {}


@dataclass(frozen=True)
class VacuumReading(NeedsReading):
    state: str | None = None  # CLEANING, RETURNING, DOCKED, PAUSED or IDLE
    battery: int | None = None
    alert: int | None = None  # something it goes on showing until it's cleared, by its code

    RETELLS: ClassVar[bool] = False
    TABLE: ClassVar[str] = "vacuum_states"

    @property
    def settled(self) -> bool:
        """On its dock, or on its way there or round the house: it needn't be sent home."""
        return self.state in (DOCKED, CLEANING, RETURNING)


@dataclass(frozen=True)
class FeederReading(NeedsReading):
    level: int | None = None  # % of food left
    last_fed: tuple[datetime, int] | None = None  # when, and how many portions

    TABLE: ClassVar[str] = "feeder_states"

    def kept(self) -> dict[str, Any]:
        return {"level": self.level}


@dataclass(frozen=True)
class LitterReading(NeedsReading):
    cleaning: bool | None = None
    last_clean: datetime | None = None
    solution_left: int | None = None  # in cleans
    cycles: int | None = None  # cleans, ever
    settings: str = ""  # in words

    TABLE: ClassVar[str] = "litter_states"

    def kept(self) -> dict[str, Any]:
        return {"sani_left": self.solution_left, "sani_unit": "cleans", "cycles": self.cycles}


Reading = CycleReading | NeedsReading

NEEDS: dict[str, type[NeedsReading]] = {
    "vacuum": VacuumReading,
    "feeder": FeederReading,
    "litter_box": LitterReading,
}


def table_of(appliance: str | None) -> str | None:
    """Where the problems one shows are kept, for the machines that show any."""
    reading = NEEDS.get(appliance or "")
    return reading.TABLE if reading is not None else None
