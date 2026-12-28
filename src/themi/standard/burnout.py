"""Burnout mode (F22d, Erin's ideas #33, #122 and #123): everything held, no demands.

"Put me in burnout mode" (or /burnout): every task nudge, check-in, list, approval card
and household nudge waits (a "burnout" pause with no end; nothing is dropped). What they
ask for still comes, and so do replies, urgent alerts, their own reminders, meal nudges
and travel heads-ups. The first reply is a few words with nothing in it to do.

Time-sensitive things don't wait: what can't slip (`burnout_sort.py`, BO2) goes to their
partner for now, from three days before it's due. Its nudges say why (Michael, 2026-11-02:
knowing she has nothing in the tank helps him get it done), in words, never energy scores. An
hourly check hands on the ones that become due later. When it ends, what was handed on and is
still open comes back to them. A medicine is never handed on or held (BO1,
`burnout_medicine.py`).

Check-ins (F22d's second half): each one is held in burnout mode unless they keep it, in
burnout words of their own if they like, and they can add ones that come only then (extra
water, grounding, rest). `set_burnout_check_in` sets that; a new one still waits for their
yes, as any new check-in does (`habit_trial` is capped).

Themi's own messages follow it too (F103b, Michael's bug #360): the morning message has no
task or email buttons, the day's earlier ones lose theirs, and a tap that gets through is
told it's on hold, with [Show me anyway].

It lasts until they turn it off ("I'm out of burnout mode", /burnout off). Only they can
turn it on: a partner asking is told so (F22a's case).

While it's on, each turn's context says so: no suggestions or questions; asked for
something to do, `burnout_task` gives the single lightest thing; worry about what's held
gets validation first, then what's true of it (`burnout_covered`). Nothing is called handled
unless it is (BO2).

Defaults chosen 2026-11-02 while Erin's answers were pending: see BUILD_PROMPTS F22d.
"""

from __future__ import annotations

import logging
import random
import re
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import InvalidValue, Member
from themi.accounts.ties import Hears
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core import keys, partner
from themi.core.tools import SETTINGS, ToolContext, ToolDeclined, ToolFailed, tool
from themi.core.wording import words_in_common
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import YOUR_DAY
from themi.standard import (
    burnout_easing,
    burnout_hello,
    burnout_medicine,
    burnout_partner,
    burnout_plan,
)
from themi.standard.burnout_easing import (
    NOT_EASING_TEXT,
    NOTHING_PILED,
    OFF_TEXT,
    OPEN_SOME,
    Easing,
)
from themi.standard.burnout_hello import Hello
from themi.standard.burnout_medicine import Doses
from themi.standard.burnout_offers import Offers
from themi.standard.burnout_partner import Carrying
from themi.standard.burnout_plan import PAGE, BurnoutPreferences, Plan
from themi.standard.burnout_routines import Steps
from themi.standard.burnout_sort import Coverage, Sorter, named
from themi.standard.habits import CATEGORY as HABIT_CATEGORY
from themi.standard.habits import EXECUTOR as HABIT_EXECUTOR
from themi.standard.habits import KeptHabits
from themi.standard.tasks import Task, TaskBoard

if TYPE_CHECKING:
    from themi.core.services import Services

log = logging.getLogger(__name__)

