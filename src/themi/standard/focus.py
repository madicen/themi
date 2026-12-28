"""When it's too much (O1a, Erin's idea #94): a few things for now, and the rest kept.

For anyone who gives a sign of being overwhelmed, in any words. The message's own words
("overwhelmed", "too much", "pare it down"...) put a line in the turn's context, and
`focus_now` is a core tool, so the model has it whatever the router chose. The morning list
has a "Too much today" button, too.

`focus_now` picks a few of today's open things, three or the person's own number (due or
overdue, not put off or waiting for the chart; what the day summary has): medicines
always, then ones with a time today, then urgent and important (T1), then the lightest.
One message: those few, and a line that the rest are kept. Never energy, never "should".

F22b (bug #121): "for now" is always fewer than what they were looking at, at most one less
than the day (or the morning list the button is on), never under one. Asked again the same
day, it's the lightest one; a third time, nothing ("It's all kept"). Medicines stay each
time.

Just one thing (MM4) has "Something else" (F42e). Once today's are all offered, it goes on to
their open tasks with no due day, important first, then the lightest (F46a, bug #216); on a
day with nothing due, Just one thing starts with those.

The rest (O1b) can be spread over the next two weeks, the most pressing first, each to the
first day with room under a budget: the person's setting, or what they usually get done in
a day (the median of the last four weeks, 2 to 8; 4 with nothing to go by). It's offered
with [Spread them out] [Leave them for now], or done at once when they asked for the rest
to be moved. Medicines and deadline chores stay. A repeating chore goes to its next round
rather than stack on a day. A task on both lists is put off for them alone (F19c), to
that day's morning, so the other still has it.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from collections.abc import Collection
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, ClassVar
from zoneinfo import ZoneInfo

from pydantic import field_validator

from themi import clock
from themi.accounts import Member
from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.accounts.store import MAX_DAY_BUDGET, MAX_FOCUS_COUNT
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.core import keys, listening, partner
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import YOUR_DAY
from themi.standard import priority
from themi.standard.burnout import held_answer
from themi.standard.repeat import next_occurrences
from themi.standard.tasks import Task, TaskBoard, clock_words

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.standard.day_summary import DaySummary

OVERWHELM = re.compile(
    r"\b(?:overwhelm\w*|too much (?:on|to do|today|going on|right now)|"
    r"(?:it'?s|this is|that'?s|everything'?s|all) (?:just )?too much|"
    r"can'?t (?:keep up|cope|do it all|handle (?:it|this|all))|"
    r"pare (?:it|things|this|today|them|that) down|pared down|"
    r"swamped|drowning|snowed under|burn(?:ed|t) out|frazzled|"
    r"so much to do|too many things|stressed out|behind on everything)",
    re.IGNORECASE,
)
SIGNAL = (
    "they sound overwhelmed. focus_now sends a few things for now and keeps the rest; "
    "use it unless they're asking for something else"
)
FOCUS_TEXT = "For now, just {these}:\n{items}"
KEPT_TEXT = "The other {n} are kept; nothing's dropped."
KEPT_ONE_TEXT = "The other one is kept; nothing's dropped."
ALL_TEXT = "That's all there is for today."
NOTHING_TEXT = "Nothing for now. It's all kept."
CLEAR_TEXT = "Nothing's due today. All clear."
SPREAD_TEXT = "The rest are spread out, no more than {budget} on a day:"
STAY_TEXT = "Staying with today, as they can't move: {titles}."
LEFT_TEXT = "The other {n} stay where they are; nothing's dropped."
LEFT_ONE_TEXT = "The other one stays where it is; nothing's dropped."
SPREAD_BUTTON = "Spread them out"
ELSE_BUTTON = "Something else"  # F42e (idea #203): on the one-task message
NO_MORE_TEXT = "That's all of them for now."
UNDATED_TEXT = "No day on that one; nothing's dropped."  # F46a (bug #216)
LEAVE_BUTTON = "Leave them for now"
LOOK_AHEAD = 14  # days the rest can be spread over
HISTORY = timedelta(days=28)  # what usually gets done in a day, from these weeks
USUAL_DAY = 4  # with nothing done yet to go by
BUDGET_RANGE = (2, 8)
MORNING = time(9)  # a shared task put off to a day comes back to them then


PARTNER_SIGNAL = (
    "they say {name} is overwhelmed: it's about {name}, not them, so don't pare their own day "
    "down (focus_now won't). Ask if they'd like to see what's on {name}'s plate (day_summary "
    "whose: partner), or to take some of it on (update_task assign_to: me, for a one-off)"
)


def overwhelmed(text: str) -> bool:
    """Words that say it's too much, from anyone."""
    return bool(OVERWHELM.search(text))


