"""KB13: time away from home with someone else: the grandparents', daycare. She leaves
(`away`) and comes back (`home`), with what they were told about her while she was gone, as
rough numbers and never as logs with made-up times. The hours between are unknown, not empty:
nobody's sleep, gap or night is counted across them.

Energy: none of its own; a night she was away says nothing about her parents' (`baby_nights`)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Child
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi_home import keys
from themi_home.baby import (
    OTHER_HOME,
    BabyLogs,
    ChildLog,
    clock_words,
    length_words,
    say_line,
    when_from_words,
    which_baby,
)

ROUGH = ("slept", "fed", "wet", "dirty")  # a home log's: slept in minutes, the rest counts
MOST = {"slept": 24 * 60, "fed": 30, "wet": 30, "dirty": 30}
LONGEST = timedelta(days=30)  # a time away told about afterwards


@dataclass(frozen=True)
class Away:
    left: datetime
    back: datetime | None  # None: she's still there
    place: str  # "grandparents'", or "" for somewhere else
    told: dict[str, int]  # what they said she did there: ROUGH's numbers, those they knew

    def until(self, now: datetime) -> datetime:
        return self.back or now


def told_from(details: dict[str, str]) -> dict[str, int]:
    """The rough numbers in a log's (or a form's) details, those given and possible."""
    found = {k: int(v) for k in ROUGH if (v := details.get(k, "").strip()).isdigit()}
    return {k: n for k, n in found.items() if 0 < n <= MOST[k]}


def told_words(told: dict[str, int]) -> str:
    """'slept about 1 hour 30 minutes, fed 2 times, 2 wet and 1 dirty diapers'."""
    parts = []
    if told.get("slept"):
        parts.append(f"slept about {length_words(timedelta(minutes=told['slept']))}")
    if fed := told.get("fed"):
        parts.append(f"fed {'once' if fed == 1 else f'{fed} times'}")
    diapers = [f"{told[k]} {k}" for k in ("wet", "dirty") if told.get(k)]
    if diapers:
        one = sum(told.get(k, 0) for k in ("wet", "dirty")) == 1
        parts.append(f"{' and '.join(diapers)} diaper{'' if one else 's'}")
    return ", ".join(parts)


def spans(logs: BabyLogs, child_id: int, start: datetime, end: datetime) -> list[Away]:
    """Her times away that touch [start, end), as they were: not cut to it."""
    before = logs.last(child_id, "away", "home", before=start)
    entries = [before] if before is not None and before.kind == "away" else []
    entries += [e for e in logs.between(child_id, start, end) if e.kind in ("away", "home")]
    out: list[Away] = []
    left: ChildLog | None = None
    for entry in entries:
        if entry.kind == "away" and left is None:
            left = entry
        elif entry.kind == "home" and left is not None:
            out.append(_span(left, entry))
            left = None
    if left is not None:
        out.append(_span(left, logs.first_after(child_id, "home", left.at)))
    if logs.days_away is not None:  # HH19: nobody here knows those hours either
        out += [Away(a, b, OTHER_HOME, {}) for a, b in logs.days_away(child_id, start, end)]
    return sorted(out, key=lambda a: a.left)


def _span(left: ChildLog, home: ChildLog | None) -> Away:
    told = told_from(home.details) if home is not None else {}
    return Away(left.at, home.at if home is not None else None, left.details.get("place", ""), told)


def hours_in(away: list[Away], start: datetime, end: datetime) -> timedelta:
    """How much of [start, end) she was away for."""
    total, upto = timedelta(), start
    for one in sorted(away, key=lambda a: a.left):  # two that overlap count once
        since, until = max(one.left, upto), min(one.until(end), end)
        if until > since:
            total, upto = total + (until - since), until
    return total


# ----- the tool -----------------------------------------------------------------------


@tool(
    "child_away",
    "The baby's with someone else for a while: the grandparents', daycare. action leave: the "
    "baby's gone there ('she's at my parents' until 4', 'dropped him at daycare at 9'). action "
    "back: home again ('picked them up', 'she's home'). action was: told afterwards, both times "
    "known ('she was at my parents' from 9 to 3:30'). place: in a few words ('my parents'', "
    "'daycare'), '' if not said. left, back: the times in their words, with am or pm when it's "
    "clear ('9am', '20 minutes ago'), '' for now. day: today or yesterday, the day the baby came "
    "home. What the person looking after the baby said, only if they say it: slept_minutes, fed "
    "(times), wet and dirty (diapers), 0 when not said. asleep: the baby came home asleep. A plan "
    "for later isn't this: it's the calendar's.",
    {
        "child": {"type": "string"},
        "action": {"type": "string", "enum": ["leave", "back", "was"]},
        "place": {"type": "string"},
        "left": {"type": "string"},
        "back": {"type": "string"},
        "day": {"type": "string", "enum": ["today", "yesterday"]},
        "slept_minutes": {"type": "integer"},
        "fed": {"type": "integer"},
        "wet": {"type": "integer"},
        "dirty": {"type": "integer"},
        "asleep": {"type": "boolean"},
    },
)
async def child_away(ctx: ToolContext, args: dict[str, Any]) -> str:
    logs = ctx.services.maybe(keys.baby_logs)
    if logs is None:
        raise ToolFailed("The Baby module isn't on.")
    baby = which_baby(ctx, logs, str(args.get("child") or ""))
    zone, now, action = logs.tz(), clock.now(), args["action"]
    place = " ".join(str(args.get("place") or "").split())[:40].removeprefix("at ")
    told = told_from(
        {k: str(args.get("slept_minutes" if k == "slept" else k) or "") for k in ROUGH}
    )
    details = {k: str(n) for k, n in told.items()}
    if action == "leave":
        left = _time(str(args.get("left") or ""), now, zone)
        gone = logs.away(baby.id, left)
        if gone is not None:
            return f"{baby.called}'s already away, since {logs.clock_words(gone.at)}."
        entry = logs.log(baby.id, "away", {"place": place}, at=left, by=ctx.member, made=now)
        return await _said(ctx, logs, entry, f"{_at(baby, place)} since {logs.clock_words(left)}.")
    day_end = now
    if args.get("day") == "yesterday":
        midnight = now.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = midnight - timedelta(minutes=1)
    back = _time(str(args.get("back") or ""), day_end, zone)
    if action == "was":
        if not str(args.get("left") or "").strip():
            raise ToolAsks("Ask them when she left.", baby.spoken("When did she leave?"))
        left = _time(str(args["left"]), back, zone)
        if left >= back or back - left > LONGEST:
            raise ToolFailed("She has to have left before she came back; ask them the times.")
        if spans(logs, baby.id, left, back):
            raise ToolFailed(f"A time away is logged for {baby.called} then already.")
        logs.log(baby.id, "away", {"place": place}, at=left, by=ctx.member, made=now)
    gone = logs.away(baby.id, back)
    if gone is None:
        return f"{baby.called} isn't logged as away, so there's nothing to end."
    entry = logs.log(baby.id, "home", details, at=back, by=ctx.member, made=now)
    if args.get("asleep"):
        logs.log(baby.id, "sleep", at=back, by=ctx.member, made=now)
    where = gone.details.get("place", "")
    same = gone.at.astimezone(zone).date() == back.astimezone(zone).date()
    ended = clock_words(back, back, zone) if same else logs.clock_words(back)
    times = f"{logs.clock_words(gone.at)} to {ended}"
    line = f"{_at(baby, where)}, {times}{f': {told_words(told)}' if told else ''}."
    return await _said(ctx, logs, entry, line)


def _at(baby: Child, place: str) -> str:
    """'Allie away at my parents'': as they said it, so in their words."""
    return f"{baby.called} away{f' at {place}' if place else ''}"


async def _said(ctx: ToolContext, logs: BabyLogs, entry: ChildLog, line: str) -> str:
    return await say_line(ctx, logs, entry, f"Logged: {line}")


def _time(words: str, now: datetime, zone: ZoneInfo) -> datetime:
    try:
        return when_from_words(words, now, zone)
    except ValueError as exc:
        raise ToolAsks(
            f"Couldn't tell when '{words}' was: ask them the time.", "What time was it?"
        ) from exc