TOPIC = "burnout"
FOREVER = timedelta(days=3650)  # no end date: it lasts until they turn it off
# Erin (#123): "a brief 'burnout mode enabled, all your tasks are handled, go rest.' With no
# demands", "mix up the phrasing".
# BO2: what can't wait has someone, there's nothing like that, or nobody has it: said only as
# it's true then.
COVERED_TEXTS = (  # never a command: the PDA shield would reword it
    "Burnout mode is on. What can't wait has someone on it, and the rest is on hold.",
    "Burnout mode's on. The things with real dates have someone, and the rest keeps.",
    "It's on. What can't wait is with someone, and everything else is on hold.",
)
NOTHING_DUE_TEXT = "Burnout mode is on. Nothing here has to happen this week."
STARTED_TEXTS = (*COVERED_TEXTS, NOTHING_DUE_TEXT)
UNCOVERED_TEXT = "Burnout mode is on, and the nudges have stopped. {what}"
ONE_DATE_TEXT = "One thing has a real date this week: {0}. It's here if a good moment turns up."
TWO_DATES_TEXT = (
    "Two things have real dates this week: {0}, and {1}. They're here if a good moment turns up."
)
MORE_DATES_TEXT = (
    "A few things have real dates this week. The first two: {0}, and {1}. They're here if a "
    "good moment turns up."
)
ALREADY_TEXT = "Burnout mode is still on. {what}"
STILL_COVERED = "What can't wait has someone on it, and the rest is on hold."
STILL_NOTHING = "Nothing here has to happen this week."
# HH3: said as it starts. Choosing is there if they'd like it, and nothing asks for it.
NOBODY_TEXT = (
    'Nobody else is told, as no one\'s been chosen: "Your people", on the website, is where '
    "that changes."
)
NOT_ON_TEXT = "Burnout mode isn't on."
LIGHTEST_TEXT = "If you'd like one thing: {title}. Nothing at all is fine too."
NOTHING_TEXT = "There's nothing on your list just now. Nothing at all is fine."
HANDED_TEXT = "{name}'s running on empty, so this one's come to you for now."
# F103b (bug #360): a tap on a task button from before it was on. A list would be a demand.
HELD_TEXT = "Burnout mode's on, so all of this is on hold."
ANYWAY_BUTTON = "Show me anyway"
KEEP_TEXT = {
    "keep": "In burnout mode, {idea} still comes{words}.",
    "only": "{idea} now comes only in burnout mode{words}.",
    "held": "In burnout mode, {idea} waits with everything else.",
}
SHORT_TEXT = "A smaller version is fine: {short}."
PLAN_TEXT = "For when you're running on empty: {said}."
PLAN_REMOVED_TEXT = "Taken off the plan for when you're running on empty: {words}."
MOST_TITLES = 8  # named in one answer about what's on hold
ONLY_OFFER = "A check-in just for burnout mode: {idea}"
SIGNAL = (
    "they're in burnout mode: their nudges and check-ins are held. Keep replies short and free "
    "of demands: no suggestions, tasks, plans or questions, and never tell them to rest. Asked "
    "for something to do: burnout_task (one thing, the lightest). Asked what they're "
    "forgetting, or worried about what's held: burnout_covered has the facts; if they're "
    "worried, first a few words that validate the feeling, then those facts in a line. Never "
    "say something is handled, covered or looked after beyond what it says. A grounding idea "
    "only if they ask for one, a single one, from what they've said worked before. One step "
    "per message. To end it, they say so (end_burnout)"
)
SIGNAL_COVERED = "Now: what can't wait this week has someone on it"
SIGNAL_NOTHING = "Now: nothing here has to happen this week"
SIGNAL_UNCOVERED = "Now: something with a real date this week has nobody on it"
NOTHING_ON_LIST = "Nothing is on their list, and nothing is on hold."


def resting(services: Services, member: Member) -> bool:
    """Whether they're in burnout mode now; False without the module."""
    burnout = services.maybe(keys.burnout)
    return burnout is not None and burnout.current(member) is not None


async def held_answer(
    services: Services, member: Member, kind: str, payload: dict[str, Any]
) -> bool:
    """F103b: a tap on a task button while they're in burnout mode is answered with one line
    and a way past it, whose button carries the same payload. False when the tap goes ahead:
    burnout mode is off, or this is the way past."""
    if payload.get("anyway") or not resting(services, member):
        return False
    await services.outbox.send(
        member,
        HELD_TEXT,
        priority=Priority.REPLY,
        buttons=[Button(ANYWAY_BUTTON, kind, {**payload, "anyway": True})],
    )
    return True


def _titles(tasks: list[Task]) -> str:
    said = "; ".join(t.title for t in tasks[:MOST_TITLES])
    return said + (f"; and {len(tasks) - MOST_TITLES} more" if len(tasks) > MOST_TITLES else "")


def _dates(now: Coverage, today: date) -> str:
    """What nobody has, at most two named."""
    first = [named(t, today) for t in now.unowned[:2]]
    text = [ONE_DATE_TEXT, TWO_DATES_TEXT, MORE_DATES_TEXT][min(len(now.unowned), 3) - 1]
    return text.format(*first)


