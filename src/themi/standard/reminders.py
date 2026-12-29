"""Reminders that follow how much a task matters (C2c; the family's decision, 2026-10-26).

- End of day: two hours before a person's quiet hours start, one message lists
  what's due today and still open, low-importance ones left out, with a tick
  for each (bug #107). Nothing open, nothing sent.
- Overdue: a task whose due date has passed is raised again on a rhythm set by
  its importance (high every day, normal every other day, low every week), and
  each time more specifically:
    1. "Overdue: Clean the kitchen, due Wednesday."
    2. ...and the smallest version of it (its lightest step).
    3. ...and a moment that looks lighter, and an offer to move it or hand it on.
  Never more demanding, only more concrete (the plan's PDA rules). Chores whose
  missed rounds roll on or move to the next day, and deadline chores, move by
  themselves instead.

Importance is set with `set_task_importance`; medicine-like chores from a
display start as high.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Member, NotFound
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import TASK_SUMMARY_MESSAGE, MessageKind
from themi.channels.outbox import Priority
from themi.core import groups, keys
from themi.core.services import Services
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.core.wording import and_list, title_matches
from themi.localtime import member_day, to_utc_iso
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import TASKS
from themi.standard.contacts import number_for
from themi.standard.tasks import IMPORTANCE, Task, TaskBoard, clock_words, day_arg, top_steps

log = logging.getLogger(__name__)

CADENCE = {"high": 1, "normal": 2, "low": 7}  # days between overdue reminders
DAY_END_BEFORE_QUIET = timedelta(hours=2)
DAY_END_KEY = "day-end-"
DAY_END_BUTTONS = 6
DAY_END_DONE = "Today's list: all done."
DAY_END_TEXT = "Still open today: {items}. Done any of them already? Tomorrow's fine too."
MEDICINE = re.compile(
    r"\b(?:pills?|meds?|medicine|medication|drops|cream|tabs?|insulin|dose)\b", re.IGNORECASE
)
REMINDER_TEXT = "Reminder: {text}"
# F46d (bug #219): a reminder to leave for an event Themi already gives a heads-up for.
LEAVING = re.compile(r"\b(?:leave|leaving|head(?:ing)? out|set(?:ting)? off|go(?:ing)? to)\b", re.I)
HEADS_UP_TEXT = (
    "Not set: the heads-up to get ready already comes at {at}, and says when to leave; no "
    "separate reminder set. If they want one as well, add_reminder with also."
)
EVENT_AHEAD = timedelta(days=14)  # F101b: how far off the event a reminder is for may be
REMINDER_USEFUL_FOR = timedelta(hours=2)  # held longer (quiet hours, a pause): dropped
_TAG = re.compile(r"^\((?:low|medium|high|optional[^)]*)\)\s*", re.IGNORECASE)


def _day_end(left: list[Task]) -> tuple[str, list[Button]]:
    ids = [t.id for t in left]
    buttons = [
        Button(f"✓ {t.title}"[:40], "day_end", {"task": t.id, "list": ids})
        for t in left[:DAY_END_BUTTONS]
    ]
    return DAY_END_TEXT.format(items=and_list([t.title for t in left])), buttons


def _day_words(due: date, today: date) -> str:
    days = (today - due).days
    if days == 1:
        return "yesterday"
    return f"{due:%A}" if days < 7 else f"{due.day} {due:%b}"


def _part_of_day(moment: datetime) -> str:
    return "morning" if moment.hour < 12 else "afternoon" if moment.hour < 17 else "evening"


class Reminders:
    def __init__(self, services: Services, board: TaskBoard) -> None:
        self.services = services
        self.board = board
        self.store = services.store
        self.db = services.store.db

    def install(self) -> None:
        self.services.tools.register(set_task_importance)
        self.services.tools.register(add_reminder)
        self.services.outbox.refreshers["task_summary"] = self._as_it_stands
        self.services.button_handlers["day_end"] = self.on_button

    # ----- the end of the day ---------------------------------------------------------------

    async def end_of_day(self) -> int:
        """Scheduler job (every 15 minutes): the end-of-day list, once per person per day."""
        sent = 0
        tz = self._tz()
        now = clock.now().astimezone(tz)
        for member in self.store.list_members():
            if not member.reachable:
                continue
            quiet = self._quiet_starts(member, now)
            if not quiet - DAY_END_BEFORE_QUIET <= now < quiet:
                continue
            today = member_day(member, now, tz)  # F34j: quiet at 12:30 am is still Friday's
            if self.db.one(
                "SELECT 1 FROM day_end_sent WHERE member_id = ? AND day = ?",
                (member.id, today.isoformat()),
            ):
                continue
            self.db.execute(
                "INSERT INTO day_end_sent (member_id, day) VALUES (?, ?)",
                (member.id, today.isoformat()),
            )
            message = self._day_end_message(member, today)
            if message is None:
                continue
            text, buttons = message
            await self.services.outbox.send(
                member,
                text,
                priority=Priority.NORMAL,
                buttons=buttons,
                kind="task_summary",  # not a nudge, so it doesn't wait its turn (idea #11)
                deadline=quiet - timedelta(minutes=15),
                dedupe_key=f"{DAY_END_KEY}{today}",
            )
            sent += 1
        return sent

    def _day_end_message(self, member: Member, today: date) -> tuple[str, list[Button]] | None:
        left = [
            t
            for t in self.board.open_for(member)
            if today in self.board.round_days(t)  # Sunday, for a Saturday-or-Sunday round
            and not self._put_off(t, member)
            and t.importance != "low"
            and not self.board.held(t, member)
        ]
        return _day_end(left) if left else None

    def _as_it_stands(
        self, member: Member, row: dict[str, Any]
    ) -> str | tuple[str, list[Button]] | None:
        """A held end-of-day list, written again as it goes (bug #99: the laundry, done at
        9:05, was in the list written at 7:36 and sent at 9:15). Other lists go as they are."""
        key = row["dedupe_key"] or ""
        if not key.startswith(DAY_END_KEY):
            return str(row["text"])
        return self._day_end_message(member, date.fromisoformat(key.removeprefix(DAY_END_KEY)))

    async def on_button(self, event: InboundEvent) -> None:
        """A tick on the end-of-day list: that one's done, said so, and the list shows the
        rest (bug #107: it asked "Done any of them already?" with no way to say so)."""
        assert event.button is not None
        ticked = await self.board.complete(
            int(event.button.payload["task"]),
            event.member,
            interactive=True,
            tapped=event.button.message_id,
        )
        if event.button.message_id is None:
            return
        left = []
        for task_id in event.button.payload.get("list", []):
            try:
                task = self.board.get(int(task_id))
            except NotFound:
                continue
            if task.status == "open":
                left.append(task)
        if not left:
            done = f"{ticked} {DAY_END_DONE}"
            await self.services.outbox.edit(event.member, event.button.message_id, done)
            return
        text, buttons = _day_end(left)
        await self.services.outbox.edit(
            event.member, event.button.message_id, f"{ticked}\n\n{text}", buttons
        )

    def _quiet_starts(self, member: Member, now: datetime) -> datetime:
        at = member.quiet_start
        start = datetime(now.year, now.month, now.day, at.hour, at.minute, tzinfo=now.tzinfo)
        # Quiet hours that start after midnight belong to tonight, not this morning.
        return start + timedelta(days=1) if member.quiet_start < time(12) else start

    # ----- overdue --------------------------------------------------------------------------

    async def overdue(self) -> int:
        """Scheduler job (hourly): overdue tasks raised again, by importance, more specific
        each time. Returns how many were raised."""
        today = clock.now().astimezone(self._tz()).date()
        raised = 0
        for row in self.db.query(
            "SELECT * FROM tasks WHERE status = 'open' AND due_on IS NOT NULL AND due_on < ? "
            f"AND {self.board.shown()}",  # F26c: a split task's parts are raised, not it
            (today.isoformat(),),
        ):
            task = self.board.get(row["id"])
            if task.due_on is None or self._moves_by_itself(task):
                continue
            if (self.board.round_end(task) or task.due_on) >= self.board.doer_today(task):
                continue  # an either-day round's second day is still on time
            last = row["overdue_reminded_on"]
            if last and (today - date.fromisoformat(last)).days < CADENCE[task.importance]:
                continue
            if self._nudged_today(row, today):
                continue  # a chore's own "overdue after N days" nudge went today
            stage = row["overdue_reminders"] + 1
            people: list[Member | None] = (
                [m for m in self.board.doers(task) if m.reachable]
                if task.shared
                else [self._doer(task)]
            )
            people = [
                p
                for p in people
                if p is None or not (self.board.held(task, p) or self._put_off(task, p))
            ]
            if not people:
                continue  # waiting its turn for the chart (C2d): raised once it comes up
            for person in people:  # F43c (#209): each copy is written for its reader
                lead = self._lead(task, stage, today, person or self._doer(task))
                await self.board.prompt(task, member=person, lead=lead)
            self.board.raised_overdue(task.id, stage, today)
            raised += 1
        return raised

    def _put_off(self, task: Task, member: Member | None = None) -> bool:
        """Put off until a time that hasn't come ("tonight at 9", #18): not raised before.
        With a member, their own put-off of a shared task too (F19c)."""
        return self.board.put_off_until(task, member) is not None

    def _doer(self, task: Task) -> Member | None:
        return self.store.get_member(task.assignee) if task.assignee is not None else None

    @staticmethod
    def _moves_by_itself(task: Task) -> bool:
        """Missed rounds that roll on or move to the next day, and deadline chores, aren't
        overdue: they move. A deadline chore that holds another back stays owed (T2)."""
        if task.due_before_task is not None:
            return not task.holds_target
        return task.repeat is not None and task.missed in ("roll", "next_day")

    def _nudged_today(self, row: dict[str, Any], today: date) -> bool:
        stamp = row["overdue_notified_at"]
        return bool(stamp) and datetime.fromisoformat(stamp).astimezone(self._tz()).date() == today

    def _lead(self, task: Task, stage: int, today: date, reader: Member | None = None) -> str:
        """The nudge's opening for `reader` (whoever gets this copy; the doer by default).
        F43c (bug #209): a shared task's copies differ, so nobody is offered to themselves
        and the lighter moment is the reader's own."""
        assert task.due_on is not None
        lead = f"Overdue: {task.title}, due {_day_words(task.due_on, today)}"
        if stage == 1:
            return lead
        smallest = self._smallest(task)
        lead += f". The smallest version: {smallest}" if smallest else ". Even a few minutes counts"
        if stage == 2:
            return lead
        member = reader or self._doer(task)
        if member is not None:
            lead += f". {self._lighter_moment(member)}"
        others = [
            m.name
            for m in self.store.list_members()
            if m.reachable and m.id != (member.id if member else task.assignee)
        ]
        # TP8: with more than one, nobody's the one it falls to
        other = others[0] if len(others) == 1 else "someone here" if others else ""
        offer = f"I can move it, or ask {other} to take it" if other else "I can move it"
        return f"{lead}. {offer}"

    @staticmethod
    def _smallest(task: Task) -> str | None:
        """The lightest step: a (Low) one if the steps have levels, else the first that
        isn't optional."""
        tops = [step for step, _subs in top_steps(task.steps)]  # F62c: its sub-steps go too
        steps = [s for s in tops if not s.casefold().startswith("(optional")]
        low = [s for s in steps if s.casefold().startswith("(low)")]
        chosen = (low or steps or [None])[0]
        return _TAG.sub("", chosen).rstrip(".") if chosen else None

    def _lighter_moment(self, member: Member) -> str:
        now = clock.now()
        moment = self.services.outbox.receptivity.not_before(member, Priority.LOW, now)
        moment = moment.astimezone(self._tz())
        if moment - now < timedelta(hours=1):
            return "Now looks like a good moment, if that helps"
        today = now.astimezone(self._tz()).date()
        day = (
            "This"
            if moment.date() == today
            else "Tomorrow"
            if moment.date() == today + timedelta(days=1)
            else f"{moment:%A}"
        )
        return f"{day} {_part_of_day(moment)} looks lighter, if that helps"

    def _tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")


@tool(
    "set_task_importance",
    "How much a task matters, when someone says so ('the cat's meds really matter', 'the "
    "transfer can slide'): high, normal or low. Once overdue, high ones come up every day, "
    "normal every other day, low weekly; low ones stay off the end-of-day list.",
    {
        "task_id": {"type": "integer"},
        "importance": {"type": "string", "enum": list(IMPORTANCE)},
    },
)
async def set_task_importance(ctx: ToolContext, args: dict[str, Any]) -> str:
    board = ctx.services.maybe(keys.taskboard)
    assert board is not None
    try:
        task = board.get(args["task_id"])
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    if not board.can_edit(task, ctx.member):
        raise ToolFailed("That task isn't theirs to change.")
    board.set_importance(task.id, args["importance"])
    log.info("Task %s importance: %s", task.id, args["importance"])
    if args["importance"] == "high":  # CV3, bug #313: the reply says it, unless it names it

        def line(task_id: int = task.id) -> str:  # at the turn's end: a reschedule comes after
            now = board.get(task_id)
            due = f"due {board.when_words(now)}" if now.due_on else "no date"
            return f"Made it urgent: {now.title} ({due})."

        ctx.made.append((task.title, line))
    return f"Task {task.id} ({task.title}) is now {args['importance']} importance."


# EV1: a reminder is for a time they gave; with a day alone, or nothing, it's a task.
TIME_SAID = re.compile(
    r"\d|\b(?:morning|noon|midday|afternoon|evening|tonight|night|midnight|bed ?time|hours?|"
    r"minutes?|mins?|later|soon|sunrise|sunset|breakfast|lunch(?:time)?|dinner(?:time)?|"
    r"before|after|when|while|during|at (?:one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve))\b",
    re.IGNORECASE,
)


@tool(
    "add_reminder",
    "A message at a time they ask for, about something that isn't a task to tick off: extra "
    "reminders before an event ('remind me at 2 and 3 about tutoring': one call each), or "
    "'remind me at 5 that the plumber's coming'. No Done or Later, and nothing goes on their "
    "list. Also a small thing of their own at a time they give, where a nudge is all they "
    "want ('remind me to drink green tea on Friday afternoon', 'remind me to stretch at 3'). "
    "A job to get done or keep track of, or one with no time ('remind me to call the vet', "
    "'remind me to pay the water bill'), is create_task. date: YYYY-MM-DD, read from the "
    "whole conversation (an event's reminders are on its day); time: HH:MM, 24-hour "
    "(morning 09:00, afternoon 14:00, evening 18:00 when they give no hour); text: short, "
    "in their words, with the event's time if it has one ('Tutoring at 4 pm'). A reminder to "
    "leave for an event isn't needed: drive_time's heads-up says when; also: true only when "
    "they asked for one as well. at_event: when it's for during or at an event of theirs "
    "('tomorrow at the clinic, remind me to ask about X and Y'): its words, with time '' for "
    "its start and date '' for the next one; one reminder with everything in it.",
    {
        "text": {"type": "string"},
        "date": {"type": "string"},
        "time": {"type": "string"},
        "also": {"type": "boolean", "default": False},
        "at_event": {"type": "string", "default": ""},  # F101b
    },
)
async def add_reminder(ctx: ToolContext, args: dict[str, Any]) -> str:
    family = ctx.services.store.get_family()
    tz = ZoneInfo(family.timezone if family else "UTC")
    said_day, said_time = str(args["date"]).strip(), str(args["time"]).strip()
    event = " ".join(str(args.get("at_event") or "").split())
    asked = f"{ctx.previous_text}\n{ctx.said_before}\n{ctx.request_text}"
    if not event and ctx.request_text and not TIME_SAID.search(asked):  # EV1
        raise ToolFailed(
            "Not set: they gave no time, so it's a task: create_task, due that day if they "
            "named one."
        )
    try:
        day = (
            day_arg(said_day, clock.now().astimezone(tz).date()) if said_day or not event else None
        )
        if event and not (day and said_time):  # F101b: the event's own day and start
            begins = _event_start(ctx, event, day, tz)
            day, said_time = begins.date(), said_time or f"{begins:%H:%M}"
        assert day is not None
        at = time.fromisoformat(said_time)
    except ValueError as exc:
        raise ToolFailed("Not set: dates look like 2026-11-03, and times like 14:30.") from exc
    text = " ".join(str(args["text"]).split())
    if not text:
        raise ToolFailed("Not set: say what the reminder is about.")
    moment = datetime(day.year, day.month, day.day, at.hour, at.minute, tzinfo=tz)
    when = f"{moment:%a %d %b}, {clock_words(moment)}"
    if moment <= clock.now():
        raise ToolFailed(f"Not set: {when} has passed. Ask when they'd like it instead.")
    contacts = ctx.services.maybe(keys.contacts)
    if contacts is not None:  # F66g: "remind me to text Julie" names her number
        number = await number_for(contacts, ctx.member, text)
        if number and number not in text:
            text = f"{text} ({number})"
    travel = ctx.services.maybe(keys.travel)
    if travel is not None and not args.get("also") and LEAVING.search(text):
        heads_up = await travel.heads_up_at(ctx.member, text, day)
        if heads_up is not None:  # replies 497, 501: 6 pm, after the 5:55 leave time
            return HEADS_UP_TEXT.format(at=clock_words(heads_up.astimezone(tz)))
    await ctx.services.outbox.send(
        ctx.member,
        REMINDER_TEXT.format(text=text),
        priority=Priority.NORMAL,
        kind="reminder",
        not_before=moment,
        deadline=moment,  # on time, past the day's limit and pacing; never in quiet hours
        expires=moment + REMINDER_USEFUL_FOR,
        dedupe_key=f"reminder-{to_utc_iso(moment)}-{text.casefold()}",
    )
    log.info("Reminder for member %s at %s", ctx.member.id, to_utc_iso(moment))
    ctx.confirmed.append((text, f'Reminder set for {when}: "{text}".'))  # F81d
    return (
        f'Reminder set for {when}: "{text}". It\'s a message then, not a task: nothing to '
        "tick off. Tell them the day and time."
    )


def _event_start(ctx: ToolContext, words: str, day: date | None, tz: ZoneInfo) -> datetime:
    """F101b (bug #343): when their own event with these words starts, on `day` or next."""
    now = clock.now()
    begin = datetime(day.year, day.month, day.day, tzinfo=tz) if day else now
    end = begin + (timedelta(days=1) if day else EVENT_AHEAD)
    reader = ctx.services.maybe(keys.calendars)
    found = [
        e.starts_at.astimezone(tz)
        for e in (reader.entries(ctx.member, begin, end) if reader is not None else [])
        if not e.all_day and e.starts_at > now and title_matches(words, e.title)
    ]
    if not found:
        when = f"on {day:%a %d %b}" if day else "in the next two weeks"
        raise ToolFailed(
            f'Not set: no event of theirs {when} still to start matches "{words}". Ask what '
            "time they'd like it, and send that with at_event ''."
        )
    return min(found)


class RemindersModule(Module):
    """Reminders: a day's end and overdue tasks."""

    name = "reminders"
    message_kinds = (
        MessageKind("reminder", "capacity_half", timing="at_once"),
        TASK_SUMMARY_MESSAGE,
    )
    title = "Reminders"
    group = TASKS
    icon = icons.BELL
    summary = "Reminders at the end of the day and for overdue tasks."
    outside = STAYS_HOME
    sample = (
        Said("remind me at 7 to call Grandma", me=True),
        Said('Reminder set for 7 pm today: "call Grandma".'),
        Said("Reminder: call Grandma"),
    )
    tool_groups = (groups.SCHEDULES,)
    requires = ("tasks",)

    def install(self, ctx: ModuleContext) -> None:
        reminders = ctx.provide(Reminders(ctx.services, ctx.get(TaskBoard)))
        reminders.install()
        ctx.periodic("tasks.day_end", timedelta(minutes=15), reminders.end_of_day)
        ctx.periodic("tasks.overdue", timedelta(hours=1), reminders.overdue)
