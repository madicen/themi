"""AR2: what a module adds doesn't depend on the order modules are turned on in.

A module that looks for another while it installs names it in `requires` or `optional`, so
it goes after it. One that doesn't loses the link, without a word, in a Themi where the
other was turned on later. So the family's modules are installed in shuffled orders, and
every list of hooks, tools and jobs is compared with the template's order."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.scenarios.test_module_lists import build
from tests.scenarios.test_module_lists import options as options  # the fixture
from themi.app import App
from themi.modules import Module
from themi_home.wall import WallModule

SEEDS = range(12)


def name_of(item: object) -> str:
    """A hook by what it is, not which object: its function's name, or its class's."""
    if isinstance(item, (str, int)):
        return str(item)
    if isinstance(item, tuple):
        return f"({', '.join(name_of(part) for part in item)})"
    func = getattr(item, "func", item)  # a partial
    return getattr(func, "__qualname__", None) or type(func).__qualname__


def hooks(app: App) -> dict[str, Counter[str]]:
    """Everything the modules hooked up: each list of hooks on the core's objects and on
    what the modules provide, with the tools, jobs, buttons and commands."""
    s = app.services
    objects: dict[str, object] = {
        "services": s,
        "outbox": s.outbox,
        "autonomy": s.autonomy,
        "energy": s.energy,
        "router": app.router,
        **s._registry(),
    }
    found: dict[str, Counter[str]] = {}
    for name, obj in objects.items():
        for attr, value in getattr(obj, "__dict__", {}).items():
            if isinstance(value, list):
                names = [name_of(x) for x in value if callable(x) or isinstance(x, tuple)]
            elif isinstance(value, dict) and any(callable(v) for v in value.values()):
                names = [f"{k}: {name_of(v)}" for k, v in value.items()]
            elif callable(value) and hasattr(value, "__self__"):  # a hook with one place
                names = [name_of(value)]
            else:
                continue
            found[f"{name}.{attr}"] = Counter(names)
    found["tools"] = Counter(spec.name for spec in s.tools.specs())
    found["jobs"] = Counter(job.name for job in app.periodic)
    found["provided"] = Counter(s.provided())
    return found


def lost(base: dict[str, Counter[str]], now: dict[str, Counter[str]]) -> list[str]:
    out: list[str] = []
    for where in sorted({*base, *now}):
        was, is_now = base.get(where, Counter()), now.get(where, Counter())
        out += [f"{where} lost {x}" for x in was - is_now]
        out += [f"{where} gained {x}" for x in is_now - was]
    return out


@pytest.fixture
def modules(options: dict[str, Any]) -> Callable[[], list[Module]]:
    return lambda: [*family_modules(options), WallModule()]


def test_the_order_modules_are_turned_on_in_changes_nothing(
    family: SeededFamily, fake_telegram: FakeTelegram, modules: Callable[[], list[Module]]
) -> None:
    base = hooks(build(family, fake_telegram, modules()))
    assert len(base) > 50  # it really looked
    differences: dict[str, int] = {}
    for seed in SEEDS:
        shuffled = modules()
        if seed == 0:  # backwards: every two modules the other way round
            shuffled.reverse()
        else:
            random.Random(seed).shuffle(shuffled)
        for line in lost(base, hooks(build(family, fake_telegram, shuffled))):
            differences.setdefault(line, seed)
    assert not differences, "\n".join(
        f"{line} (seed {seed}): a module looks for another while it installs and doesn't "
        "name it in `requires` or `optional`"
        for line, seed in differences.items()
    )


# Each link that was lost when AR2 looked: the module, the one turned on after it, and what
# the first hooks up when the second is there.
LINKS = [
    ("pantry", "email_triage", "EmailTriage.receipt_listeners", "Pantry.on_receipt"),
    ("pantry", "email_triage", "jobs", "pantry.receipts"),
    ("calendar", "email_triage", "EmailTriage.verdict_listeners", "Events.on_email"),
    ("children_baby", "day_summary", "MorningMessage.blocks", "BabyVisits.morning_block"),
    ("children_baby", "day_summary", "MorningMessage.blocks", "Handoff.for_morning"),
    ("children_baby", "pantry", "provided", "BabySupplies"),
    ("body_double", "tasks", "TaskBoard.nudge_buttons", "BodyDouble.nudge_buttons"),
    ("trips", "tasks", "TaskBoard.details", "TripReady._detail"),
    ("cozyla_todos", "lists", "tools", "put_list_on_wall"),
]


@pytest.mark.parametrize(("module", "later", "where", "what"), LINKS)
def test_a_module_turned_on_before_the_one_it_uses_is_still_linked(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    modules: Callable[[], list[Module]],
    module: str,
    later: str,
    where: str,
    what: str,
) -> None:
    every = modules()
    first = [m for m in every if m.name == module]
    last = [m for m in every if m.name == later]
    rest = [m for m in every if m.name not in (module, later)]
    found = hooks(build(family, fake_telegram, [*first, *rest, *last]))
    assert any(what in name for name in found[where]), sorted(found[where])