class Burnout:
    def __init__(self, services: Services, board: TaskBoard) -> None:
        self.services = services
        self.board = board
        self.db = services.store.db
        self.pauses = services.outbox.pauses
        self.plan = Plan(self)
        self.easing = Easing(self)
        self.hello = Hello(self)
        self.doses = Doses(self)
        self.sorter = Sorter(self)
        self.carrying = Carrying(self)
        self.steps = Steps(self)
        self.offers = Offers(self)  # BO10: "Up for something?" on a shared display

    def install(self) -> None:
        s = self.services
        s.provide(keys.burnout, self)
        self.board.details.append(self._why_yours)
        self.board.details.append(self._shorter)
        self.board.handed_on.append(lambda task: self._why_yours(task) is not None)
        self.plan.install()
        self.doses.install()
        self.carrying.install()
        self.steps.install()
        self.easing.install()
        s.button_handlers["burnout"] = self.on_button
        s.add_command("/burnout", self.on_command, "Burnout mode: /burnout, /burnout off")
        for t in (
            start_burnout,
            end_burnout,
            burnout_task,
            burnout_covered,
            set_burnout_check_in,
            plan_burnout,
            everything_back,
        ):
            s.tools.register(t)

    def current(self, member: Member) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT * FROM burnout WHERE member_id = ? AND ended_at IS NULL ORDER BY id DESC",
            (member.id,),
        )

    def signals(self, member: Member) -> list[str]:
        """The line for each turn's context while it's on."""
        if self.current(member) is None:
            return [burnout_easing.SIGNAL] if self.easing.current(member) is not None else []
        now = self.sorter.coverage(member)
        state = (
            SIGNAL_UNCOVERED if now.unowned else SIGNAL_NOTHING if now.nothing else SIGNAL_COVERED
        )
        return [f"{SIGNAL}. {state}"]

    def covered(self, member: Member) -> bool:
        """Whether all that can't slip in the next week has someone who isn't resting."""
        return not self.sorter.coverage(member).unowned

    def resting(self) -> set[int]:
        """The ids of everyone in burnout mode now."""
        rows = self.db.query("SELECT DISTINCT member_id FROM burnout WHERE ended_at IS NULL")
        return {int(r["member_id"]) for r in rows}

    def less_shown(self) -> set[int]:
        """BO7: whose part of a shared display is short: resting, or easing back."""
        return self.resting() | self.easing.going()

    def short_routines(self) -> set[int]:
        """Whose routines are their short version now (BO6b), through the first week back."""
        store = self.services.store
        back = {i for i in self.easing.going() if self.easing.first_week(store.get_member(i))}
        return self.resting() | back

    def still_shown(self, member: Member) -> set[int]:
        """BO4: what a shared display still shows of theirs: what can't slip and nobody
        has, and a medicine, which is theirs to tick."""
        if self.current(member) is None:  # BO7: easing back, all but what's still to come
            each = self.board.open_for(member)
            return {t.id for t in each if not self.easing.eased(t, member)}
        unowned = {t.id for t in self.sorter.coverage(member).unowned}
        return unowned | {
            t.id
            for t in self.board.open_for(member)
            if t.medicine or self.plan.stays(t, member)  # BO6a: what their plan leaves with them
        }

    def facts(self, member: Member) -> str:
        """Who has what can't wait, then what's on hold: for the model, when they ask."""
        now, today = self.sorter.coverage(member), self.board.today()
        lines = [f"- {named(t, today)}: {m.name} has it" for t, m in now.owned]
        lines += [f"- {named(t, today)}: nobody has it yet" for t in now.unowned]
        listed = {t.id for t, _ in now.owned} | {t.id for t in now.unowned}
        held = [t for t in self.sorter.concerns(member) if t.id not in listed]
        if not lines and not held:
            return NOTHING_ON_LIST
        out = ["Can't wait, this week:", *(lines or ["- nothing"])]
        if medicines := [t for t in held if t.medicine]:
            out.append(f"Medicines, which still get their nudge: {_titles(medicines)}")
        if kept := [t for t in held if self.plan.stays(t, member)]:
            out.append(f"Still theirs, as they planned: {_titles(kept)}")
        if rest := [t for t in held if not t.medicine and t not in kept]:
            out.append(f"On hold, and kept ({len(rest)}): {_titles(rest)}")
        return "\n".join(out)

    async def start(self, member: Member) -> str:
        if self.current(member) is not None:
            now = self.sorter.coverage(member)
            what = STILL_NOTHING if now.nothing else STILL_COVERED
            return ALREADY_TEXT.format(
                what=_dates(now, self.board.today()) if now.unowned else what
            )
        if (
            self.services.maybe(keys.body_double) is not None
        ):  # BD1a: burnout mode wins over a session
            await self.services.get(keys.body_double).stop_for_other(member)
        now = clock.now()
        going_on = self.easing.back_in(member)
        pause = self.pauses.pause(member, TOPIC, now + FOREVER)
        burnout_id = self.db.execute(
            "INSERT INTO burnout (member_id, pause_id, started_at) VALUES (?, ?, ?)",
            (member.id, pause.id, to_utc_iso(now)),
        )
        self.services.energy.state(member, "burnout", True, reason="burnout mode")  # EM2a
        log.info("Burnout mode on for member %s", member.id)
        self._go_on(burnout_id, member, going_on)
        self.plan.make(member)
        await self.hand_over()
        await self.doses.start(member)
        morning = self.services.maybe(keys.morning)
        if morning is not None:
            await morning.rest(member)
        now = self.sorter.coverage(member)
        if now.unowned:
            text = UNCOVERED_TEXT.format(what=_dates(now, self.board.today()))
        else:
            text = NOTHING_DUE_TEXT if now.nothing else random.choice(COVERED_TEXTS)
        return f"{text} {NOBODY_TEXT}" if self.nobody_chosen(member) else text

    def _go_on(self, burnout_id: int, member: Member, kept: list[tuple[int, int]]) -> None:
        """BO7: on again while easing back: what the partner still had, they carry on with."""
        for task_id, to in kept:
            self.db.execute(
                "INSERT INTO burnout_handoffs (burnout_id, task_id, from_member, to_member, "
                "created_at) VALUES (?, ?, ?, ?, ?)",
                (burnout_id, task_id, member.id, to, to_utc_iso(clock.now())),
            )

    async def end(self, member: Member) -> tuple[str, list[Button]]:
        """What they're told, with [Show me] when something's still open (BO7)."""
        row = self.current(member)
        if row is None:
            return NOT_ON_TEXT, []
        for task in self.board.open_for(member):  # BO7: rounds that passed leave no trace
            if self.easing.lets_go(task):
                await self.board.settle(task)
        await self.easing.drop_dates(member)
        self.db.execute(
            "UPDATE burnout SET ended_at = ? WHERE id = ?", (to_utc_iso(clock.now()), row["id"])
        )
        self.services.energy.state(member, "burnout", False)  # EM2a
        await self.steps.back(int(row["id"]))
        self.pauses.resume(member, TOPIC)
        log.info("Burnout mode off for member %s", member.id)
        return await self.easing.begin(member, row)

    def partner(self, member: Member) -> Member | None:
        """Who takes something on for them: the first of the people they chose for it (HH3:
        `Ties`, never a guess) whom Themi can reach and who isn't in burnout mode too."""
        return self._first(member, "tasks")

    def hears_medicine(self, member: Member) -> Member | None:
        """Who's told of a medicine that isn't ticked off, of the people they chose for it."""
        return self._first(member, "medicine")

    def _first(self, member: Member, about: Hears) -> Member | None:
        chosen = self.services.store.ties.who_hears(member, about)
        return next((m for m in chosen if self.current(m) is None), None)

    def nobody_chosen(self, member: Member) -> bool:
        """Others live here, and nobody's been chosen to take things on."""
        ties = self.services.store.ties
        chosen = any("tasks" in t.hears for t in ties.told(member))
        return not chosen and any(m.reachable for m in ties.others(member))

    def _pauses_back(self) -> None:
        """BO2: `/resume` used to end burnout mode's pause and leave the mode on."""
        for row in self.db.query("SELECT * FROM burnout WHERE ended_at IS NULL"):
            member = self.services.store.get_member(row["member_id"])
            if any(p.topic == TOPIC for p in self.pauses.active(member)):
                continue
            pause = self.pauses.pause(member, TOPIC, clock.now() + FOREVER)
            self.db.execute("UPDATE burnout SET pause_id = ? WHERE id = ?", (pause.id, row["id"]))

    async def _medicines_back(self) -> None:
        """BO1: a medicine handed on before they stayed with their person."""
        for row in self.db.query(
            "SELECT h.id, h.task_id, h.from_member, h.to_member FROM burnout_handoffs h "
            "JOIN burnout b ON b.id = h.burnout_id WHERE b.ended_at IS NULL"
        ):
            task = self.board.get(row["task_id"])
            if not task.medicine or task.status not in ("open", "snoozed"):
                continue
            self.db.execute("DELETE FROM burnout_handoffs WHERE id = ?", (row["id"],))
            if task.assignee == row["to_member"]:
                member = self.services.store.get_member(row["from_member"])
                await self.board.reassign(task.id, member)

    async def hand_over(self) -> int:
        """What can't slip, of anyone in burnout mode, goes to whom they chose for now."""
        self._pauses_back()
        await self._medicines_back()
        handed = 0
        for row in self.db.query("SELECT * FROM burnout WHERE ended_at IS NULL"):
            member = self.services.store.get_member(row["member_id"])
            await self.easing.drop_dates(member)  # BO7
            other = self.partner(member)
            if other is None:
                await self.carrying.last_call(row, member)
                continue  # nobody to hand to: it waits with the rest
            now, waiting = self.carrying.pick(row, member)
            for task in now:
                self.carrying.take(int(row["id"]), task)
                self.db.execute(
                    "INSERT INTO burnout_handoffs (burnout_id, task_id, from_member, "
                    "to_member, created_at) VALUES (?, ?, ?, ?, ?)",
                    (row["id"], task.id, member.id, other.id, to_utc_iso(clock.now())),
                )
                await self.board.reassign(task.id, other)
                handed += 1
            self.steps.hand_on(row, member, other)
            await self.steps.chores(row, other)
            await self.carrying.say(row, member, other, waiting)
            await self.carrying.last_call(row, member)
        return handed

    def carried_from(self, task: Task, by: Member | None = None) -> Member | None:
        """Whose task this was, while whoever has it now carries it for them."""
        row = self.db.one(
            "SELECT h.from_member FROM burnout_handoffs h JOIN burnout b ON b.id = h.burnout_id "
            "WHERE h.task_id = ? AND h.to_member = ? AND b.ended_at IS NULL",
            (task.id, by.id if by is not None else task.assignee),
        )
        return self.services.store.get_member(row["from_member"]) if row is not None else None

    def handed_already(self, member: Member) -> set[int]:
        """What was handed on this time: given back by hand, it isn't handed on again."""
        rows = self.db.query(
            "SELECT h.task_id FROM burnout_handoffs h JOIN burnout b ON b.id = h.burnout_id "
            "WHERE h.from_member = ? AND b.ended_at IS NULL",
            (member.id,),
        )
        return {int(r["task_id"]) for r in rows}

    def short_for(self, task: Task) -> str:
        """BO6b: the smaller way to do it that someone resting gave it in their plan, for
        whoever has it now ("one load, unfolded"); empty without one."""
        for member_id in self.resting():
            if member_id in (task.assignee, task.default_owner) or (
                task.shared and task.is_for(member_id)
            ):
                member = self.services.store.get_member(member_id)
                line = self.plan.line_for(member, task.title)
                if line is not None and line.short:
                    return line.short
        return ""

    def _shorter(self, task: Task) -> str | None:
        short = self.short_for(task)
        return SHORT_TEXT.format(short=short) if short else None

    def _why_yours(self, task: Task) -> str | None:
        """On a handed-on task's nudge: whose it was, and why it's with them now."""
        whose = self.carried_from(task)
        return HANDED_TEXT.format(name=whose.name) if whose is not None else None

    def lightest(self, member: Member) -> Task | None:
        """The single lowest-demand thing they have: least effort, then the soonest due."""
        tasks = [
            t
            for t in self.board.open_for(member)
            if t.status == "open" and not t.medicine and t.due_on is not None
        ]
        far = self.board.today() + timedelta(days=10_000)
        return min(tasks, key=lambda t: (t.effort, t.due_on or far, t.id), default=None)

    async def keep_check_in(self, member: Member, check_in: str, mode: str, words: str) -> str:
        """Set a check-in's place in burnout mode; a new burnout-only one is offered for a
        yes. Returns what to tell them."""
        kept = KeptHabits(self.db)
        rows = self.db.query(
            "SELECT * FROM habits WHERE member_id = ? AND status IN ('active', 'offered')",
            (member.id,),
        )
        scored = [(words_in_common(check_in, r["idea"]), r) for r in rows]
        best = max(scored, key=lambda s: s[0], default=(0, None))
        habit = best[1] if best[0] else None
        if habit is not None:
            kept.in_burnout(int(habit["id"]), mode, words)
            idea = str(habit["idea"])
            said = f' as "{words}"' if words and mode != "held" else ""
            text = KEEP_TEXT[mode].format(idea=f'"{idea}"', words=said)
            return text[:1].upper() + text[1:]
        if mode != "only":
            raise ToolFailed(
                f"They have no check-in like {check_in!r}. A new everyday check-in comes "
                "from the reserve, offered for a yes; here only a burnout-only one can be "
                "added (mode only)."
            )
        habit_id = kept.new_for_burnout(member.id, check_in, words)
        outcome = await self.services.autonomy.stage(
            HABIT_CATEGORY,
            member,
            ONLY_OFFER.format(idea=check_in),
            {"habit": habit_id},
            HABIT_EXECUTOR,
        )
        kept.asked_with(habit_id, outcome.action.id)
        return ""  # the card is the answer

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        if await self.carrying.on_tap(event) or await self.easing.on_tap(event):
            return
        if await self.hello.on_tap(event):
            return
        reply = await self.doses.on_tap(event)
        if reply is not None and event.button.message_id is not None:
            await self.services.outbox.edit(event.member, event.button.message_id, reply)

    async def on_command(self, member: Member, argument: str) -> None:
        if argument.strip().lower() in ("off", "end", "stop"):
            text, buttons = await self.end(member)
        else:
            text, buttons = await self.start(member), []
        await self.services.outbox.send(member, text, priority=Priority.REPLY, buttons=buttons)


