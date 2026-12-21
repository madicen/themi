"""F103d (Michael's bug #358): which event an errand comes before, when they didn't name it.

"I have to drop Allie off at the in-law's before my appointment" took three messages: the
model took the appointment for tomorrow's, which had no address, and asked for a time. Now,
when their words don't name the event the model sent, Themi looks at what's still to come on
their own calendar today (tomorrow when there's nothing): one event is the one; with more,
one card asks, and a tap (or its name said back, F103g) adds the errand with all they said.

    Before which one?
    [Dentist, 2 pm] [Haircut, 4:30 pm] [Not now]
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.autonomy import AutonomyError
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.calendar_view import Entry
from themi.core.choice_cards import NOT_NOW
from themi.core.tools import ToolAsks, ToolContext, ToolFailed
from themi.core.wording import FILLER, name_key, same_word, untitled
from themi_google import keys
from themi_google.connectors.gcal.busy import TASK_BLOCK

if TYPE_CHECKING:
    from themi.core.services import Services

KIND = "before_event"
MAX_EVENTS = 3
QUESTION_TEXT = "{title}: before which one?"
LATER_TEXT = "{title}: left off the calendar for now."
WAITING_TEXT = "{title}: waiting for a yes on the card below."
FAILED_TEXT = "{title}: I couldn't time that one, so nothing's on the calendar yet."

# What they called it ("before my appointment"), up to the end of the phrase.
BEFORE_PHRASE = re.compile(
    r"\b(?:before|ahead of|on (?:the|my|our) way to)\s+([^.,;!?]+)"
    r"|\b(?:go|going|get|getting|heading|head|drive) to (my|our|the) (appointment|appt|meeting)\b",
    re.I,
)
# Words that say a thing is on the calendar without saying which.
VAGUE = FILLER | {
    "go", "going", "leave", "leaving", "have", "i", "we", "it", "that", "then", "be", "get",
    "head", "heading", "thing", "meeting", "today", "tonight", "later", "afternoon", "morning",
    "evening", "visit", "before", "ahead", "way", "am", "pm", "drive",
    "there", "is", "s", "ve", "ll", "m", "to", "class", "session",
}  # fmt: skip
DAY_SAID = re.compile(
    r"\b(?:tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day|next week|"
    r"the \d{1,2}(?:st|nd|rd|th))\b",
    re.I,
)


def vaguely_said(texts: Sequence[str]) -> bool:
    """They said it comes before something, and not what: "before my appointment"."""
    for text in texts:
        for found in BEFORE_PHRASE.finditer(text or ""):
            words = name_key(found.group(0)).split()
            if not [w for w in words if not w.isdigit() and w not in VAGUE]:
                return True
    return False


def to_come(services: Services, ctx: ToolContext, title: str, tz: ZoneInfo) -> list[Entry]:
    """Their own events with a title still to start today, or else tomorrow; soonest first."""
    reader = services.maybe(keys.calendars)
    if reader is None:
        return []
    now = clock.now()
    today = now.astimezone(tz).date()
    end = datetime.combine(today + timedelta(days=2), time(), tz)
    seen: dict[tuple[str, datetime], Entry] = {}
    waiting = services.maybe(keys.events)  # F109a: on a card not answered yet
    cards = [e for e in waiting.waiting(ctx.member) if e.starts_at < end] if waiting else []
    for e in [*reader.entries(ctx.member, now, end), *cards]:
        if (
            e.all_day
            or e.starts_at <= now
            or untitled(e.title)
            or str(e.source or "").startswith(TASK_BLOCK)
            or name_key(e.title) == name_key(title)
        ):
            continue
        seen.setdefault((name_key(e.title), e.starts_at), e)
    found = sorted(seen.values(), key=lambda e: e.starts_at)
    first = [e for e in found if e.starts_at.astimezone(tz).date() == today]
    return first or found


def _clock(moment: datetime) -> str:
    return f"{moment.hour % 12 or 12}{f':{moment:%M}' if moment.minute else ''} {moment:%p}".lower()


def label(entry: Entry, tz: ZoneInfo) -> str:
    starts = entry.starts_at.astimezone(tz)
    title = entry.title if len(entry.title) <= 30 else entry.title[:29].rstrip() + "…"
    day = "" if starts.date() == clock.now().astimezone(tz).date() else f"{starts:%a} "
    return f"{title}, {day}{_clock(starts)}"


async def which(
    ctx: ToolContext, args: dict[str, Any], before: str, title: str, tz: ZoneInfo
) -> str | None:
    """The event's words to time the errand from: the model's when their words name it (or
    nothing else fits), or the one it has to be. None when a card has asked them."""
    from themi_google.events import time_said

    travel = ctx.services.maybe(keys.travel)
    texts = [ctx.request_text, ctx.previous_text]
    if travel is None or not vaguely_said(texts) or any(DAY_SAID.search(t or "") for t in texts):
        return before
    found = travel.next_event(ctx.member, before, waiting=True)
    if found is not None:
        if found[0].id != ctx.member.id:
            return before  # someone else's: they said whose
        own = set(name_key(title).split())
        said = {
            w for w in name_key(" ".join([*texts, ctx.said_before])).split()
            if len(w) > 2 and w not in VAGUE and w not in own
        }  # fmt: skip
        if any(same_word(w, t) for w in said for t in name_key(found[1].title).split()):
            return before
    events = to_come(ctx.services, ctx, title, tz)
    at_that_time = [e for e in events if time_said(texts, f"{e.starts_at.astimezone(tz):%H:%M}")]
    events = at_that_time or events
    if not events:
        return before
    if len(events) == 1:
        return events[0].title
    said_text = " ".join(t for t in (ctx.previous_text, ctx.request_text) if t)
    payload = {"args": args, "title": title, "said": said_text}
    question = QUESTION_TEXT.format(title=title)
    choices = [Button(label(e, tz), KIND, {**payload, "to": e.title}) for e in events[:MAX_EVENTS]]
    await ctx.services.outbox.send(
        ctx.member, question, priority=Priority.REPLY,
        buttons=[*choices, Button(NOT_NOW, KIND, {**payload, "to": ""})],
    )  # fmt: skip
    ctx.cards.append(question)
    return None


async def on_button(services: Services, event: InboundEvent) -> None:
    """The one they picked: the errand is added as they'd asked for it."""
    assert event.button is not None
    member = services.store.get_member(event.member.id)
    payload = event.button.payload
    title, to = str(payload["title"]), str(payload["to"])
    said = LATER_TEXT.format(title=title) if not to else await _add(services, member, payload)
    if event.button.message_id is not None:
        await services.outbox.edit(member, event.button.message_id, said)
    else:
        await services.outbox.send(member, said, priority=Priority.REPLY)


async def _add(services: Services, member: Any, payload: dict[str, Any]) -> str:
    from themi_google.events import add_calendar_event

    title, to = str(payload["title"]), str(payload["to"])
    ctx = ToolContext(member, services, request_text=f"{payload['said']} (before {to})")
    try:
        proposal = await add_calendar_event.handler(ctx, {**payload["args"], "before": to})
        outcome = await services.autonomy.stage(
            proposal.category, member, proposal.summary, proposal.payload, proposal.executor,
            interactive=True, requested=True, expires=proposal.expires, lines=proposal.then,
        )  # fmt: skip
    except ToolAsks as exc:
        return exc.question
    except (ToolFailed, AutonomyError):
        return FAILED_TEXT.format(title=title)
    if outcome.action.status == "pending":
        return WAITING_TEXT.format(title=title)
    if outcome.action.status != "done":
        return FAILED_TEXT.format(title=title)
    return "\n".join([outcome.message, *proposal.then])
