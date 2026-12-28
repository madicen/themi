"""HH18 in chat: whose day it is, for the parents here and, from the teen stage, for the child;
and HH22, a dose given at another home that has no Themi to say so."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from themi import clock, region
from themi.accounts import Child
from themi.core.prompts import as_data
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi_home import keys
from themi_home.baby import when_from_words
from themi_home.two_homes import DAYS_PAGE, TwoHomes
from themi_home.two_homes_days import day_words

AHEAD = 28
CHILD_AHEAD = 14


def _homes(ctx: ToolContext) -> TwoHomes:
    found = ctx.services.maybe(keys.two_homes)
    if found is None:
        raise ToolFailed("The Two homes module isn't on.")
    return found


def _child(ctx: ToolContext, homes: TwoHomes, name: str) -> Child:
    theirs = homes.children.children_of(ctx.member.id)
    if not theirs:
        raise ToolFailed("Only a child's guardian can ask that.")
    said = name.strip().casefold()
    named = [c for c in theirs if said in (c.name.casefold(), c.called.casefold())]
    if named or len(theirs) == 1:
        return (named or theirs)[0]
    names = " or ".join(c.called for c in theirs)
    raise ToolAsks(f"Ask which child ({names}).", f"Which one: {names}?")


def day_lines(homes: TwoHomes, child: Child, days: int, first: date | None = None) -> list[str]:
    """Whose each day is, a stretch to a line, with its handover."""
    found, zone = homes.days, homes.days.zone()
    first = first or clock.now().astimezone(zone).date()
    names, lines, start = found.names(child.id, first), [], first
    for n in range(1, days + 1):
        day = first + timedelta(days=n)
        home = found.owner(child.id, start)
        if n < days and found.owner(child.id, day) == home:
            continue
        if home is not None:
            last = day - timedelta(days=1)
            span = day_words(start) + ("" if last == start else f" to {day_words(last)}")
            line = f"{span}: {found.called(home, names)}"
            if (change := found.handover_on(child.id, start)) is not None:
                at = region.clock(change.at.astimezone(zone), minutes=True)
                line += f", from {at}{', ' + change.place if change.place else ''}"
            lines.append(line)
        start = day
    return lines


def event_lines(homes: TwoHomes, child: Child, days: int) -> list[str]:
    """What's on in both homes' schedule: only what the link carries."""
    now = clock.now()
    return [
        f"{homes.schedule.when(e)}: {e.title}{' (' + e.place + ')' if e.place else ''}"
        for e in homes.schedule.between(child.id, now, now + timedelta(days=days))
    ]


def for_the_child(homes: TwoHomes, child: Child) -> str:
    """What a teen sees in their own chat (Michael, 2026-12-28): whose days, handovers and
    appointments, from both homes. "" before the teen stage: the link tells a younger child
    nothing. KN2's chat says it."""
    if not homes.children.in_stage(child.id, "teen"):
        return ""
    days, events = day_lines(homes, child, CHILD_AHEAD), event_lines(homes, child, CHILD_AHEAD)
    parts = ["\n".join(days)] if days else []
    if events:
        parts.append("\n".join(events))
    return "\n\n".join(parts) or "Nothing's down for the next two weeks."


@tool(
    "whose_days",
    "Which home a child with two homes is at, now and over the next four weeks, with the "
    "handovers, and what's on their shared schedule ('who has Ivo on Friday?', 'whose weekend is "
    "it?', 'when's the next handover?'). child: the name, or '' with one child. 'here' is this "
    "home. Answer only the day they asked about. Never count or compare the homes' days, nights or "
    "doses, or say who has more: say you don't keep count. Days are changed on the Whose days "
    "page, where the other parent agrees them.",
    {"child": {"type": "string"}},
)
async def whose_days(ctx: ToolContext, args: dict[str, Any]) -> str:
    homes = _homes(ctx)
    child = _child(ctx, homes, str(args.get("child") or ""))
    lines = day_lines(homes, child, AHEAD)
    if not lines:
        return (
            f"No days are set for {child.called}: a guardian sets them on {DAYS_PAGE}"
            f"?child={child.id} ('Whose days', from Children)."
        )
    today = f"Today is {day_words(clock.now().astimezone(homes.days.zone()).date())}."
    words = [today, f"Now: {homes.days.now_words(child)}", *lines]
    if events := event_lines(homes, child, AHEAD):
        words += ["On the schedule:", *events]
    # the places and titles may be the other home's words
    return as_data(f"{child.called}'s two homes", "\n".join(words))


@tool(
    "given_elsewhere",
    "Write down a dose the child was given at their OTHER home, told by a parent here ('he had "
    "Tylenol at his dad's at noon', 'she got her antibiotic at the other house this morning'), so "
    "it counts before the next one. A dose given here is log_child. medicine and dose as they "
    "said them, dose '' if not said, never worked out. when: the time in their words, '' only if "
    "it was just now; with no time said, ask. child: the name, or '' with one child.",
    {
        "child": {"type": "string"},
        "medicine": {"type": "string"},
        "dose": {"type": "string"},
        "when": {"type": "string"},
    },
)
async def given_elsewhere(ctx: ToolContext, args: dict[str, Any]) -> str:
    homes = _homes(ctx)
    child = _child(ctx, homes, str(args.get("child") or ""))
    if homes.linked(child.id) is not None:
        raise ToolFailed(
            "The homes are linked: the other home's Themi sends each dose logged there. If it "
            "isn't in the log, it wasn't logged there."
        )
    medicine = " ".join(str(args.get("medicine") or "").split())
    if not medicine:
        raise ToolAsks("Ask which medicine.", "Which medicine was it?")
    now, zone = clock.now(), homes.days.zone()
    try:
        at = when_from_words(str(args.get("when") or ""), now, zone)
    except ValueError as exc:
        raise ToolAsks("Couldn't tell when: ask them the time.", "What time was it?") from exc
    saved = homes.doses.medicines.saved_for(child.id, medicine)
    dose = str(args.get("dose") or "") or (saved.dose if saved else "")
    entry = await homes.doses.given_there(child.id, saved.name if saved else medicine, dose, at)
    said = homes.record.logs.clock_words(entry.at)
    return f"Written down: {medicine} at {said}, at the other home. It counts before the next dose."


__all__ = ["day_lines", "event_lines", "for_the_child", "given_elsewhere", "whose_days"]