# EV1: what turns it on is asking for it, or yes to Themi's own offer (its last message).
ASKS_FOR_IT = re.compile(
    r"\bburn(?:t|ed|ing)?[\s-]*out\b|\b(?:hold|pause|stop) (?:it all|everything|all of it)\b"
    r"|\beverything (?:held|on hold|paused|off)\b",
    re.IGNORECASE,
)


def _burnout(ctx: ToolContext) -> Burnout:
    burnout = ctx.services.maybe(keys.burnout)
    if burnout is None:
        raise ToolFailed("Burnout mode isn't set up.")
    return burnout


@tool(
    "start_burnout",
    "Turn on burnout mode when they ask for it, or say they're burnt out and want "
    "everything held ('put me in burnout mode'), never for a hard day or tiredness alone "
    "('work was brutal, I've got nothing left' is log_energy_note): every task nudge and "
    "check-in is held with no end date, time-sensitive tasks go to whoever they chose, and they "
    "get a short message with nothing to do. Only for the person speaking: someone can't "
    "turn it on for someone else. It's sent as it is: add nothing.",
    {},
)
async def start_burnout(ctx: ToolContext, args: dict[str, Any]) -> str:
    members = ctx.services.store.list_members()
    beside = partner.around(ctx.services.store, ctx.member)
    if partner.about_partner(ctx.request_text, ctx.member, members, beside):
        other = partner.named(ctx.request_text, ctx.member, members, beside)
        name = other.name if other is not None else "they"
        raise ToolFailed(
            f"Not turned on: only {name} can put themselves in burnout mode. Say so kindly, "
            f"and that {name} can say 'burnout mode' to Themi any time; offer to take some "
            "of their things on meanwhile (update_task assign_to: me, for a one-off)."
        )
    if not ASKS_FOR_IT.search(f"{ctx.request_text}\n{ctx.said_before}"):  # EV1
        raise ToolFailed(
            "Not turned on: they didn't ask for burnout mode or say they're burnt out. A hard "
            "day is log_energy_note; you can offer burnout mode, and turn it on if they say yes."
        )
    text = await _burnout(ctx).start(ctx.member)
    ctx.replies.append(text)  # the reply, word for word: no demands added after it
    return f"Done; they're told, word for word: {text!r}. Add nothing."


