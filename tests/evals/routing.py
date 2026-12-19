"""P3: an offline eval of the tool-group router. No model: for each case in cases.json, the
router picks groups from the message, and the case is scored on whether the tools it
expects were sent (recall) and how many tools went (size).

A router is anything shaped like `choose_groups`: texts in, group names out. Today's word
lists are the baseline; a candidate (embeddings, a small model) is scored the same way.
The registry comes from a built app (the scenario harness), since features register their
tools as they install. `make router-eval` prints the numbers.

P7a adds `routing_cases.json`: about 90 messages (some with the message before, for
follow-ups like "and butter") and the tools they need, in four kinds: plain, paraphrase,
follow-up and two-asks. They're paraphrases of the kinds of thing the family says, with
no names, places, health or money details of theirs, and a person checked each label.
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from tests.evals.scoring import Case, load_cases
from tests.fakes.groups import TOOL_GROUPS, choose_groups
from themi.core.routing import edited_groups
from themi.core.tools import ToolRegistry
from themi.core.wording import names_title

Router = Callable[[Sequence[str]], set[str]]
ROUTING_FILE = Path(__file__).parent / "routing_cases.json"
KINDS = ("plain", "paraphrase", "follow-up", "two-asks", "multi")  # F80h: multi


@dataclass(frozen=True)
class Routable:
    """One message to route: a routing case, or an eval case seen the same way."""

    id: str
    category: str  # an eval case's category, or a routing case's kind
    texts: tuple[str, ...]  # the message, then the one before it (if any)
    needs: tuple[str, ...]  # every one of these tools must be sent
    needs_any: tuple[str, ...] = ()  # and one of these
    requires: tuple[str, ...] = ()  # left out until these tools are built
    # F81c: what the agent sees besides their words: Themi's reply before (routed with the
    # texts, as the agent routes the last messages of either side), the tools that reply
    # ran (F80g's carry-over), and a group a session going on brings (BD1a).
    reply: str = ""
    after: tuple[str, ...] = ()
    session: tuple[str, ...] = ()

    @property
    def routed(self) -> tuple[str, ...]:
        """What the router is given: the texts, then Themi's reply before (if any)."""
        return (*self.texts, self.reply) if self.reply else self.texts


STAGE_OF = {"baby": "baby", "little": "little", "school": "school_age", "tween": "tween"}


def _session(case: Case) -> tuple[str, ...]:
    """The groups its setup has the app send, whatever the words (the app's `group_sources`
    and `text_group_sources`; tests/scenarios/test_tool_groups.py checks the app does)."""
    found = set()
    for step in case.setup:
        if "body_double" in step:
            found.add("body_double")
        if step.get("child") in STAGE_OF and "wren" in case.message.lower():
            found.add(STAGE_OF[step["child"]])  # EV3: a child named
        did, args = step.get("did", ("", {}))
        if did == "start_talk" or "talk" in step:
            found.add("talks")
        if did in ("start_cooking", "start_timer"):
            found.add("recipes")
        if did == "add_to_fridge" and any(
            names_title(case.message, i["what"]) for i in args["items"]
        ):
            found.add("fridge")
        if did == "add_routine_item" and names_title(case.message, args["title"]):
            found.add("wall")  # F60a
    return tuple(sorted(found))


def from_case(case: Case) -> Routable:
    return Routable(
        case.id,
        case.category,
        (case.message,),
        case.expect,
        case.expect_any,
        case.requires,
        session=_session(case),  # F81c: its setup starts one
    )


def load_routing_cases(path: Path = ROUTING_FILE) -> list[Routable]:
    raw = json.loads(path.read_text())["cases"]
    return [
        Routable(
            id=item["id"],
            category=item["kind"],
            texts=(item["message"], *([item["before"]] if item.get("before") else [])),
            needs=tuple(item.get("tools", [])),
            needs_any=tuple(item.get("any_of", [])),
            reply=item.get("reply", ""),
            after=tuple(item.get("after", [])),
            session=tuple(item.get("session", [])),
        )
        for item in raw
    ]


@dataclass(frozen=True)
class Routed:
    case: Routable
    groups: frozenset[str]
    needs_group: bool  # an expected tool is outside the core
    offered: bool  # every expected tool (and one of expect_any) was sent
    tools_sent: int
    missing: tuple[str, ...]  # expected tools that weren't sent


@dataclass(frozen=True)
class Totals:
    cases: int
    needing: int  # cases needing a group beyond the core
    offered: int  # of those, the ones that got it
    tools_sent: float  # median

    @property
    def recall(self) -> float:
        return self.offered / self.needing if self.needing else 1.0


def route_case(case: Case | Routable, router: Router, registry: ToolRegistry) -> Routed:
    case = from_case(case) if isinstance(case, Case) else case
    groups = frozenset(
        router(case.routed)
        | edited_groups(case.after, lambda name: TOOL_GROUPS.get(name, "core"))
        | set(case.session)
    )
    sent = {spec.name for spec in registry.specs(set(groups))}
    missing = tuple(name for name in case.needs if name not in sent)
    if case.needs_any and not sent & set(case.needs_any):
        missing += case.needs_any
    wanted = (*case.needs, *case.needs_any)
    return Routed(
        case=case,
        groups=groups,
        needs_group=any(name in TOOL_GROUPS for name in wanted),
        offered=not missing,
        tools_sent=len(sent),
        missing=missing,
    )


def route_cases(
    registry: ToolRegistry,
    router: Router = choose_groups,
    cases: Sequence[Case | Routable] | None = None,
) -> list[Routed]:
    """Every case whose tools exist (as the evals skip `requires` not yet built): by
    default the eval cases and the routing cases (P7a)."""
    known = {spec.name for spec in registry.specs()}
    chosen = [*load_cases(), *load_routing_cases()] if cases is None else cases
    routable = [from_case(c) if isinstance(c, Case) else c for c in chosen]
    return [
        route_case(case, router, registry)
        for case in routable
        if set((*case.requires, *case.needs, *case.needs_any)) <= known
    ]


def totals(routed: list[Routed]) -> Totals:
    needing = [r for r in routed if r.needs_group]
    return Totals(
        cases=len(routed),
        needing=len(needing),
        offered=sum(1 for r in needing if r.offered),
        tools_sent=statistics.median(r.tools_sent for r in routed) if routed else 0,
    )


def format_routing(routed: list[Routed]) -> str:
    lines = []
    for category in sorted({r.case.category for r in routed}):
        t = totals([r for r in routed if r.case.category == category])
        lines.append(
            f"{category:<18} recall {t.offered}/{t.needing}  tools sent {t.tools_sent:g} (median)"
        )
    t = totals(routed)
    lines.append(
        f"{'all':<18} recall {t.offered}/{t.needing} ({t.recall:.0%})  "
        f"tools sent {t.tools_sent:g} (median), {t.cases} cases"
    )
    lines += [f"  missed {r.case.id}: {', '.join(r.missing)}" for r in routed if not r.offered]
    return "\n".join(lines)