def partner_signal(name: str) -> str:
    return PARTNER_SIGNAL.format(name=name)


def signals(
    text: str, member: Member, members: list[Member], beside: partner.Around = partner.NOBODY
) -> list[str]:
    """The line for the turn's context when the message says it's too much: for them, or
    (bug #126) for their partner."""
    found = OVERWHELM.search(text)
    if found is None:
        return []
    if partner.about_partner_at(text, found.start(), member, members, beside):
        other = partner.named(text, member, members, beside)
        return [partner_signal(other.name)] if other is not None else []
    return [SIGNAL]


def for_partner(
    text: str, member: Member, members: list[Member], beside: partner.Around = partner.NOBODY
) -> Member | None:
    """The partner, when what the message says is about them rather than the speaker."""
    found = OVERWHELM.search(text)
    about = (
        partner.about_partner_at(text, found.start(), member, members, beside)
        if found is not None
        else partner.about_partner(text, member, members, beside)
    )
    return partner.named(text, member, members, beside) if about else None


class FocusPreferences(Preferences):
    """CR7b1: things "for now" when it's too much (O1a), and a day's budget (O1b)."""

    module: ClassVar[str] = "focus"
    row_title: ClassVar[str] = "When it's too much"
    row_order: ClassVar[int] = 20
    focus_count: int = setting(
        3, "Show me just", unit="things for now", low=1, high=MAX_FOCUS_COUNT
    )
    day_budget: int = setting(
        0,
        "With the rest spread out, at most",
        "0: what I usually get done.",
        unit="things on a day",
        low=0,
        high=MAX_DAY_BUDGET,
    )

    def said(self) -> str:
        return f"{self.focus_count} thing{'s' if self.focus_count != 1 else ''} at a time"

    @field_validator("focus_count")
    @classmethod
    def _focus_count(cls, value: int) -> int:
        if not (1 <= value <= MAX_FOCUS_COUNT):
            raise ValueError(f"things for now are between 1 and {MAX_FOCUS_COUNT}")
        return value

    @field_validator("day_budget")
    @classmethod
    def _day_budget(cls, value: int) -> int:
        if not (0 <= value <= MAX_DAY_BUDGET):
            raise ValueError(f"a day's budget is between 0 and {MAX_DAY_BUDGET}")
        return value