@tool(
    "end_burnout",
    "Turn burnout mode off when they say they're ready ('I'm out of burnout mode', "
    "'turn burnout mode off'). Things come back a little at a time.",
    {},
)
async def end_burnout(ctx: ToolContext, args: dict[str, Any]) -> str:
    text, buttons = await _burnout(ctx).end(ctx.member)
    if text == NOT_ON_TEXT:
        raise ToolDeclined(text)
    if buttons:
        await ctx.services.outbox.send(ctx.member, text, priority=Priority.REPLY, buttons=buttons)
        ctx.cards.append(text)
    else:
        ctx.replies.append(text)
    return text


@tool(
    "everything_back",
    "After burnout mode, while things come back a little at a time: they want all of it back "
    "as usual now ('give me everything back', 'you can stop holding things back').",
    {},
)
async def everything_back(ctx: ToolContext, args: dict[str, Any]) -> str:
    burnout = _burnout(ctx)
    if burnout.current(ctx.member) is not None:
        raise ToolDeclined("Burnout mode is still on: end_burnout turns it off.")
    text = await burnout.easing.everything_back(ctx.member)
    if text == NOT_EASING_TEXT:
        raise ToolDeclined(text)
    ctx.replies.append(text)
    return text


@tool(
    "burnout_task",
    "In burnout mode, when they ask for something to do ('give me one thing', 'what "
    "could I do?'): the single lightest thing they have, with no push. Never offered "
    "unasked.",
    {},
)
async def burnout_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    burnout = _burnout(ctx)
    if burnout.current(ctx.member) is None:
        raise ToolFailed("Burnout mode isn't on: use day_summary or focus_now instead.")
    if any(name != "burnout_task" for name, _, _ in ctx.calls):
        raise ToolDeclined(  # F42b (bug #204): they told Themi something; that's the answer
            "They told you something this turn, so answer that, and don't offer a task. "
            "This is only for when they ask for something to do."
        )
    task = burnout.lightest(ctx.member)
    text = LIGHTEST_TEXT.format(title=task.title) if task is not None else NOTHING_TEXT
    ctx.replies.append(text)
    return f"They're told, word for word: {text!r}. Add nothing."


