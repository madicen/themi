"""What each kind of message is, said once (AR5b).

Everything the outbox sends has a kind ("laundry", "task"). The module that sends it
declares it (`Module.message_kinds`), with everything that depends on it:

- `energy`: what its outcomes teach the energy model (EM2b; `themi.energy.kinds`);
- `held_by`: the pauses that hold it (`themi.channels.pauses.TOPICS`). "Pause everything"
  holds every kind but the ones that go at once, so it isn't named;
- `timing`: "held" by quiet hours, busy times, the daily limit and the rest, as most are;
  "answer", to what they did or asked for, not Themi starting a conversation: held by a
  pause alone, and not counted; "at_once": held by nothing, and not counted.

What the core itself sends is below, with the kinds several modules send. A kind nobody
declares fails `tests/unit/test_message_kinds.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import Literal

Timing = Literal["held", "answer", "at_once"]


@dataclass(frozen=True)
class MessageKind:
    name: str
    energy: str  # "capacity", "capacity_half", "receptivity" or "neither"
    held_by: tuple[str, ...] = ()
    timing: Timing = "held"
    silent: bool = False  # BO8: it arrives without a sound, where the channel can
    as_written: bool = False  # BO3: the PDA shield leaves its words alone
    # CH3: when Themi starts it, a screen others can see (`Channel.shared`) says only that
    # something is waiting: someone's email, health, money, or what one asked to pass on.
    private: bool = False


# While they rest, cook or have company on a job, nudges and check-ins wait. AR9a (Michael,
# 2026-12-15): so does what asks something of them with no hurry, and in burnout mode too; a
# trip holds what only someone at home could do. What can't wait (a child's bag, gear or dose,
# anything safety or travel) is held by "everything" alone.
COMPANY = ("break", "cooking", "body_double")

CORE: tuple[MessageKind, ...] = (
    MessageKind("chat", "receptivity"),
    MessageKind("approval", "receptivity", held_by=("approvals", "burnout")),
    MessageKind("not_ever", "receptivity", private=True),
    MessageKind("rule", "receptivity", held_by=("approvals", "burnout"), private=True),
    # A warm word for something done (F19b): goes when it's news (Michael, 2026-10-30)
    MessageKind("praise", "receptivity", timing="answer"),
    MessageKind("system", "neither"),
    # How an update or restart they asked for went (F23a, bug #130)
    MessageKind("server", "neither", timing="answer", private=True),
    MessageKind("slow_notice", "neither"),
    # BO3: the reply to someone who sounds unsafe, and the partner told on their tap
    MessageKind("safety", "neither", as_written=True),
    MessageKind("company", "neither", timing="at_once", private=True),
    # HH3: asked to be someone's partner here, and who's told now that nothing's guessed
    MessageKind("people", "neither", held_by=(*COMPANY, "burnout"), private=True),
    MessageKind("usage", "neither", private=True),
    MessageKind(
        "bundle_offer", "neither", held_by=(*COMPANY, "burnout"), private=True
    ),  # EM8b: Themi's own offer
)

# Sent by more than one module.
TASK_MESSAGE = MessageKind("task", "capacity", held_by=("tasks", *COMPANY, "burnout", "trip"))
TASK_SUMMARY_MESSAGE = MessageKind(
    "task_summary", "capacity_half", held_by=("tasks", *COMPANY, "burnout", "trip")
)
ROUTINE_MESSAGE = MessageKind(
    "routine", "capacity", held_by=("habits", *COMPANY, "burnout", "trip")
)
# F38b (Michael, bug #191: "prompts to get to events should break through everything"): the
# leave heads-up goes when it's queued. It's a kind, not `urgent`, so it isn't counted as an
# alert either; switching `leave_heads_up` off is how they stop it.
TRAVEL_MESSAGE = MessageKind("travel", "receptivity", timing="at_once")


@cache
def declared() -> dict[str, MessageKind]:
    """Every kind, by name: the core's and each installed module's, on or off, so a message
    left by a module that's been turned off is still held as it was."""
    from themi.config import available_modules

    found = {kind.name: kind for kind in CORE}
    for module in available_modules().values():
        for kind in module.message_kinds:
            found.setdefault(kind.name, kind)
    return found


def held_by(topic: str) -> frozenset[str]:
    """The kinds a pause holds."""
    return frozenset(k.name for k in declared().values() if topic in k.held_by)


def is_silent(kind: str) -> bool:
    """Whether a message of this kind arrives without a sound."""
    found = declared().get(kind)
    return found is not None and found.silent


def is_private(kind: str) -> bool:
    """CH3: not for a screen others can see. A kind nobody declares isn't either."""
    found = declared().get(kind)
    return found is None or found.private


def timed(*timings: Timing) -> tuple[str, ...]:
    """The kinds with any of these timings."""
    return tuple(k.name for k in declared().values() if k.timing in timings)


def timing(kind: str) -> Timing:
    found = declared().get(kind)
    return found.timing if found is not None else "held"


def as_written(kind: str) -> bool:
    found = declared().get(kind)
    return found is not None and found.as_written