class Focus:
    def __init__(self, services: Services, board: TaskBoard, summary: DaySummary) -> None:
        self.services = services
        self.board = board
        self.summary = summary

    def install(self) -> None:
        self.services.provide(keys.focus, self)
        self.services.tools.register(focus_now)
        self.services.button_handlers["focus"] = self.on_button

    def pick(
        self,
        member: Member,
        among: Collection[int] | None = None,
        times: int = 1,
        count: int | None = None,
    ) -> tuple[list[Task], list[Task]]:
        """Today's few for now, and the rest: medicines, a time today, urgent and important,
        then the lightest. `among`: only what was on the list they were looking at. Their own
        number of them, and fewer than there are; asked again (`times` 2), the lightest one;
        a third time, none. Medicines always. `count`: that many, whatever their number
        (MM4: Just one thing on the morning message)."""
        today = self.summary.today(member)
        now = clock.now()

        def order(task: Task) -> tuple[Any, ...]:
            return (
                not task.medicine,
                times > 1 and task.effort,
                self.board.time_of(task, today) is None,
                priority.rank(task, today, now, now),
                task.effort,
                task.id,
            )

        due = sorted(self.summary.due(member, today), key=order)
        if among is not None:
            due = [t for t in due if t.id in among]
        medicines = [t for t in due if t.medicine]
        few = (
            max(
                min(
                    self.services.store.preferences(member.id, FocusPreferences).focus_count,
                    len(due) - 1,
                ),
                1,
            )
            if times == 1
            else max(3 - times, 0)
        )
        if count is not None:
            few = count
        cut = max(few, len(medicines))
        return due[:cut], due[cut:]

    def times(self, member: Member) -> int:
        """How many times it's been too much today, this one included."""
        today = self.summary.today(member)
        start = datetime(today.year, today.month, today.day, tzinfo=self._tz())
        outbox = self.services.outbox
        return outbox.count(member_id=member.id, kind="focus", written_since=start) + 1

    def text(self, member: Member, few: list[Task], rest: list[Task], after: str = "") -> str:
        """The few, then `after` (what became of the rest), or that the rest are kept."""
        if not few:
            return NOTHING_TEXT if rest else CLEAR_TEXT
        today = self.summary.today(member)
        lines = []
        for task in few:
            at = self.board.time_of(task, today)
            lines.append(f"- {clock_words(at)}: {task.title}" if at else f"- {task.title}")
        these = "this" if len(few) == 1 else "these"
        text = FOCUS_TEXT.format(these=these, items="\n".join(lines))
        if after:
            return f"{text}\n{after}"
        if not rest:
            return f"{text}\n{ALL_TEXT}"
        kept = KEPT_ONE_TEXT if len(rest) == 1 else KEPT_TEXT.format(n=len(rest))
        return f"{text}\n{kept}"

    async def send(
        self,
        member: Member,
        *,
        spread: bool = False,
        among: list[int] | None = None,
        count: int | None = None,
    ) -> str:
        """The few for now; the rest spread out at once (`spread`), or offered to be."""
        # EM4: asking for fewer is a sign the day's a lot: it pulls today's read low, gently
        self.services.energy.record(member, "day_hint", -1.0, "asked for fewer things today")
        buttons: list[Button] = []
        times = self.times(member)
        if spread:
            text = await self.spread_now(member, among, times)
        else:
            few, rest = self.pick(member, among, times, count)
            text = self.text(member, few, rest)
            if count == 1 and not few and not rest and (undated := self.undated(member)):
                text = self._undated_text(undated[0], more=len(undated) > 1)  # F46a
                if len(undated) > 1:
                    buttons.append(self._else_button(member, [undated[0].id]))
            if count == 1 and few and (rest or self.undated(member)):
                buttons.append(self._else_button(member, [t.id for t in few]))
            if few and rest:
                which = {"list": among, "times": times}
                buttons += [
                    Button(SPREAD_BUTTON, "focus", {"action": "spread", **which}),
                    Button(LEAVE_BUTTON, "focus", {"action": "leave", **which}),
                ]
        await self.services.outbox.send(
            member, text, priority=Priority.REPLY, kind="focus", buttons=buttons
        )
        return text

    async def on_button(self, event: InboundEvent) -> None:
        """ "Too much today" on the morning list; then Spread them out, or Leave them."""
        assert event.button is not None
        member = self.services.store.get_member(event.member.id)
        payload = event.button.payload
        if await held_answer(self.services, member, "focus", payload):  # F103b
            return
        action, among = payload.get("action"), payload.get("list")
        if action == "else":
            await self._something_else(member, event.button.message_id, payload)
            return
        if action == "focus":
            await self.send(member, among=among)  # the list it's on, not the whole day
            return
        times = int(payload.get("times", 1))
        if action == "spread":
            text = await self.spread_now(member, among, times)
        else:
            few, rest = self.pick(member, among, times)
            left = LEFT_ONE_TEXT if len(rest) == 1 else LEFT_TEXT.format(n=len(rest))
            text = self.text(member, few, rest, left if rest else "")
        if event.button.message_id is not None:
            await self.services.outbox.edit(member, event.button.message_id, text)

    def _else_button(self, member: Member, offered: list[int]) -> Button:
        today = self.summary.today(member)
        return Button(
            ELSE_BUTTON, "focus", {"action": "else", "offered": offered, "day": today.isoformat()}
        )

    async def _something_else(
        self, member: Member, message_id: int | None, payload: dict[str, Any]
    ) -> None:
        """F42e: the next one in focus's order, in place of the one shown. One offered
        already today isn't offered again; an older day's button starts today afresh."""
        today = self.summary.today(member)
        if payload.get("day") != today.isoformat() or message_id is None:
            await self.send(member, count=1)
            return
        offered = [int(i) for i in payload.get("offered", [])]
        ordered, _ = self.pick(member, None, 1, count=10_000)
        left = [t for t in ordered if t.id not in offered]
        undated = [t for t in self.undated(member) if t.id not in offered]
        if not left and not undated:
            await self.services.outbox.edit(member, message_id, NO_MORE_TEXT)
            return
        if left:
            chosen = left[0]
            rest = [t for t in ordered if t.id != chosen.id]
            more = bool(left[1:] or undated)
            text = self.text(member, [chosen], rest, "" if more else NO_MORE_TEXT)
        else:  # F46a (bug #216): today's are all offered; on to the ones with no day
            chosen, more = undated[0], bool(undated[1:])
            text = self._undated_text(chosen, more=more)
        buttons = [self._else_button(member, [*offered, chosen.id])] if more else []
        await self.services.outbox.edit(member, message_id, text, buttons)

    def undated(self, member: Member) -> list[Task]:
        """F46a (bug #216): their open tasks with no due day, for "Something else" once
        today's are offered: not waiting for the chart, not put off past today, important
        first, then the lightest, then the oldest."""
        today = self.summary.today(member)
        ends = datetime(today.year, today.month, today.day, tzinfo=self._tz()) + timedelta(days=1)
        found = [
            t
            for t in self.board.open_for(member)
            if t.due_on is None
            and not self.board.held(t, member)
            and ((until := self.board.put_off_until(t, member)) is None or until < ends)
        ]
        return sorted(
            found, key=lambda t: (priority.IMPORTANCE_ORDER.get(t.importance, 1), t.effort, t.id)
        )

    def _undated_text(self, task: Task, *, more: bool) -> str:
        return FOCUS_TEXT.format(these="this", items=f"- {task.title}") + (
            f"\n{UNDATED_TEXT}" if more else f"\n{NO_MORE_TEXT}"
        )

    # ----- the rest, spread out (O1b) -----------------------------------------------------

    def budget(self, member: Member) -> int:
        """At most this many on a day: their setting, else what they usually get done."""
        if self.services.store.preferences(member.id, FocusPreferences).day_budget:
            return self.services.store.preferences(member.id, FocusPreferences).day_budget
        tz, today = self._tz(), self.summary.today(member)
        midnight = datetime(today.year, today.month, today.day, tzinfo=tz)
        done = self.board.done_between(member, midnight - HISTORY, midnight)
        per_day = Counter(d.at.astimezone(tz).date() for d in done)
        if not per_day:
            return USUAL_DAY
        low, high = BUDGET_RANGE
        return min(max(int(statistics.median(per_day.values())), low), high)

    async def spread_now(
        self, member: Member, among: Collection[int] | None = None, times: int = 1
    ) -> str:
        """The few for now, and the rest moved to the coming days, said by day."""
        few, rest = self.pick(member, among, times)
        if not rest:
            return self.text(member, few, rest)
        budget = self.budget(member)
        today = self.summary.today(member)
        days = [today + timedelta(days=n) for n in range(1, LOOK_AHEAD + 1)]
        load = {d: len(self.summary.due(member, d)) for d in days}  # before anything moves
        placed: dict[date, list[str]] = {}
        stays = []
        for task in rest:  # most pressing first, so they get the nearest days
            if task.medicine or task.due_before_task is not None:
                stays.append(task.title)
                continue
            day = self._next_round(task, today) if not task.shared else None
            if day is None:
                day = next((d for d in days if load[d] < budget), min(days, key=load.__getitem__))
            if task.shared:  # theirs alone: on the other's list it stays as it is
                at = datetime(day.year, day.month, day.day, MORNING.hour, tzinfo=self._tz())
                self.board.snooze(task.id, until=at, by=member)
            else:
                await self.board.reschedule(task.id, day, interactive=True)
            load[day] = load.get(day, 0) + 1
            placed.setdefault(day, []).append(task.title)
        lines = [SPREAD_TEXT.format(budget=budget)] if placed else []
        lines += [f"- {d:%a %d %b}: {', '.join(placed[d])}" for d in sorted(placed)]
        if stays:
            lines.append(STAY_TEXT.format(titles=", ".join(stays)))
        return self.text(member, few, rest, "\n".join(lines))

    def _next_round(self, task: Task, today: date) -> date | None:
        """A repeating chore's next round after today: it goes there rather than stack."""
        if task.repeat is None:
            return None
        tz = self._tz()
        end = datetime(today.year, today.month, today.day, tzinfo=tz) + timedelta(
            days=1, seconds=-1
        )
        found = next_occurrences(task.repeat, end, tz)
        return found[0].date() if found else None

    def _tz(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


@tool(
    "focus_now",
    "When someone sounds overwhelmed, in any words ('it's too much', 'I can't do all this', "
    "'pare today down', 'I'm drowning'): a few of today's things for now (their own "
    "number, three unless they set it; medicines always), and a line that the rest are "
    "kept, with an offer to spread them over the coming days. spread: true only when they "
    "asked for the rest to be moved ('move the rest', 'snooze everything else'): then it's "
    "done at once, never more on a day than they usually manage. It's sent to them as it "
    "is: don't list the tasks again; a short kind line at most. Never mention energy.",
    {"spread": {"type": "boolean"}},
)
async def focus_now(ctx: ToolContext, args: dict[str, Any]) -> str:
    focus = ctx.services.maybe(keys.focus)
    if focus is None:
        raise ToolFailed("This isn't set up.")
    members = ctx.services.store.list_members()
    beside = partner.around(ctx.services.store, ctx.member)
    if (other := for_partner(ctx.request_text, ctx.member, members, beside)) is not None:
        raise ToolFailed(  # bug #126: it pared the speaker's own day down
            f"Nothing changed: this is about {other.name}, not them, and their own day "
            f"stays as it is. Don't say anything was pared down. Offer to show what's on "
            f"{other.name}'s plate (day_summary whose: {other.name}), or to take some of it on."
        )
    if listening.holds_off_solving(ctx.request_text, ctx.member):
        raise ToolFailed(  # F22e (idea #125): ask before problem-solving
            "Not sent: they're sharing how they feel, not asking for anything. Listen and "
            "validate first; offer to pare today down only as a question ('Want me to pick "
            "a few things for now, or just to listen?'), and run this once they say yes."
        )
    text = await focus.send(ctx.member, spread=bool(args["spread"]))
    ctx.answered.append("focus_now")
    return (
        "Sent to them already, word for word:\n"
        f"{text}\n"
        "Don't repeat it: a short kind line at most, or nothing."
    )


class FocusModule(Module):
    """O1a: a few things for now when it's too much."""

    name = "focus"
    message_kinds = (MessageKind("focus", "capacity_half", held_by=("burnout",)),)
    title = "Focus"
    group = YOUR_DAY
    icon = icons.TARGET
    summary = "A few things to do now, when everything feels like too much."
    outside = STAYS_HOME
    sample = (
        Said("today's too much", me=True),
        Said(
            "For now, just water the plants and reply to the school. The other 4 are "
            "kept; nothing's dropped."
        ),
        Said("ok, spread the rest out", me=True),
    )
    preferences = FocusPreferences
    requires = ("tasks", "day_summary")

    def install(self, ctx: ModuleContext) -> None:
        from themi.standard.day_summary import (
            DaySummary,
        )  # at install: importing it at the top is a cycle

        ctx.provide(Focus(ctx.services, ctx.get(TaskBoard), ctx.get(DaySummary))).install()