@tool(
    "burnout_covered",
    "In burnout mode, when they ask what they're forgetting, whether something is handled, or "
    "worry about what's on hold: who has what can't wait this week, and what's on hold. Only "
    "for an answer: one short line of it, never the whole list unless they ask.",
    {},
)
async def burnout_covered(ctx: ToolContext, args: dict[str, Any]) -> str:
    burnout = _burnout(ctx)
    if burnout.current(ctx.member) is None:
        raise ToolFailed("Burnout mode isn't on: use day_summary instead.")
    return burnout.facts(ctx.member)


@tool(
    "set_burnout_check_in",
    "Which check-ins still come in burnout mode ('keep the water check-in when I'm burnt "
    "out', 'in burnout mode say 'water?' instead'), or a new one that comes only then "
    "('a grounding check-in just for burnout mode'). check_in: the check-in in their words. "
    "mode: keep (it still comes), only (only in burnout mode), held (waits with the rest, "
    "as by default). words: how it's said in burnout mode, in their words, or empty.",
    {
        "check_in": {"type": "string"},
        "mode": {"type": "string", "enum": ["keep", "only", "held"]},
        "words": {"type": "string"},
    },
)
async def set_burnout_check_in(ctx: ToolContext, args: dict[str, Any]) -> str:
    check_in = str(args["check_in"]).strip()
    if not check_in:
        raise ToolFailed("Which check-in? Ask them.")
    text = await _burnout(ctx).keep_check_in(
        ctx.member, check_in, str(args["mode"]), str(args["words"]).strip()
    )
    if not text:
        ctx.answered.append("set_burnout_check_in")
        return "A card asks them for a yes; it starts once they say it. Add nothing."
    ctx.replies.append(text)
    return text


PARTS_SAID = {
    "me": "{words} still comes to you",
    "partner": "{words} goes to {other}",
    "short": "{words} is done the short way{short}",
    "rest": "{words} waits",
}


@tool(
    "plan_burnout",
    "Set what happens to something on the days they're burnt out or running on empty: 'when I'm "
    "burnt out, the cat stuff goes to Eli', 'in burnout mode dinner is just soup', 'the bins can "
    "wait when I'm burnt out'. It changes their plan for later and doesn't turn burnout mode on. "
    "Not for a check-in (set_burnout_check_in). about: the chore, routine or step in their words. "
    "goes: me (it still comes to them), partner, short (a smaller way to do it), rest (it waits), "
    "remove (take it off the plan). short: the smaller way in their words, or empty.",
    {
        "about": {"type": "string"},
        "goes": {"type": "string", "enum": ["me", "partner", "short", "rest", "remove"]},
        "short": {"type": "string"},
    },
)
async def plan_burnout(ctx: ToolContext, args: dict[str, Any]) -> str:
    burnout, member = _burnout(ctx), ctx.member
    words, goes = str(args["about"]).strip(), str(args["goes"])
    burnout.plan.make(member)  # so a line of theirs isn't guessed over later
    if goes == "remove":
        line = burnout.plan.line_for(member, words)
        if line is None:
            raise ToolFailed(f"Nothing in their plan is about {words!r}.")
        burnout.plan.remove(member, line.id)
        text = PLAN_REMOVED_TEXT.format(words=line.words)
    else:
        try:
            line = burnout.plan.add(member, goes, words, str(args["short"]))
        except InvalidValue as exc:
            raise ToolFailed(f"{exc}. Ask them what it's about.") from exc
        other = burnout.partner(member)
        said = PARTS_SAID[goes].format(
            words=line.words,
            other=other.name if other is not None else "someone else, once you've chosen who",
            short=f" ({line.short})" if line.short else "",
        )
        text = PLAN_TEXT.format(said=said)
    ctx.replies.append(text)
    return text


class BurnoutModule(Module):
    """Burnout: handing tasks over when someone's running low."""

    name = "burnout"
    title = "Burnout mode"
    group = YOUR_DAY
    icon = icons.HEART
    summary = "Holds the nudges when someone's burnt out; whoever they chose gets what can't wait."
    outside = STAYS_HOME
    sample = (
        Said("I'm burnt out, can you hold everything?", me=True),
        Said(COVERED_TEXTS[0]),
        Said("burnout mode off", me=True),
        Said(OFF_TEXT.format(fresh=NOTHING_PILED, open=OPEN_SOME.format(n="three"))),
    )
    tool_groups = (SETTINGS,)
    preferences = BurnoutPreferences
    requires = ("tasks",)
    optional = ("routines",)  # BO6b: their short versions
    message_kinds = (
        *burnout_easing.KINDS,
        *burnout_hello.KINDS,
        *burnout_medicine.KINDS,
        *burnout_partner.KINDS,
        *burnout_plan.KINDS,
    )
    migrations = Path(__file__).parent / "burnout_schema"
    ownership = own.tables(
        {
            "burnout_doses": own.member_via("burnout", "burnout_id"),
            "burnout_sorted": own.member_via("burnout", "burnout_id"),
            "burnout_easing": own.member(),
            "burnout_eased": own.member_via("burnout_easing", "easing_id"),
            "burnout_stays": own.member_via("burnout_easing", "easing_id"),
            "burnout_dates": own.member(),
            "burnout_hellos": own.local(),
            "burnout_plan": own.member(),
            "burnout_plans": own.local(),
            "burnout_steps": own.member_via("burnout", "burnout_id"),
            "burnout_carried": own.member_via("burnout", "burnout_id"),
            "burnout_partner_days": own.member_via("burnout", "burnout_id"),
            "burnout_offers": own.member_via("burnout", "burnout_id"),
        }
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi.modules.web import MenuEntry
        from themi.web import burnout_pages

        burnout = ctx.provide(Burnout(ctx.services, ctx.get(TaskBoard)))
        burnout.install()
        ctx.periodic("burnout.hand_over", timedelta(hours=1), burnout.hand_over)
        ctx.periodic("burnout.ease", timedelta(hours=1), burnout.easing.bring)
        ctx.periodic("burnout.hello", timedelta(hours=1), burnout.hello.due)
        ctx.periodic("burnout.sort", timedelta(minutes=5), burnout.sorter.sort)
        ctx.periodic("burnout.plan", timedelta(hours=3), burnout.plan.offer)
        ctx.periodic("burnout.medicine", timedelta(minutes=5), burnout.doses.follow_up)
        ctx.web(
            burnout_pages.routes,
            MenuEntry(
                PAGE,
                "When I'm running on empty",
                "What still comes to you, and what goes to someone else",
                60,
                icons.HEART,
            ),
        )
