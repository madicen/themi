"""Household tasks: created in conversation, matched to whoever has room, nudged gently.

A new task is assigned by the matcher and announced to its assignee as a
two-option message ("done already, or later?") that waits for their good
window, or goes by the due date's morning at the latest. "Later" snoozes it
for a few hours, after which it's offered again. The model gets the reason
for the assignment in words, so it can say who's taking what and why.

Every change (created, rescheduled, done, cancelled) goes to
`change_listeners`; the family calendar follows tasks that way.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from themi import clock, region
from themi.accounts import Member, NotFound, PermissionDenied
from themi.accounts.at_home import at_home
from themi.accounts.together import Together, sentence, together
from themi.autonomy import ExecutionContext
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import TASK_MESSAGE, TASK_SUMMARY_MESSAGE
from themi.channels.outbox import Outbox, Priority
from themi.core import groups, keys, naming
from themi.core.capabilities import PICTURES
from themi.core.partner import EVERYONE, people_in, who_is
from themi.core.prompts import OpenItem
from themi.core.services import Services
from themi.core.tools import Done as DoneLine
from themi.core.tools import ToolContext, ToolDeclined, ToolFailed, tool
from themi.core.which_task import ALL_OF_THEM, Said, answers
from themi.core.wording import near_twin, title_matches, words_in_common
from themi.energy import EnergyModel
from themi.energy.matching import Assignment, Matcher, not_set_aside
from themi.energy.model import DONE_OVERDUE, DONE_PER_EFFORT, THINGS_DONE
from themi.localtime import household_day, member_day, to_local, to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, icons
from themi.modules import Said as SampleLine
from themi.modules.groups import TASKS
from themi.modules.prompt import PromptFragment
from themi.standard import praise
from themi.standard.praise import TasksPreferences
from themi.standard.progression import Progression, amount_said, parse_plan
from themi.standard.progression import read_back as plan_read_back
from themi.standard.repeat import (
    Repeat,
    next_occurrences,
    parse,
    previous_occurrence,
    read_back,
    round_end,
)
from themi.standard.sun import sunset
from themi.storage.digest import digest

log = logging.getLogger(__name__)

# Rx1 (Erin's idea #48): a medicine task. Its nudge offers [Not sure], which never makes it
# done, and Themi never advises on doses.
MEDICINE = re.compile(
    r"\b(?:pills?|meds|medicines?|medications?|wegovy|ozempic|insulin|inhalers?|tablets?|"
    r"capsules?|prescriptions?|doses?|tabs?)\b",
    re.IGNORECASE,
)
MEDICINE_ASK = "Taken already, or later?"
NOT_SURE_TEXT = (
    "Not sure is okay. The safe way is no second dose until it's checked (a pill box, the "
    "pen, the pharmacy's record), or until the doctor or pharmacist says. It stays open here."
)
UNSURE = re.compile(
    r"\b(?:not sure|unsure|don'?t (?:remember|recall|know)|can'?t (?:remember|recall)|"
    r"no idea|forgot (?:if|whether)|maybe|might have|think i (?:took|did|had))\b",
    re.IGNORECASE,
)
# "Didn't I just clean the bird cage?" asks; it doesn't say it's done (#92).
# A leading "did" asks only with someone after it: "Did I clean it" asks, "did my 5k" says
# it's done (P8a's Notes).
QUESTION = re.compile(
    r"\?\s*$|^\s*when\b|^\s*(?:did|didn[\u2019']?t|have|haven[\u2019']?t|has|hasn[\u2019']?t|"
    r"was|wasn[\u2019']?t)\s+(?:i|you|we|he|she|they|it|someone|anyone|somebody|anybody)\b",
    re.IGNORECASE,
)
SAYS_DONE = re.compile(  # ...unless it says so too ("done, what's next?", "can you mark it")
    r"^\s*(?:done|all done|did it|i did|finished|yes|yep|yeah)\b|"
    r"\b(?:mark|tick|check (?:it |that )?off|cross (?:it |that )?off|log|note)\b",
    re.IGNORECASE,
)
# EV3: "we don't need to return the books, they renewed them" takes it off, with no "Good job."
NOT_NEEDED = re.compile(
    r"\b(?:don['\u2019]?t|doesn['\u2019]?t|no longer) need\b|\bno need to\b"
    r"|\bnot needed (?:any ?more|after all)\b",
    re.IGNORECASE,
)
DID_ANYWAY = re.compile(
    r"\balready\b|\b(?:i|we) did\b|\bdid (?:it|that)\b|\b(?:i|we)['\u2019]ve\b", re.IGNORECASE
)
# "no" to "Walk dog... Done already?" marked eight other tasks done (#97).
NOT_DONE = frozenset(
    {"no", "n", "nope", "nah", "not yet", "not done", "not today", "no not yet", "nope not yet"}
)
_RELATIVE_DAY = re.compile(
    r"\b(?:today|tonight|yesterday|tomorrow|this (?:morning|afternoon|evening))\b",
    re.IGNORECASE,
)


def is_medicine(title: str) -> bool:
    """A medicine, from the title's words ("Take Wegovy", "Mimi pill - 1 tab")."""
    return bool(MEDICINE.search(title))


SNOOZE_FOR = timedelta(hours=4)
# F114c: a pause this long has no real end (burnout mode's is ten years off), so a nudge it holds
# is worded for the day it's about, not for the pause's end.
NO_END = timedelta(days=365)


class Keep:
    """An argument left as it is (a time that isn't changing)."""


KEEP = Keep()
# One task nudge at a time (idea #11): the next waits while one is unanswered, this long.
ONE_AT_A_TIME_FOR = timedelta(hours=2)
# A task someone just added for themselves in chat isn't asked about straight away.
FIRST_NUDGE_AFTER = timedelta(hours=4)
TASK_KINDS = ["text", "call", "physical", "errand"]
# Every nudge opens with a label: when it's due, "To do" without a date, or "Check-in"
# (Erin's rules 6-8, bug #9). Titles are often commands ("Call the vet"), so they never
# open a sentence; the label comes first.
NUDGE_LEAD = "{label}: {title}{who}{whenever}"
WHENEVER = ", whenever it suits"  # gentle phrasing only (idea #12)
# When someone else added it, the nudge says who, so it doesn't arrive out of nowhere.
ADDED_BY = " ({who} added this for you)"
# Repeating chores (F6b).
OVERDUE_TEXT = "Overdue: {title} (last done {ago})"
SHARED_OVERDUE_TEXT = "Overdue for {all_of_you}: {title} (last done {ago})"
NEXT_ROUND_TEXT = " Next round: {when}."
STEP_UP_CATEGORY = "chore_step_up"
STEP_UP_EXECUTOR = "tasks.step_up"
MISSED = ("roll", "catch_up", "next_day")  # what happens to a round that passes undone
IMPORTANCE = ("low", "normal", "high")  # how often an overdue task is raised (C2c)
URGENT_WORDS = re.compile(r"\b(?:urgent|urgently|asap|right away|straight away)\b")
BOTH_WORDS = ("both", "either", "either of us", "one of us", "both of us")
OTHER_WORDS = ("someone else", "somebody else", "the other one", "not me")
STEP_UP_AFTER = 6  # on-time runs in a row before offering to go more often
DONE_TEXT = "Marked done: {title}. Thank you."
SETTLE_WITHIN = timedelta(hours=36)  # sent nudges that stop asking once it's done elsewhere
LAST_ROUND_TEXT = " That was the last one."
YESTERDAY_TEXT = " Counted for yesterday, {day}."  # F22c: "I ran yesterday"
DONE_YESTERDAY = re.compile(r"\byesterday\b|\blast night\b", re.IGNORECASE)
MORNING_LIST_TEXT = "This morning:\n{items}\nTap any that are done; the rest can wait."
MORNING_LIST_DONE = "This morning's list: all done."
MORNING_LIST_WITHIN = timedelta(minutes=45)  # after quiet hours end: the morning list
MORNING_LIST_BUTTONS = 6
TOO_MUCH = "Too much today"
LATER_TEXT = "No rush on that one ({title}). It'll come back around in a few hours."
UNTIL_TEXT = "No rush on that one ({title}). It waits until {when}."
# F19c: a shared task put off by one of them, for them alone.
YOURS_UNTIL_TEXT = "No rush on that one ({title}). It waits for you until {when}."
YOURS_LATER_TEXT = "No rush on that one ({title}). It'll come back to you in a few hours."
STILL_ON_TEXT = " It's still on {whose} list."
BOTH_MOVED_TEXT = " That's for {all_of_you}."
SETTLED_TEXT = "That one's already settled."
CANCELLED_TEXT = "Taken off the list: {title}."
RESCHEDULED_TEXT = "{title} is now due {due}."
SKIPPED_TEXT = '"{title}" moved to {when}.'
# F34cb: an amount they said that isn't this week's plan is a question, not a change.
WEEK_AMOUNT_TEXT = "This week's plan says {planned}. Keep {said} this week, or keep the plan?"
WEEK_AMOUNT_SET = "{said} this week. Next week goes back to the plan."
WEEK_AMOUNT_KEPT = "Keeping the plan: {planned} this week."
UNSCHEDULED_TEXT = "{title} no longer has a date."


@dataclass(frozen=True)
class Done:
    """A task, or a round of one, done at a moment (by someone, for a repeating one)."""

    task: Task
    at: datetime
    by: int | None


@dataclass(frozen=True)
class Task:
    id: int
    title: str
    kind: str
    effort: int
    assignee: int | None
    default_owner: int | None
    assign_reason: str
    status: str
    due_on: date | None
    created_by: int | None = None
    steps: tuple[str, ...] = ()  # in the person's words; tags like "(Optional/Bonus)" included
    steps_done: frozenset[int] = frozenset()  # WS3: those ticked on the website, by place
    # A repeating chore's schedule (F6b); None when it doesn't repeat.
    times_per_week: float | None = None
    minimum_days: float | None = None  # overdue after this many days
    escalate_days: float | None = None  # escalated after this many days
    escalate_to: str | None = None  # "owner" or "both"
    shared: bool = False  # escalated to both: on everyone's list, anyone can do it
    # Anchored schedules (F7): fixed dates. Floating ones stay in times_per_week.
    repeat: Repeat | None = None
    missed: str = "roll"  # a missed anchored round: "roll" on, "catch_up", or "next_day"
    due_before_task: int | None = None  # due the day before that chore's round
    check_in: bool = False  # "did you...?": the nudge is labelled "Check-in:"
    either: bool = False  # a chore anyone can do, every round (on everyone's list)
    # HH6: `shared` and `either` are among these people only; else among everyone
    for_some: bool = False
    people: frozenset[int] = frozenset()
    importance: str = "normal"  # low, normal or high: how often an overdue one is raised (C2c)
    due_time: time | None = None  # a time of day on the due date ("today around 2")
    from_time: time | None = None  # a window's start ("between 2 and 3"): the nudge comes then
    progression: Progression | None = None  # an amount that steps up weekly (F9c)
    # CR21a: Themi's own (the email audit), or passing (the washer's): never on a shared
    # display's lists
    off_displays: bool = False
    medicine: bool = False  # Rx1: "not sure" never makes it done
    # T2: this deadline chore holds its `due_before_task` back until it's done for that
    # round; `hold_once` for "next time" (it ends after one).
    holds_target: bool = False
    hold_once: bool = False
    round_until: date | None = None  # a round that came up late runs until this day (T2)

    @property
    def repeats(self) -> bool:
        return bool(self.times_per_week or self.repeat or self.due_before_task)

    @property
    def together(self) -> bool:
        """On more than one list: everyone's, or its people's."""
        return self.shared or self.either

    def is_for(self, member_id: int) -> bool:
        """Whether it's on this one's list: theirs, or shared with them."""
        if self.together:
            return not self.for_some or member_id in self.people
        return self.assignee == member_id


@dataclass(frozen=True)
class Run:
    done_by: int | None
    done_at: datetime
    due_on: date | None
    on_time: bool
    missed: bool = False  # a round that passed without anyone doing it


# "created", "rescheduled", "done", "cancelled", "reassigned", "reopened" or "moved"
TaskChange = str
# (task as it is now, what changed, whether whoever caused it is in the conversation)
TaskListener = Callable[[Task, TaskChange, bool], Awaitable[None]]
DoneHook = Callable[[Task, Member, bool], Awaitable[None]]
# Sends a task's nudge its own way (task, member, not_before, deadline); True if it did.
OwnNudge = Callable[[Task, Member, datetime | None, datetime | None], Awaitable[bool]]
# Extra text to send with a task's nudge (a call script, say), or None.
TaskDetails = Callable[[Task], str | None]


def _ends_on(task: Task, due: date, day: date) -> bool:
    """F65m: whether the round due `due` ended on `day` (an either-day one the day after)."""
    return (round_end(task.repeat, due) if task.repeat is not None else due) == day


def _task_from_row(row: dict[str, Any]) -> Task:
    return Task(
        id=row["id"],
        title=row["title"],
        kind=row["kind"],
        effort=row["effort"],
        assignee=row["assignee"],
        default_owner=row["default_owner"],
        assign_reason=row["assign_reason"],
        status=row["status"],
        due_on=date.fromisoformat(row["due_on"]) if row["due_on"] else None,
        created_by=row["created_by"],
        steps=tuple(json.loads(row["steps"])),
        steps_done=frozenset(json.loads(row["steps_done"] or "[]")),
        times_per_week=row["times_per_week"],
        minimum_days=row["minimum_days"],
        escalate_days=row["escalate_days"],
        escalate_to=row["escalate_to"],
        shared=bool(row["shared"]),
        repeat=Repeat.from_json(json.loads(row["repeat"])) if row["repeat"] else None,
        missed="next_day" if row["missed_next_day"] else row["missed"],
        due_before_task=row["due_before_task"],
        check_in=bool(row["check_in"]),
        either=bool(row["either"]),
        importance=row["importance"],
        due_time=time.fromisoformat(row["due_time"]) if row["due_time"] else None,
        from_time=time.fromisoformat(row["from_time"]) if row["from_time"] else None,
        progression=(
            Progression.from_json(json.loads(row["progression"])) if row["progression"] else None
        ),
        off_displays=bool(row["off_displays"]),
        medicine=bool(row["medicine"]),
        holds_target=bool(row["holds_target"]),
        hold_once=bool(row["hold_once"]),
        round_until=date.fromisoformat(row["round_until"]) if row["round_until"] else None,
    )


MAX_STEPS = 30
MAX_STEP_LENGTH = 200


MAX_STEP_DEPTH = 2  # F62c: a step, its sub-steps, and theirs
STEP_DASHES = re.compile(r"^\s*(?:(-+|\u2013+|\u2014+)|•)\s*")


def step_depth(step: str) -> tuple[int, str]:
    """F62c: "-- wipe the mirror" -> (1, "wipe the mirror"). One dash or a bullet is a step
    as it is; each dash past the first goes one level under the step before."""
    found = STEP_DASHES.match(step)
    if found is None:
        return 0, step
    dashes = len(found.group(1) or "-")
    return min(dashes - 1, MAX_STEP_DEPTH), step[found.end() :]


def with_depth(depth: int, text: str) -> str:
    """How a step is kept: "-- " before a sub-step, "--- " before its own sub-steps."""
    return f"{'-' * (depth + 1)} {text}" if depth else text


def top_steps(steps: Sequence[str]) -> list[tuple[str, list[str]]]:
    """F62c: each top-level step with its sub-steps, one level up (as their own steps)."""
    found: list[tuple[str, list[str]]] = []
    for step in steps:
        depth, text = step_depth(step)
        if depth and found:
            found[-1][1].append(with_depth(depth - 1, text))
        else:
            found.append((text, []))
    return found


def clean_steps(steps: Sequence[str]) -> list[str]:
    """Steps as given, trimmed, blanks dropped. The wording is the person's: never rewritten.
    F62c: a sub-step keeps its dashes, at most one level under the step before it."""
    cleaned = []
    for raw in steps:
        depth, text = step_depth(" ".join(str(raw).split()))
        text = text.strip()
        if not text:
            continue
        before = step_depth(cleaned[-1])[0] if cleaned else -1
        cleaned.append(with_depth(min(depth, before + 1), text))
    if len(cleaned) > MAX_STEPS:
        raise ValueError(f"a task can have at most {MAX_STEPS} steps")
    if any(len(s) > MAX_STEP_LENGTH for s in cleaned):
        raise ValueError(f"each step can be at most {MAX_STEP_LENGTH} characters")
    return cleaned


def nudges_for(task_id: int) -> str:
    """What a task's messages are about, to the outbox ("task-12-")."""
    return f"task-{task_id}-"


def nudged_task(row: dict[str, Any]) -> int | None:
    """The task a message is a nudge for, from its dedupe key ("task-12-ab12cd34")."""
    parts = str(row.get("dedupe_key") or "").split("-")
    return int(parts[1]) if len(parts) > 2 and parts[0] == "task" and parts[1].isdigit() else None


# HH6: whether a task `t` that's shared is shared with one member (one `?`)
AMONG = (
    "(t.for_some = 0 OR EXISTS (SELECT 1 FROM task_people p "
    "WHERE p.task_id = t.id AND p.member_id = ?))"
)
SHARED_WITH = f"(t.shared = 1 AND {AMONG})"


class TaskBoard:
    def __init__(self, services: Services, matcher: Matcher) -> None:
        self.services = services
        self.matcher = matcher
        self.store = services.store
        self.db = services.store.db
        matcher.keeps_out = lambda member: not self.shares_chores(member)  # HH8
        self.change_listeners: list[TaskListener] = []
        # Tasks set aside while others stand in for them (F26c's split tasks), as subqueries
        # of task ids a module adds; every query of open tasks someone could be asked about
        # leaves them out (`shown`). Shared with the matcher, which counts the load.
        self.set_aside: list[str] = matcher.set_aside
        self.details: list[TaskDetails] = [self._clears_the_way]  # after _steps_for's steps
        self.own_nudges: list[OwnNudge] = []
        # BO7: a module's word on someone who's resting or coming back: whether a chore's round
        # that passes undone leaves no trace, when its clocks start afresh, and whether a task
        # is kept back from what its person is shown for now.
        self.let_go: list[Callable[[Task], bool]] = []
        self.fresh_from: list[Callable[[Task], datetime | None]] = []
        self.kept_back: list[Callable[[Task, Member], bool]] = []
        # Tasks handed on for a while (F22d's burnout mode): their nudge says why, so
        # "Erin added this for you" would be wrong.
        self.handed_on: list[Callable[[Task], bool]] = []
        # CR21b: where a task shows on a mirror, for the model ("Shows on the chore chart
        # on Sunday 1 Nov."), so it answers with the day rather than guessing.
        self.display_notes: list[Callable[[Task], str | None]] = []
        # F44d: checks on a new title before update_task saves anything; each raises
        # ToolFailed to refuse (a part renamed to its parent's title).
        self.rename_checks: list[Callable[[Task, str], None]] = []
        # F43b: a mirror's icon for a task, when a mirror keeps one (a chore chart's). Pictures
        # show its emoji (`themi.drawing.emoji.item_emoji`).
        self.icon_sources: list[Callable[[Task], str | None]] = []
        # Chores waiting their turn for someone's chart (C2d): no nudges to them meanwhile.
        self.holds: list[Callable[[Task, Member], bool]] = [self._waits]
        # Called each time a task is done (a repeating one, each round): (task, by whom,
        # whether they're in the conversation). F17b's follow-ups.
        self.done_hooks: list[DoneHook] = []
        # EM3: tasks being completed without credit (a device saw it done), for done hooks
        # that record effort: they skip these.
        self.uncredited: set[int] = set()
        # More buttons on a task's nudge, after Done and Later (BD1a's [Body double]).
        self.nudge_buttons: list[Callable[[Task], list[Button]]] = []
        self._pending_prompts: list[int] = []

    @property
    def outbox(self) -> Outbox:
        return self.services.outbox

    def install(self) -> None:
        s = self.services
        s.provide(keys.taskboard, self)
        s.tools.register(create_task)
        s.tools.register(complete_task)
        s.tools.register(set_task_medicine)
        s.tools.register(cancel_task)
        s.tools.register(reschedule_task)
        s.tools.register(snooze_task)
        s.tools.register(skip_round)
        s.tools.register(update_task)
        s.tools.register(set_task_schedule)
        s.tools.register(set_task_plan)
        s.button_handlers["task"] = self.on_button
        s.open_item_sources.append(self.open_items)
        s.autonomy.executors.register(STEP_UP_EXECUTOR)(self._step_up)
        self.outbox.gates["task"] = self._one_at_a_time
        self.outbox.orders["task"] = self._nudge_order
        self.outbox.bundlers["task"] = self._morning_list
        praise.install(self.outbox)

    def _one_at_a_time(self, member: Member, when: datetime) -> datetime | None:
        """While a task nudge sent to this person is unanswered (still open, not put off),
        the next waits, for up to two hours (idea #11)."""
        since = when - ONE_AT_A_TIME_FOR
        recent = {
            row["id"]: row["sent_at"]
            for row in self.outbox.find(member_id=member.id, status="sent", sent_since=since)
            if row["sent_at"] > to_utc_iso(since)
        }
        marks = ", ".join("?" * len(recent))
        unanswered = self.db.query(
            f"SELECT prompt_outbox_id FROM tasks WHERE status = 'open' "
            f"AND prompt_outbox_id IN ({marks})",
            tuple(recent),
        )
        if not unanswered:
            return None
        last = max(recent[row["prompt_outbox_id"]] for row in unanswered)
        return datetime.fromisoformat(last) + ONE_AT_A_TIME_FOR

    def _nudge_order(self, row: dict[str, Any]) -> tuple[Any, ...]:
        """Which waiting task nudge goes first (T1, Erin's idea #44)."""
        from themi.standard import priority

        task_id = str(row.get("dedupe_key") or "").split("-")
        if len(task_id) < 2 or not task_id[1].isdigit():
            return (9,)
        found = self.db.one(
            "SELECT t.created_at, (SELECT MAX(done_at) FROM task_runs WHERE task_id = t.id) "
            "AS last_done FROM tasks t WHERE t.id = ?",
            (int(task_id[1]),),
        )
        if found is None:
            return (9,)
        since = datetime.fromisoformat(found["last_done"] or found["created_at"])
        return priority.rank(self.get(int(task_id[1])), self.today(), since, clock.now())

    # ----- reading ------------------------------------------------------------

    def held(self, task: Task, member: Member) -> bool:
        """Waiting its turn for this person's chore chart, so not raised with them."""
        return any(hold(task, member) for hold in self.holds)

    def get(self, task_id: int) -> Task:
        row = self.db.one("SELECT * FROM tasks WHERE id = ?", (task_id,))
        if row is None:
            raise NotFound(f"no task with id {task_id}")
        return self._task(row)

    def shown(self, column: str = "id") -> str:
        """SQL for "AND ..." in a query of open tasks: leaves out the ones set aside."""
        return not_set_aside(self.set_aside, column)

    def icon_of(self, task: Task) -> str:
        """A mirror's icon for this task, or "" (F43b)."""
        return next((icon for source in self.icon_sources if (icon := source(task))), "")

    def mark(self) -> str:
        """F103e: changes whenever a task the family would see does: an open one's words, day,
        time or person, or one done or closed (one short digest)."""
        rows = [
            self.db.query(
                "SELECT id, title, assignee, shared, either, for_some, status, due_on, due_time, "
                "from_time, snoozed_until, repeat, importance, off_displays FROM tasks "
                "WHERE status IN ('open', 'snoozed') ORDER BY id"
            ),
            self.db.query(
                "SELECT status, COUNT(*) AS n, MAX(completed_at) AS last FROM tasks "
                "WHERE status NOT IN ('open', 'snoozed') GROUP BY status ORDER BY status"
            ),
            self.db.query("SELECT task_id, member_id FROM task_people ORDER BY 1, 2"),
        ]
        return digest(rows)

    def open_for(self, member: Member) -> list[Task]:
        rows = self.db.query(  # shared (escalated to both) chores come first, for everyone
            f"SELECT * FROM tasks t WHERE ((assignee = ? AND shared = 0) OR {SHARED_WITH}) "
            f"AND status IN ('open', 'snoozed') AND {self.shown()} "
            "ORDER BY shared DESC, due_on IS NULL, due_on, id",
            (member.id, member.id),
        )
        return [self._task(r) for r in rows]

    def done_lately(
        self, member: Member, within: timedelta = timedelta(hours=24), limit: int = 8
    ) -> list[tuple[Task, datetime]]:
        """F76c (bug #319): their tasks (and either's or shared ones) done lately, newest
        first: a one-off by when it was closed, a repeating one by its last round."""
        since = to_utc_iso(clock.now() - within)
        both = "((t.shared = 1 OR t.either = 1) AND " + AMONG + ")"
        whose = f"(((t.shared = 0 AND t.either = 0) AND t.assignee = ?) OR {both})"
        rows = self.db.query(
            "SELECT * FROM ("
            "SELECT t.*, t.completed_at AS done_when FROM tasks t WHERE t.status = 'done' "
            f"AND t.completed_at >= ? AND {whose} "
            "UNION ALL "
            "SELECT t.*, r.done_at AS done_when FROM task_runs r JOIN tasks t ON t.id = r.task_id "
            f"WHERE t.status != 'done' AND r.done_at >= ? AND {whose} AND IFNULL(r.missed, 0) = 0"
            ") ORDER BY done_when DESC, id DESC LIMIT ?",
            (since, member.id, member.id, since, member.id, member.id, limit),
        )
        return [(self._task(r), datetime.fromisoformat(r["done_when"])) for r in rows]

    def runs(self, task_id: int) -> list[Run]:
        rows = self.db.query(
            "SELECT * FROM task_runs WHERE task_id = ? ORDER BY done_at, id", (task_id,)
        )
        return [
            Run(
                r["done_by"],
                datetime.fromisoformat(r["done_at"]),
                date.fromisoformat(r["due_on"]) if r["due_on"] else None,
                bool(r["on_time"]),
                bool(r["missed"]),
            )
            for r in rows
        ]

    def done_between(self, member: Member, start: datetime, end: datetime) -> list[Done]:
        """What was done in [start, end) on this person's list, soonest first: one-off
        tasks, and each round of a repeating one (bug #105: "what happened yesterday?")."""
        span = (to_utc_iso(start), to_utc_iso(end))
        theirs = f"((t.shared = 0 AND t.assignee = ?) OR {SHARED_WITH})"
        rows = self.db.query(
            f"SELECT t.*, r.done_at AS at, r.done_by AS by FROM task_runs r "
            "JOIN tasks t ON t.id = r.task_id WHERE r.missed = 0 AND r.done_at >= ? "
            f"AND r.done_at < ? AND (r.done_by = ? OR {theirs}) "
            "UNION ALL SELECT t.*, t.completed_at AS at, NULL AS by FROM tasks t "
            "WHERE t.status = 'done' AND t.completed_at >= ? AND t.completed_at < ? "
            f"AND {theirs} "
            "AND NOT EXISTS (SELECT 1 FROM task_runs r WHERE r.task_id = t.id) ORDER BY at",
            (*span, member.id, member.id, member.id, *span, member.id, member.id),
        )
        return [Done(self._task(r), datetime.fromisoformat(r["at"]), r["by"]) for r in rows]

    def added_by(self, member: Member) -> list[Task]:
        """Open tasks this member added, whoever is doing them."""
        rows = self.db.query(
            "SELECT * FROM tasks WHERE created_by = ? AND status IN ('open', 'snoozed') "
            f"AND {self.shown()} ORDER BY due_on IS NULL, due_on, id",
            (member.id,),
        )
        return [self._task(r) for r in rows]

    def open_items(self, member: Member) -> list[OpenItem]:
        from themi.standard import priority

        items, today = [], self.today()
        for t in self.open_for(member):
            due = f", due {_day_words(t.due_on, today)}" if t.due_on else ""  # weekday (#64)
            if t.either:
                whose = self.together(t).any_of_you
            elif t.shared:
                whose = f"shared, overdue: {self.together(t).any_of_you}"
            else:
                whose = "theirs"
            steps = f" Steps: {'; '.join(t.steps)}" if t.steps else ""
            if any(_step_level(step) for step in t.steps):
                level = self.services.energy.suggested_level(member)
                if level is not None:
                    steps += (
                        f" Suggested today: the {_LEVEL_WORD[level]} ({level.title()}) version."
                    )
            schedule = f" {self.summary(t)}." if t.repeats else ""
            if t.repeats and (last := self._last_done(t)) is not None:
                # Bug #64: without it, the model guessed a run "was missed".
                schedule += f" Last done {last.astimezone(self.tz()):%a %d %b}."
            if t.progression is not None:
                week = t.progression.words_on(self.today())
                schedule += f" Plan: {plan_read_back(t.progression)}" + (
                    f"; {week}." if week else "."
                )
            if waits := self.waiting_on(t):  # T2
                schedule += (
                    f" Waits until {' and '.join(h.title for h in waits)} is done first; "
                    "not raised with them before then."
                )
            shown = "".join(f" {note}" for source in self.display_notes if (note := source(t)))
            matters = priority.words(t, today)  # T1: in words, never a score
            matters = f", {matters}" if matters else ""
            if t.medicine:
                matters += ", medicine"
            items.append(
                OpenItem(f"Task {t.id} ({whose}{due}{matters}): {t.title}.{schedule}{shown}{steps}")
            )
        lately = self.done_lately(member)
        if lately:  # F76c (bug #319): what's done, so "did you mark it?" has an answer
            done = "; ".join(
                f"Task {t.id}: {t.title}, done {when.astimezone(self.tz()):%a %H:%M}"
                for t, when in lately
            )
            items.append(OpenItem(f"Done lately (not open, nothing to do): {done}."))
        return items

    # ----- changing -----------------------------------------------------------

    async def create(
        self,
        requester: Member,
        title: str,
        kind: str,
        effort: int,
        due_on: date | None = None,
        *,
        interactive: bool = False,
        nudge: bool = True,
        assignee: Member | None = None,
        steps: Sequence[str] = (),
        check_in: bool = False,
        due_time: time | None = None,
        from_time: time | None = None,
        importance: str = "normal",
        off_displays: bool = False,
        assignment: Assignment | None = None,
    ) -> Task:
        """Add and assign a task. With `nudge=False` the caller sends `prompt()` itself
        (after attaching details, like a call script). An `assignee` (someone took it on,
        or was named) skips matching; so does an `assignment` the caller worked out (the
        laundry's, 31); without either, matching decides."""
        title = title.strip().rstrip(".")
        if not title:
            raise ValueError("a task needs a title")
        if importance not in IMPORTANCE:
            raise ValueError("importance is low, normal or high")
        cleaned_steps = clean_steps(steps)
        if assignment is not None:
            pass
        elif assignee is None:
            assignment = self.matcher.assign(kind, effort, requester)
        elif assignee.id == requester.id:
            assignment = Assignment(
                assignee, assignee, requester.name + requester.spoken(" said she'd do it.")
            )
        else:
            assignment = Assignment(
                assignee, assignee, f"{requester.name} asked for {assignee.name} to do it."
            )
        task_id = self.db.execute(
            "INSERT INTO tasks (title, kind, effort, created_by, default_owner, assignee, "
            "assign_reason, due_on, created_at, steps, check_in, due_time, from_time, "
            "importance, off_displays, medicine) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                title,
                kind,
                effort,
                requester.id,
                assignment.default_owner.id,
                assignment.assignee.id,
                assignment.reason,
                due_on.isoformat() if due_on else None,
                to_utc_iso(clock.now()),
                json.dumps(cleaned_steps),
                int(check_in),
                due_time.strftime("%H:%M") if due_on and due_time else None,
                from_time.strftime("%H:%M") if due_on and from_time else None,
                importance,
                int(off_displays),
                int(is_medicine(title)),
            ),
        )
        if nudge:
            task = self.get(task_id)
            # They just said it themselves: an instant "done already, or later?" is noise,
            # for a task due today too (bug #108).
            own = interactive and assignment.assignee.id == requester.id
            starts = self._round_starts(task)
            first = clock.now() + FIRST_NUDGE_AFTER if own else None
            if starts is not None and (first is None or starts > clock.now()):
                # Nothing is asked about before it's due (bug #14): its day, or its time.
                await self.prompt(task, not_before=starts)
            else:
                await self.prompt(task, not_before=first, after_deadline=first is not None)
        task = self.get(task_id)
        await self.changed(task, "created", interactive)
        return task

    async def changed(self, task: Task, change: TaskChange, interactive: bool) -> None:
        for listener in self.change_listeners:
            try:
                await listener(task, change, interactive)
            except Exception:
                log.exception("A task listener failed for task %s (%s)", task.id, change)

    async def prompt(
        self,
        task: Task,
        *,
        not_before: datetime | None = None,
        member: Member | None = None,
        overdue: str | None = None,
        priority: Priority = Priority.NORMAL,
        lead: str | None = None,
        after_deadline: bool = False,
    ) -> None:
        """Nudge whoever does the task (or `member`). `overdue`: "own" or "shared" wording.
        `priority` LOW lets a batch of nudges trickle out in good moments. `lead` replaces
        the opening line (an overdue reminder's, C2c). `after_deadline`: `not_before` stands
        even past the due date's deadline (a task they just made, already due, #108)."""
        if task.assignee is None and member is None:
            return
        if not_before is None and overdue is None and lead is None:
            starts = self._round_starts(task)  # nothing is asked about before it's due (#14)
            if starts is not None and starts > clock.now():
                not_before = starts
        deadline = self._deadline(task)
        if after_deadline and not_before is not None and deadline is not None:
            deadline = max(deadline, not_before)
        if not_before is not None and deadline is not None:
            not_before = min(not_before, deadline)  # a due date still wins
        if member is None:
            assert task.assignee is not None
            member = self.store.get_member(task.assignee)
        if self.held(task, member):
            return  # it gets its nudge when it comes up on the chart
        if self._own_snooze(task, member) is not None:
            return  # they put it off themselves (F19c): asked again when that runs out
        for nudge in self.own_nudges:  # a task with its own kind of nudge (E2's email audit)
            if await nudge(task, member, not_before, deadline):
                return
        parts = [self.steps_for(task, member), *(source(task) for source in self.details)]
        details = "\n\n".join(d for d in parts if d)
        added_by = (
            self.store.get_member(task.created_by)
            if task.created_by is not None
            and task.created_by != member.id
            and not any(handed(task) for handed in self.handed_on)
            else None
        )
        goes_out = self.outbox.send_time(
            member, priority, deadline=deadline, kind="task", not_before=not_before
        )
        if goes_out - clock.now() > NO_END:  # F114c: held until they say, not until then
            goes_out = max(clock.now(), not_before or clock.now())
        family = self.store.get_family()
        local_day = goes_out.astimezone(ZoneInfo(family.timezone if family else "UTC")).date()
        week = task.progression.words_on(local_day) if task.progression else None
        title = f"{task.title} ({week})" if week else task.title  # "(1.3 miles this week)"
        if lead is None and overdue is not None:
            template = SHARED_OVERDUE_TEXT if overdue == "shared" else OVERDUE_TEXT
            lead = template.format(
                title=title,
                ago=self._last_done_words(task),
                all_of_you=self.together(task).all_of_you,
            )
        elif lead is None:
            lead = NUDGE_LEAD.format(
                label=_label(task, local_day),
                title=title,
                who=ADDED_BY.format(who=added_by.name) if added_by is not None else "",
                whenever=(
                    WHENEVER
                    if task.due_on is None and not task.check_in and member.phrasing == "gentle"
                    else ""
                ),
            )
        ask = MEDICINE_ASK if task.medicine else "Done already, or later?"
        text = f"{lead}.\n\n{details}\n\n{ask}" if details else f"{lead}. {ask}"
        self.outbox.withdraw(nudges_for(task.id), member)  # one per task waiting (bug #49)
        await self.send_nudge(
            task,
            member,
            text,
            priority=priority,
            kind="task",
            buttons=[
                Button(
                    "Taken" if task.medicine else "Done",
                    "task",
                    {"task": task.id, "action": "done"},
                ),
                *(
                    [Button("Not sure", "task", {"task": task.id, "action": "not_sure"})]
                    if task.medicine
                    else []
                ),
                Button("Later", "task", {"task": task.id, "action": "later"}),
                *(b for more in self.nudge_buttons for b in more(task)),
            ],
            deadline=deadline,
            not_before=not_before,
        )

    async def send_nudge(
        self,
        task: Task,
        member: Member,
        text: str,
        *,
        kind: str,
        buttons: Sequence[Button],
        priority: Priority = Priority.NORMAL,
        not_before: datetime | None = None,
        deadline: datetime | None = None,
    ) -> None:
        """Send a nudge for a task (a module's own words for its chore, an `own_nudges`), kept
        as one of the task's: it's withdrawn when the task is done, and answered for it."""
        result = await self.outbox.send(
            member,
            text,
            priority=priority,
            kind=kind,
            buttons=buttons,
            not_before=not_before,
            deadline=deadline,
            dedupe_key=nudges_for(task.id) + secrets.token_hex(4),
        )
        if result.outbox_id is not None:
            self.db.execute(
                "UPDATE tasks SET prompt_outbox_id = ? WHERE id = ?", (result.outbox_id, task.id)
            )

    def withdraw_for(self, task: Task, member: Member) -> None:
        """Before a new nudge to someone: their waiting ones for it go. A chore for either of
        them keeps the other's."""
        if task.shared:
            self.outbox.withdraw(nudges_for(task.id), member)
        else:
            self.withdraw_prompt(task)

    def last_nudge_sent_at(self, task_id: int) -> datetime | None:
        """When its latest nudge went; None while it waits, or with none made."""
        latest = self.db.scalar("SELECT prompt_outbox_id FROM tasks WHERE id = ?", (task_id,))
        return self.outbox.sent_at(latest)

    def made_at(self, task: Task) -> datetime:
        return datetime.fromisoformat(
            self.db.scalar("SELECT created_at FROM tasks WHERE id = ?", (task.id,))
        )

    def asked_at(self, task: Task) -> datetime | None:
        """When the first nudge for it went, to anyone."""
        return self.outbox.asked_at(nudges_for(task.id))

    async def _morning_list(self, member: Member, rows: list[dict[str, Any]]) -> bool:
        """Bug #49: when quiet hours end with several task nudges waiting, they go as one
        list, a button per task, instead of one after another. Later in the day they keep
        coming one at a time (idea #11)."""
        tz = self.tz()
        now = clock.now()
        local = now.astimezone(tz)
        end = member.quiet_end
        woke = datetime(local.year, local.month, local.day, end.hour, end.minute, tzinfo=tz)
        if not woke <= local < woke + MORNING_LIST_WITHIN:
            return False
        if self.outbox.tray is not None and self.outbox.tray.morning_on(member):
            return False  # MM3: the morning message's Today's tasks is their list
        tasks: list[Task] = []
        seen: set[int] = set()
        for row in rows:  # already in their order (T1)
            task_id = nudged_task(row)
            task = self.get(task_id) if task_id is not None else None
            if task is not None and task.status == "open" and task.id not in seen:
                seen.add(task.id)
                tasks.append(task)
        if len(tasks) < 2:
            return False
        text, buttons = self._list_message(tasks, local.date())
        result = await self.outbox.send(
            member,
            text,
            priority=Priority.NORMAL,
            kind="task_summary",
            buttons=buttons,
            deadline=now,
            dedupe_key=f"morning-list-{member.id}-{local.date().isoformat()}",
        )
        if result.outbox_id is None:
            return False
        for row in rows:
            self.outbox.cancel(row["id"])
        for task in tasks:  # the list is their nudge: the next one waits its turn after it
            self.db.execute(
                "UPDATE tasks SET prompt_outbox_id = ? WHERE id = ?", (result.outbox_id, task.id)
            )
        return True

    async def send_list(self, member: Member, tasks: list[Task]) -> None:
        """The morning list, asked for (MM3: Today's tasks on the morning message): a reply,
        so it's sent now and not counted. It's their nudge for each task on it."""
        text, buttons = self._list_message(tasks, self.today())
        result = await self.outbox.send(
            member, text, priority=Priority.REPLY, kind="task_summary", buttons=buttons
        )
        if result.outbox_id is None:
            return
        for task in tasks:
            self.db.execute(
                "UPDATE tasks SET prompt_outbox_id = ? WHERE id = ?", (result.outbox_id, task.id)
            )

    def _list_message(self, tasks: list[Task], today: date) -> tuple[str, list[Button]]:
        ids = [t.id for t in tasks]
        lines = "\n".join(f"- {_label(t, today)}: {t.title}" for t in tasks)
        buttons = [
            Button(
                f"✓ {_short(t.title)}", "task", {"task": t.id, "action": "list_done", "list": ids}
            )
            for t in tasks[:MORNING_LIST_BUTTONS]
        ]
        # O1a, Erin's idea #94; F22b: it answers this list (bug #121), not the whole day
        buttons.append(Button(TOO_MUCH, "focus", {"action": "focus", "list": ids}))
        return MORNING_LIST_TEXT.format(items=lines), buttons

    async def _list_done(self, event: InboundEvent) -> None:
        """A tick on the morning list: that one's done, said so (bug #103: the line only went
        away, and a display was slow, so was it done?), and the list shows the rest."""
        assert event.button is not None
        task_id = int(event.button.payload["task"])
        ticked = await self.complete(
            task_id, event.member, interactive=True, tapped=event.button.message_id
        )
        if event.button.message_id is None:
            return
        left = []
        for task_id in event.button.payload.get("list", []):
            try:
                task = self.get(int(task_id))
            except NotFound:
                continue
            if task.status == "open":
                left.append(task)
        if not left:
            done = f"{ticked} {MORNING_LIST_DONE}"
            await self.outbox.edit(event.member, event.button.message_id, done)
            return
        text, buttons = self._list_message(left, self.today())
        await self.outbox.edit(
            event.member, event.button.message_id, f"{ticked}\n\n{text}", buttons
        )

    def _deadline(self, task: Task) -> datetime | None:
        """By when a nudge should go out: its time on the due date (the task's, or the
        chore's), else 9 am."""
        if task.due_on is None:
            return None
        return _on(task.due_on, self.time_of(task) or time(9), self.tz())

    def time_of(self, task: Task, day: date | None = None) -> time | None:
        """When its nudge comes: a window's start, else its time, else the chore's (F9b: by
        sunset at home that day, or the earlier of its time and that)."""
        if task.from_time or task.due_time:
            return task.from_time or task.due_time
        if task.repeat is None:
            return None
        if task.repeat.before_sunset is None:
            return task.repeat.at
        by_sunset = self.sunset_time(day or task.due_on or self.today(), task.repeat.before_sunset)
        if by_sunset is None:
            return task.repeat.at  # no home on the map yet: its own time, if it has one
        return min(task.repeat.at, by_sunset) if task.repeat.at else by_sunset

    def sunset_time(self, day: date, before: int) -> time | None:
        """`before` minutes before sunset at home on `day`, on the five minutes."""
        home = self.db.one("SELECT lat, lon FROM family_home WHERE id = 1")
        if home is None:
            return None
        down = sunset(day, home["lat"], home["lon"], self.tz())
        if down is None:
            return None
        moment = down - timedelta(minutes=before)
        return time(moment.hour, moment.minute - moment.minute % 5)

    def tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def _round_starts(self, task: Task) -> datetime | None:
        """When this round's nudge may go: the chore's time on its due date, or that morning."""
        if task.due_on is None:
            return None
        at = self.time_of(task)
        return _on(task.due_on, at, self.tz()) if at else self._day_start(task.due_on)

    def steps_for(self, task: Task, member: Member) -> str | None:
        """The steps for a nudge. With (Low)/(Medium)/(High) tags, only the level that suits
        the person today (each level takes in the ones below it), in words (S4)."""
        if not task.steps:
            return None
        levels = _step_levels(task.steps)
        if not any(levels):
            return _quoted(task.steps)
        level = self.services.energy.suggested_level(member)
        if level is None:
            return _quoted(task.steps)
        keep = [
            step
            for step, tag in zip(task.steps, levels, strict=True)
            if tag is None or _LEVEL_ORDER[tag] <= _LEVEL_ORDER[level]
        ]
        lines = [_LEVEL_LEAD[level], _quoted(keep)]
        if any(tag and _LEVEL_ORDER[tag] > _LEVEL_ORDER[level] for tag in levels):
            lines.append("The rest is there too if you feel like more.")
        return "\n".join(lines)

    def can_edit(self, task: Task, member: Member) -> bool:
        if task.for_some and task.is_for(member.id):
            return True
        return member.is_admin or member.id in (task.assignee, task.created_by)

    async def update(
        self,
        task_id: int,
        by: Member,
        *,
        title: str | None = None,
        steps: Sequence[str] | None = None,
        interactive: bool = False,
    ) -> Task:
        """Rename a task or replace its steps. The assignee, whoever added it, or an admin."""
        task = self.get(task_id)
        if not self.can_edit(task, by):
            raise PermissionDenied("only the person doing it, whoever added it, or an admin")
        changes: dict[str, Any] = {}
        if title is not None and title.strip().rstrip("."):
            changes["title"] = title.strip().rstrip(".")
        if steps is not None:
            changes["steps"] = json.dumps(clean_steps(steps))
            if tuple(clean_steps(steps)) != task.steps:
                changes["steps_done"] = "[]"  # WS3: new steps, none ticked yet
        if changes:
            assignments = ", ".join(f"{c} = :{c}" for c in changes)
            self.db.execute(
                f"UPDATE tasks SET {assignments} WHERE id = :id", {**changes, "id": task_id}
            )
            if changes.get("title", task.title) != task.title:
                # F20c: a nudge already waiting goes out under the new name.
                for queued in self.outbox.waiting(nudges_for(task.id)):
                    renamed = queued["text"].replace(task.title, changes["title"])
                    self.outbox.reword(queued["id"], renamed)
            await self.changed(self.get(task_id), "edited", interactive)
        return self.get(task_id)

    async def complete(
        self,
        task_id: int,
        by: Member,
        *,
        interactive: bool = False,
        tapped: int | None = None,
        ticked_on: str | None = None,
        on: date | None = None,
        for_day: date | None = None,
        credited: bool = True,
    ) -> str:
        """Mark it done (a repeating one: this round). `credited` False: a device saw it done
        (the dryer started, the robot cleared itself), which says nothing about who did it,
        so nobody's energy read counts it (EM3). `tapped`: the message whose Done
        button did it, which the caller edits itself. `ticked_on`: ticked on a mirror
        by `by` (it said who; "on ..."), who hears a warm word for it (F19b, CR21b).
        `on`: an earlier day it was done ("I ran yesterday"), which a repeating one's next
        round counts from. `for_day`: done now, on time, for the round that ended that day
        (F65m: a display's last chance), even one already recorded missed."""
        task = self.get(task_id)
        if task.status in ("done", "cancelled"):
            return SETTLED_TEXT
        self._end_own_snoozes(task.id)
        # Its nudges already sent stop asking (bug #40: ticked on a display, the check-in kept
        # its Done and Later buttons).
        await self.outbox.settle(
            nudges_for(task.id),
            DONE_TEXT.format(title=task.title),
            since=clock.now() - SETTLE_WITHIN,
            but=tapped,
        )
        if task.repeats and not task.hold_once:  # "next time" (T2) is done once
            said = await self._complete_round(task, by, interactive, on, for_day)
        else:
            self.db.execute(
                "UPDATE tasks SET status = 'done', completed_at = ? WHERE id = ?",
                (to_utc_iso(clock.now()), task_id),
            )
            self.withdraw_prompt(task)
            await self.changed(self.get(task_id), "done", interactive)
            said = DONE_TEXT.format(title=task.title)
        if task.holds_target:
            await self._release(task)
        thanks = DONE_TEXT.format(title=task.title)
        if (
            interactive
            and self.services.store.preferences(by.id, TasksPreferences).done_praise
            and said.startswith(thanks)
        ):
            said = thanks.removesuffix("Thank you.") + _praise(task) + said.removeprefix(thanks)
        if ticked_on:
            await praise.ticked_there(self.outbox, by, task.title, str(task.id), ticked_on)
        if credited:
            self._record_done(task, by)
        if self.services.outcomes is not None:  # EM8a: a snoozed nudge, done after all
            self.services.outcomes.acted_later(
                self.db.scalar("SELECT prompt_outbox_id FROM tasks WHERE id = ?", (task.id,))
            )
        else:
            self.uncredited.add(task.id)
        try:
            for hook in self.done_hooks:  # each time it's done, a repeating one's every round
                try:
                    await hook(task, by, interactive)
                except Exception:
                    log.exception("A done hook failed for task %s", task.id)
        finally:
            self.uncredited.discard(task.id)
        return said

    def _record_done(self, task: Task, by: Member) -> None:
        """EM3: a task done is a little evidence of room, more for a bigger one, a bit more
        when it was overdue. Only for whoever did it."""
        family = self.store.get_family()
        today = to_local(clock.now(), family.timezone if family else "UTC").date()
        overdue = task.due_on is not None and task.due_on < today
        value = DONE_PER_EFFORT * task.effort + (DONE_OVERDUE if overdue else 0.0)
        self.services.energy.record(by, "done", value, f"did: {task.title}"[:200])

    async def reassign(
        self,
        task_id: int,
        member: Member | None,
        *,
        shared: bool = False,
        nudge: bool = True,
        people: Collection[int] | None = None,
    ) -> Task:
        """Give a task to someone else, or share it (`shared`: on everyone's list, or only
        `people`'s, HH6; anyone who has it can do it). Given to one person it's theirs alone,
        no longer anyone's (F100). The nudge goes to whoever has it now (none with
        `nudge=False`: a quiet move, F45d)."""
        task = self.get(task_id)
        if task.status not in ("open", "snoozed"):
            return task
        assignee = member.id if member is not None else task.assignee
        either = task.either and (shared or member is None)
        some = self._chosen(people) if shared else None
        same = (assignee, shared, either) == (task.assignee, task.shared, task.either)
        if same and (not shared or some == (task.people if task.for_some else None)):
            return task
        self.db.execute(
            "UPDATE tasks SET assignee = ?, shared = ?, either = ? WHERE id = ?",
            (assignee, int(shared), int(either), task_id),
        )
        if shared or not (either or task.escalate_days):  # else it keeps who it's shared with
            self._keep_people(task_id, some)
        self.withdraw_prompt(task)
        task = self.get(task_id)
        asked = (
            [m for m in self.doers(task) if m.reachable]
            if shared
            else [self.store.get_member(assignee)]
            if assignee is not None
            else []
        )
        for person in asked if nudge else []:
            await self.prompt(task, member=person)
        await self.changed(task, "reassigned", False)
        return task

    def whose_list(self, task: Task) -> str:
        """Whose list a task is on, in words (bug #97): "Erin's list", or "both lists"."""
        if task.shared:
            return self.together(task).lists
        if task.assignee is None:
            return "nobody's list yet"
        return f"{self.store.get_member(task.assignee).name}'s list"

    def tick_step(self, task_id: int, index: int, done: bool) -> Task:
        """WS3: a step ticked (or unticked) on the Tasks page. Steps changed since keep only
        the places still there."""
        task = self.get(task_id)
        if not 0 <= index < len(task.steps):
            return task
        ticked = set(task.steps_done) | {index} if done else set(task.steps_done) - {index}
        ticked = {i for i in ticked if i < len(task.steps)}
        self._set(task_id, steps_done=json.dumps(sorted(ticked)))
        return self.get(task_id)

    def done_mark(self, task_id: int) -> str:
        """WS1: what the last Done on it was, for its Undo: a chore's round ("run:12"), or a
        one-off's time ("at:..."). Undo with an older mark does nothing."""
        task = self.get(task_id)
        if task.repeats:
            run = self.db.scalar(
                "SELECT MAX(id) FROM task_runs WHERE task_id = ? AND missed = 0", (task_id,)
            )
            if run is not None and task.status != "done":
                return f"run:{run}"
        at = self.db.scalar("SELECT completed_at FROM tasks WHERE id = ?", (task_id,))
        return f"at:{at}" if at else ""

    async def undo_done(self, task_id: int, by: Member, mark: str) -> str:
        """WS1: take back a Done from the website's Undo: a one-off open again, a chore's round
        not done after all (its due date back as it was). Only while `mark` is still the last
        Done on it, so an old Undo doesn't take back something newer; the energy read forgets
        it too (EM3)."""
        task = self.get(task_id)
        if not mark or mark != self.done_mark(task_id):
            return f"{task.title} has changed since, so it stays as it is."
        if mark.startswith("at:"):
            task = await self.reopen(task_id) if not task.repeats else task
            if task.repeats and task.status == "done":  # the last round of a course
                self.db.execute(
                    "UPDATE tasks SET status = 'open', completed_at = NULL WHERE id = ?",
                    (task_id,),
                )
                run = self.db.one(
                    "SELECT * FROM task_runs WHERE task_id = ? AND missed = 0 ORDER BY id DESC "
                    "LIMIT 1",
                    (task_id,),
                )
                if run is not None:
                    self.db.execute("DELETE FROM task_runs WHERE id = ?", (run["id"],))
                task = self.get(task_id)
                await self.changed(task, "reopened", True)
        else:
            run = self.db.one(
                "SELECT * FROM task_runs WHERE id = ?", (int(mark.removeprefix("run:")),)
            )
            if run is None:
                return f"{task.title} has changed since, so it stays as it is."
            self.withdraw_prompt(task)  # the next round's nudge, sent too soon
            self.db.execute("DELETE FROM task_runs WHERE id = ?", (run["id"],))
            self.db.execute(
                "UPDATE tasks SET status = 'open', due_on = ?, prompt_outbox_id = NULL "
                "WHERE id = ?",
                (run["due_on"], task_id),
            )
            task = self.get(task_id)
            await self.changed(task, "rescheduled", True)
        self.services.energy.forget_last(by, "done", f"did: {task.title}"[:200])
        return f"{task.title} is back on the list."

    async def reopen(self, task_id: int) -> Task:
        """A one-off task marked done that turns out not to be: open again, and nudged."""
        task = self.get(task_id)
        if task.status != "done" or task.repeats:
            return task
        self.db.execute(
            "UPDATE tasks SET status = 'open', completed_at = NULL WHERE id = ?", (task_id,)
        )
        task = self.get(task_id)
        await self.prompt(task)
        await self.changed(task, "reopened", False)
        return task

    # ----- repeating chores (F6b) ------------------------------------------------

    def today(self, member: Member | None = None) -> date:
        """The family's date, or with `member`, the day it is for them (F34j: still the day
        before until their day ends)."""
        family = self.store.get_family()
        tz = ZoneInfo(family.timezone if family else "UTC")
        if member is not None:
            return member_day(member, clock.now(), tz)
        return clock.now().astimezone(tz).date()

    def _household_today(self) -> date:
        """F65l: the household's day: not over until everyone's day has ended."""
        return household_day(self.store.list_members(), clock.now(), self.tz())

    def doer_today(self, task: Task) -> date:
        """The day it is for whoever does the task; for a shared one or one nobody has, the
        household's (F65l: not the calendar's, so it isn't missed before everyone's day ends)."""
        if task.assignee is None or task.shared:
            return self._household_today()
        return self.today(self.store.get_member(task.assignee))

    def _day_start(self, day: date) -> datetime:
        family = self.store.get_family()
        tz = ZoneInfo(family.timezone if family else "UTC")
        return datetime(day.year, day.month, day.day, tzinfo=tz)

    def _last_done(self, task: Task) -> datetime | None:
        value = self.db.scalar(
            "SELECT MAX(done_at) FROM task_runs WHERE task_id = ? AND missed = 0", (task.id,)
        )
        return datetime.fromisoformat(value) if value else None

    def _last_done_words(self, task: Task) -> str:
        last = self._last_done(task)
        if last is None:
            return "not yet"
        days = int((clock.now() - last) / timedelta(days=1))
        return "today" if days == 0 else f"{days} day{'s' if days != 1 else ''} ago"

    async def set_schedule(
        self,
        task_id: int,
        by: Member,
        *,
        repeat: Repeat | None,
        minimum_days: float = 0,
        escalate_days: float = 0,
        escalate_to: str = "owner",
        missed: str = "roll",
        due_before_task: int | None = None,
        either: bool = False,
        holds_target: bool = False,
        once: bool = False,
        people: Collection[int] | None = None,
    ) -> Task:
        """Give a task a schedule, or take it away (no `repeat` and no `due_before_task`).
        Zeros mean "no minimum" or "no escalation". Anchored and deadline schedules get their
        first due date and a nudge for it. `holds_target`: the chore it's due before waits
        until it's done (T2), every round, or only the next with `once`."""
        task = self.get(task_id)
        if not self.can_edit(task, by):
            raise PermissionDenied("only the person doing it, whoever added it, or an admin")
        if repeat is None and due_before_task is None:
            if holds_target or once:
                raise ValueError(
                    "only a chore due before another (due_before_task) can hold it back"
                )
            self.db.execute(
                "UPDATE tasks SET times_per_week = NULL, repeat = NULL, due_before_task = NULL, "
                "minimum_days = NULL, escalate_days = NULL, escalate_to = NULL, shared = 0, "
                "either = 0, holds_target = 0, hold_once = 0 WHERE id = ?",
                (task_id,),
            )
            if task.holds_target:
                await self._release(task)
            return self.get(task_id)
        if minimum_days < 0 or escalate_days < 0:
            raise ValueError("days can't be negative")
        if minimum_days and escalate_days and escalate_days < minimum_days:
            raise ValueError("escalation has to come after the minimum, not before it")
        if escalate_to not in ("owner", "both"):
            raise ValueError("escalate_to is 'owner' or 'both'")
        if missed not in MISSED:
            raise ValueError("missed is 'roll', 'catch_up' or 'next_day'")
        if due_before_task is not None:
            if due_before_task == task_id:
                raise ValueError("a chore can't be due before itself")
            target = self.get(due_before_task)  # NotFound if there's no such task
            if target.repeat is None and target.due_on is None:
                raise ValueError(f"'{target.title}' has no dates to be due before")
        elif holds_target or once:
            raise ValueError("only a chore due before another (due_before_task) can hold it back")
        if once and not holds_target:
            raise ValueError("once goes with holds_back: the other chore waits this one time")
        floating = repeat is not None and not repeat.anchored
        self.db.execute(
            "UPDATE tasks SET times_per_week = ?, repeat = ?, due_before_task = ?, missed = ?, "
            "missed_next_day = ?, minimum_days = ?, escalate_days = ?, escalate_to = ?, "
            "either = ?, shared = ?, holds_target = ?, hold_once = ? WHERE id = ?",
            (
                repeat.times_per_week if floating and repeat else None,
                json.dumps(repeat.to_json()) if repeat and repeat.anchored else None,
                due_before_task,
                "roll" if missed == "next_day" else missed,  # its own column (0047)
                int(missed == "next_day"),
                minimum_days or None,
                escalate_days or None,
                escalate_to if escalate_days else None,
                int(either),
                int(either),
                int(holds_target),
                int(once),
                task_id,
            ),
        )
        if people is not None:
            if not either and task.assignee is not None:  # its owner's until it's overdue
                people = {*people, task.assignee}
            self._keep_people(task_id, self._chosen(people))
        elif not (either or (escalate_days and escalate_to == "both")):
            self._keep_people(task_id, None)
        elif not (task.either or task.escalate_to == "both"):  # shared from now on
            self._keep_people(task_id, self._chosen(None))
        if task.holds_target and (not holds_target or task.due_before_task != due_before_task):
            await self._release(task)  # what it held back isn't held any more
        if holds_target and due_before_task is not None:
            target = self.get(due_before_task)
            if self.waiting_on(target):
                self.withdraw_prompt(target)  # its nudge waits until this one is done
        task = self.get(task_id)
        first = self._first_due(task)
        if first is not None and first != task.due_on:
            self.db.execute(
                "UPDATE tasks SET due_on = ? WHERE id = ?", (first.isoformat(), task_id)
            )
            task = self.get(task_id)
            self.withdraw_prompt(task)
            await self.prompt(task, not_before=self._round_starts(task))
            await self.changed(task, "rescheduled", True)
        elif task.due_on is not None and self.withdraw_prompt(task):
            # The nudge queued when the task was made waits for the chore's own day (bug #10).
            await self.prompt(task, not_before=self._round_starts(task))
        return task

    def set_progression(self, task_id: int, by: Member, plan: Progression | None) -> Task:
        """Give a task a plan that steps up week by week, or take it away (F9c)."""
        task = self.get(task_id)
        if not self.can_edit(task, by):
            raise PermissionDenied("only the person doing it, whoever added it, or an admin")
        self.db.execute(
            "UPDATE tasks SET progression = ? WHERE id = ?",
            (json.dumps(plan.to_json()) if plan else None, task_id),
        )
        return self.get(task_id)

    def summary(self, task: Task) -> str:
        """The schedule in plain words, from what's stored (the read-back)."""
        parts = []
        if task.due_before_task is not None:
            try:
                target = self.get(task.due_before_task)
                parts.append(f"Due the day before {target.title} ({self.summary(target)})")
                if task.holds_target:
                    when = "this once" if task.hold_once else "every time"
                    parts.append(f"{target.title} waits until it's done, {when}")
            except NotFound:
                parts.append("Due the day before another chore that's gone")
        elif task.repeat is not None:
            parts.append(read_back(task.repeat))
        elif task.times_per_week:
            parts.append(read_back(Repeat("floating", times_per_week=task.times_per_week)))
        else:
            return "Doesn't repeat"
        if task.either:
            parts.append(self.together(task).any_of_you)
        if task.minimum_days:
            parts.append(f"overdue after {_days(task.minimum_days)}")
        if task.escalate_days:
            both = task.escalate_to == "both"
            who = self.together(task).all_of_you if both else "a reminder to its owner"
            verb = "it goes to" if task.escalate_to == "both" else "comes"
            parts.append(f"after {_days(task.escalate_days)} {verb} {who}")
        if task.repeat is not None and task.missed == "catch_up":
            parts.append("a missed round stays owed")
        if task.repeat is not None and task.missed == "next_day":
            parts.append("a missed day moves to the next day")
        if task.repeat is not None and task.repeat.before_sunset is not None:
            at = self.time_of(task, self.today())
            parts.append(
                f"today that's about {clock_words(at)}"
                if at
                else at_home(self.store, "sunset needs the home address (the Family page)")
            )
        return "; ".join(parts)

    def next_dates(self, task: Task, count: int = 3) -> list[datetime]:
        """The coming rounds of an anchored chore, for the website."""
        if task.repeat is None:
            return []
        start = self._round_starts(task)
        upcoming = [start] if start else []
        after = start or clock.now()
        upcoming += next_occurrences(task.repeat, after, self.tz(), count)
        return upcoming[:count]

    def _first_due(self, task: Task) -> date | None:
        """An anchored chore's next date (today counts if its time hasn't passed), or a
        deadline chore's day-before date."""
        if task.due_before_task is not None:
            return self._deadline_due(task)
        if task.repeat is None:
            return None
        now = clock.now()
        if task.repeat.at is None:  # a date-only round today is still today's
            now = self._day_start(self.today()) - timedelta(microseconds=1)
        found = next_occurrences(task.repeat, now, self.tz())
        return self._after_rest(task, found[0].date()) if found else None

    def round_end(self, task: Task) -> date | None:
        """The last day the current round is on time: the day after its due date for an
        either-day round ("Saturday or Sunday"), else the due date (F9a)."""
        if task.round_until is not None:  # came up late (T2): until the next round's day
            return task.round_until
        if task.due_on is None or task.repeat is None:
            return task.due_on
        return round_end(task.repeat, task.due_on)

    def round_days(self, task: Task) -> list[date]:
        """The days the current round can be done on time, for ticks on a display."""
        end = self.round_end(task)
        if task.due_on is None or end is None:
            return []
        return [task.due_on + timedelta(days=n) for n in range((end - task.due_on).days + 1)]

    def done_day(
        self, due_on: date, done_at: datetime, task: Task, by: Member | None = None
    ) -> date:
        """Which day a round's tick goes on: the day it was done, when that was one of the
        round's days (Sunday for a weekend run done Sunday), else its due date. `by`: who
        did it, whose day it was (F34j)."""
        day = member_day(by, done_at, self.tz()) if by else done_at.astimezone(self.tz()).date()
        end = round_end(task.repeat, due_on) if task.repeat is not None else due_on
        return day if due_on <= day <= end else due_on

    def _after_rest(self, task: Task, day: date) -> date:
        """ "Never two days in a row": not the day after the last time it was done (F9a)."""
        if task.repeat is None or not task.repeat.rest:
            return day
        last = self._last_done(task)
        if last is None:
            return day
        return max(day, last.astimezone(self.tz()).date() + timedelta(days=2))

    def _deadline_due(self, task: Task) -> date | None:
        """The day before the other chore's round, unless this chore was already done for
        that round, in which case the day before its next one."""
        assert task.due_before_task is not None
        try:
            target = self.get(task.due_before_task)
        except NotFound:
            return task.due_on
        if target.due_on is None:
            return task.due_on
        tz = self.tz()
        round_day = target.due_on
        last = self._last_done(task)
        if last is not None and target.repeat is not None:
            previous = previous_occurrence(target.repeat, self._day_start(round_day), tz)
            if last.astimezone(tz).date() > (previous.date() if previous else date.min):
                end_of_round = self._day_start(round_day + timedelta(days=1))
                following = next_occurrences(target.repeat, end_of_round, tz)
                if following:
                    round_day = following[0].date()
        return round_day - timedelta(days=1)

    # ----- chores that wait for another (T2) ------------------------------------------------

    def holders(self, task: Task) -> list[Task]:
        """The open chores that hold this one back, done for this round or not."""
        rows = self.db.query(
            "SELECT * FROM tasks WHERE due_before_task = ? AND holds_target = 1 "
            "AND status IN ('open', 'snoozed') ORDER BY id",
            (task.id,),
        )
        return [self._task(row) for row in rows]

    def waiting_on(self, task: Task) -> list[Task]:
        """The chores this one waits for: not done since its last round ended (done or
        missed). Rounds that passed while it waited record nothing, so one done is enough."""
        holders = self.holders(task)
        if not holders:
            return []
        ended = self.db.scalar("SELECT MAX(done_at) FROM task_runs WHERE task_id = ?", (task.id,))
        since = datetime.fromisoformat(ended) if ended else None
        return [
            h
            for h in holders
            if (last := self._last_done(h)) is None or (since is not None and last <= since)
        ]

    def _waits(self, task: Task, member: Member) -> bool:
        return bool(self.waiting_on(task))

    def _clears_the_way(self, task: Task) -> str | None:
        """For a chore that holds another back: the line that says so in its nudge."""
        if not task.holds_target or task.due_before_task is None:
            return None
        try:
            target = self.get(task.due_before_task)
        except NotFound:
            return None
        if target.either or target.shared or target.assignee is None:
            return f'It clears the way for "{target.title}".'
        if target.assignee == task.assignee:
            return f'It clears the way for your "{target.title}".'
        name = self.store.get_member(target.assignee).name
        return f'It clears the way for {name}\'s "{target.title}".'

    async def _release(self, holder: Task) -> None:
        """A chore that held another back is done, or holds it no more: the other is asked
        about on its own day, or today when that has passed, and then its round runs until
        the day before the next one."""
        if holder.due_before_task is None:
            return
        try:
            target = self.get(holder.due_before_task)
        except NotFound:
            return
        if target.status not in ("open", "snoozed") or self.waiting_on(target):
            return
        today = self.today()
        end = self.round_end(target)
        if end is not None and end < today:
            until = None
            if target.repeat is not None:
                after = self._day_start(today + timedelta(days=1)) - timedelta(microseconds=1)
                found = next_occurrences(target.repeat, after, self.tz())
                until = found[0].date() - timedelta(days=1) if found else None
            self.db.execute(
                "UPDATE tasks SET due_on = ?, round_until = ?, overdue_reminders = 0, "
                "overdue_reminded_on = NULL WHERE id = ?",
                (today.isoformat(), until.isoformat() if until else None, target.id),
            )
            target = self.get(target.id)
            await self.changed(target, "rescheduled", False)
        await self.prompt(target)

    def _next_due_after_done(self, task: Task, today: date) -> date | None:
        """The next round's day; None when a course with an end date is over."""
        if task.due_before_task is not None:
            return self._deadline_due(task) or today + timedelta(days=7)
        if task.repeat is not None:
            # This round counts as done, early or late: the next one is after it.
            last_day = max(today, task.due_on or today)
            after = self._day_start(last_day + timedelta(days=1)) - timedelta(microseconds=1)
            found = next_occurrences(task.repeat, after, self.tz())
            if found:
                return self._after_rest(task, found[0].date())
            return None if task.repeat.until else today + timedelta(days=7)
        assert task.times_per_week is not None
        return today + timedelta(days=max(1, int(7 / task.times_per_week + 0.5)))

    async def _complete_round(
        self,
        task: Task,
        by: Member,
        interactive: bool,
        on: date | None = None,
        for_day: date | None = None,
    ) -> str:
        if for_day is not None and (late := self._missed_for(task, for_day)) is not None:
            return self._fill_missed(task, by, late, on_time=True)  # F65m
        missed = self._just_missed(task)
        if missed is not None:
            return self._fill_missed(task, by, missed)
        self.withdraw_prompt(task)  # before its prompt_outbox_id is cleared below
        today = self.today(by)  # F34j: after midnight and before their rollover, the day before
        day = min(for_day or on or today, today)
        end = self.round_end(task)
        on_time = end is None or day <= end
        back = timedelta(0) if for_day else timedelta(days=(today - day).days)
        now = to_utc_iso(clock.now() - back)
        earlier = YESTERDAY_TEXT.format(day=f"{day:%a %d %b}") if day < today else ""
        self.db.execute(
            "INSERT INTO task_runs (task_id, done_by, done_at, due_on, on_time) "
            "VALUES (?, ?, ?, ?, ?)",
            (task.id, by.id, now, task.due_on.isoformat() if task.due_on else None, int(on_time)),
        )
        next_due = self._next_due_after_done(task, day)
        if next_due is None:
            await self._finish_course(task, interactive)
            return DONE_TEXT.format(title=task.title) + earlier + LAST_ROUND_TEXT
        self.db.execute(  # the next round: back to its owner, nothing overdue or unanswered
            "UPDATE tasks SET status = 'open', due_on = ?, round_until = NULL, shared = either, "
            "snoozed_until = NULL, steps_done = '[]', "
            "overdue_notified_at = NULL, escalated_at = NULL, overdue_reminders = 0, "
            "overdue_reminded_on = NULL, prompt_outbox_id = NULL WHERE id = ?",
            (next_due.isoformat(), task.id),
        )
        fresh = self.get(task.id)
        await self.prompt(fresh, not_before=self._round_starts(fresh))
        await self.changed(fresh, "rescheduled", interactive)
        await self._maybe_offer_step_up(fresh)
        return (
            DONE_TEXT.format(title=task.title)
            + earlier
            + NEXT_ROUND_TEXT.format(when=next_due.strftime("%a %d %b"))
        )

    def _just_missed(self, task: Task) -> dict[str, Any] | None:
        """The run of a round that rolled on undone and ended yesterday, while the next hasn't
        begun: "I brought the bins in" the morning after is for that one, not next week's."""
        today = self.today()
        if task.repeat is None or task.due_on is None or task.due_on <= today:
            return None
        last = self.db.one(
            "SELECT * FROM task_runs WHERE task_id = ? ORDER BY id DESC LIMIT 1", (task.id,)
        )
        if last is None or not last["missed"] or last["due_on"] is None:
            return None
        end = round_end(task.repeat, date.fromisoformat(last["due_on"]))
        return last if end >= today - timedelta(days=1) else None

    def _missed_for(self, task: Task, day: date) -> dict[str, Any] | None:
        """F65m: the missed run of this chore's round that ended on `day`, if it's still missed."""
        rows = self.db.query(
            "SELECT * FROM task_runs WHERE task_id = ? AND missed = 1 AND due_on IS NOT NULL "
            "AND due_on <= ? ORDER BY id DESC",
            (task.id, day.isoformat()),
        )
        return next((r for r in rows if _ends_on(task, date.fromisoformat(r["due_on"]), day)), None)

    def missed_on(self, day: date) -> list[Task]:
        """F65m: the open chores whose round ended on `day` undone (a missed run is there,
        not yet filled), soonest round first: a display's last chance."""
        rows = self.db.query(
            "SELECT t.*, r.due_on AS missed_due FROM task_runs r JOIN tasks t ON t.id = r.task_id "
            "WHERE r.missed = 1 AND r.due_on >= ? AND r.due_on <= ? "
            f"AND t.status IN ('open', 'snoozed') AND {self.shown('t.id')} ORDER BY r.due_on, t.id",
            ((day - timedelta(days=7)).isoformat(), day.isoformat()),
        )
        found: dict[int, Task] = {}
        for row in rows:
            task = self._task(row)
            if _ends_on(task, date.fromisoformat(row["missed_due"]), day):
                found.setdefault(task.id, task)
        return list(found.values())

    def _fill_missed(
        self, task: Task, by: Member, missed: dict[str, Any], *, on_time: bool = False
    ) -> str:
        """Done a day late: the missed run becomes a late one and the next round stays. It's
        a new run, not the old one changed, so a display's sync ticks its day; added before
        the old one goes, as SQLite would give a newest run's id to the next one. `on_time`:
        F65m, ticked in a display's last chance, before the household's day was over."""
        self.db.execute(
            "INSERT INTO task_runs (task_id, done_by, done_at, due_on, on_time) "
            "VALUES (?, ?, ?, ?, ?)",
            (task.id, by.id, to_utc_iso(clock.now()), missed["due_on"], int(on_time)),
        )
        self.db.execute("DELETE FROM task_runs WHERE id = ?", (missed["id"],))
        assert task.due_on is not None
        return DONE_TEXT.format(title=task.title) + NEXT_ROUND_TEXT.format(
            when=task.due_on.strftime("%a %d %b")
        )

    async def _finish_course(self, task: Task, interactive: bool) -> None:
        """A chore with an end date has had its last round."""
        self.db.execute(
            "UPDATE tasks SET status = 'done', completed_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), task.id),
        )
        self.withdraw_prompt(task)
        await self.changed(self.get(task.id), "done", interactive)

    async def settle(self, task: Task) -> Task:
        """One chore's passed round, now rather than at the next check (BO7)."""
        self._pending_prompts = []
        settled = await self._settle_missed_round(task)
        self._pending_prompts = []
        return settled

    async def _settle_missed_round(self, task: Task) -> Task:
        """An anchored round whose day has passed: roll on to the next date (recording a missed
        run), for catch-up chores leave it owed, or for next-day ones move it to tomorrow
        (F9a). Deadline chores follow their target."""
        today = self.doer_today(task)  # F34j: not missed until their day is over
        if task.due_before_task is not None:
            due = self._deadline_due(task)
            if (
                due is not None
                and task.due_on is not None
                and due > task.due_on
                and (due > today or task.holds_target)
            ):
                # The other chore's round moved on; if this one wasn't done for it, it's missed.
                # One that holds it back (T2) stays owed instead, now for the new round.
                last = self._last_done(task)
                late = last is None or last.astimezone(self.tz()).date() < task.due_on
                if late and not task.holds_target and not any(ask(task) for ask in self.let_go):
                    self._record_missed(task)
                self._move_round(task, due)
            return self.get(task.id)
        end = self.round_end(task)
        if task.repeat is None or end is None or end >= today:
            return task
        lets_go = any(ask(task) for ask in self.let_go)  # BO7: not owed, and not recorded
        if task.missed == "catch_up" and not lets_go:
            return task
        if self.waiting_on(task):
            # Waiting for the chore that holds it back (T2): not a miss. It moves on, with
            # nothing recorded, once the next round's day has come.
            latest = previous_occurrence(
                task.repeat, self._day_start(today + timedelta(days=1)), self.tz()
            )
            if latest is not None and task.due_on is not None and latest.date() > task.due_on:
                self._move_round(task, latest.date())
            return self.get(task.id)
        if (
            task.missed == "next_day" and not lets_go
        ):  # unless the next round comes first: then it rolls on
            tomorrow = self._after_rest(task, today)
            following = next_occurrences(
                task.repeat, self._day_start(end + timedelta(days=1)), self.tz()
            )
            if following and tomorrow < following[0].date():
                self._move_round(task, tomorrow)
                return self.get(task.id)
        if not lets_go:
            self._record_missed(task)
        # A round that came up late ends the day before the next one, which is today's (T2).
        # F65l: a date-only round from the start of the doer's day, so today's isn't skipped
        # when this runs after midnight (or after their rollover).
        dated = task.round_until is not None or task.repeat.at is None
        after = self._day_start(today) - timedelta(microseconds=1) if dated else None
        found = next_occurrences(task.repeat, after or clock.now(), self.tz())
        if found:
            self._move_round(task, self._after_rest(task, found[0].date()))
        elif task.repeat.until is not None:
            await self._finish_course(task, False)
        return self.get(task.id)

    def _record_missed(self, task: Task) -> None:
        self.db.execute(
            "INSERT INTO task_runs (task_id, done_by, done_at, due_on, on_time, missed) "
            "VALUES (?, NULL, ?, ?, 0, 1)",
            (task.id, to_utc_iso(clock.now()), task.due_on.isoformat() if task.due_on else None),
        )

    def _move_round(self, task: Task, due: date) -> None:
        self.db.execute(
            "UPDATE tasks SET due_on = ?, round_until = NULL, status = 'open', "
            "snoozed_until = NULL, overdue_reminders = 0, overdue_reminded_on = NULL WHERE id = ?",
            (due.isoformat(), task.id),
        )
        self.withdraw_prompt(task)
        self._pending_prompts.append(task.id)

    async def check_schedules(self) -> int:
        """Scheduler job: settle missed anchored rounds, then overdue nudges past the minimum
        and escalation past its point (each once per round). Returns how many were nudged."""
        nudged = 0
        now = clock.now()
        self._pending_prompts = []
        rows = self.db.query(
            "SELECT * FROM tasks WHERE (times_per_week IS NOT NULL OR repeat IS NOT NULL "
            "OR due_before_task IS NOT NULL) AND status IN ('open', 'snoozed')"
        )
        for row in rows:
            task = await self._settle_missed_round(self._task(row))
            if task.status == "done":  # a course that's over
                continue
            if self.waiting_on(task):
                continue  # waiting for the chore that holds it back (T2): no clocks run
            if any(ask(task) for ask in self.let_go):
                continue  # BO7: nor while its person rests
            row = self.db.one("SELECT * FROM tasks WHERE id = ?", (task.id,)) or row
            since = self._last_done(task) or datetime.fromisoformat(row["created_at"])
            for holder in self.holders(task):  # its clocks start once it could be done (T2)
                if (cleared := self._last_done(holder)) is not None:
                    since = max(since, cleared)
            for source in self.fresh_from:  # BO7
                if (fresh := source(task)) is not None:
                    since = max(since, fresh)
            days = (now - since) / timedelta(days=1)
            stamp = to_utc_iso(now)
            if task.escalate_days and days >= task.escalate_days and not row["escalated_at"]:
                both = task.escalate_to == "both"
                self.db.execute(
                    "UPDATE tasks SET escalated_at = ?, overdue_notified_at = ?, shared = ? "
                    "WHERE id = ?",
                    (stamp, row["overdue_notified_at"] or stamp, int(both), task.id),
                )
                task = self.get(task.id)
                if both:
                    for member in self.doers(task):
                        if member.reachable:
                            await self.prompt(task, member=member, overdue="shared")
                else:
                    await self.prompt(task, overdue="own")
                nudged += 1
            elif task.minimum_days and days >= task.minimum_days and not row["overdue_notified_at"]:
                self.db.execute(
                    "UPDATE tasks SET overdue_notified_at = ? WHERE id = ?", (stamp, task.id)
                )
                await self.prompt(task, overdue="own")
                nudged += 1
        for task_id in self._pending_prompts:  # rounds that moved on get their nudge
            fresh = self.get(task_id)
            await self.prompt(fresh, not_before=self._round_starts(fresh))
        self._pending_prompts = []
        return nudged

    async def _maybe_offer_step_up(self, task: Task) -> None:
        """After STEP_UP_AFTER on-time runs in a row, offer one more time a week, as an
        approval. Nothing changes without a yes, and the next offer needs a new stretch."""
        times = task.times_per_week
        if times is None or times != int(times) or times >= 7 or task.assignee is None:
            return
        offered = self.db.scalar("SELECT step_up_offered_at FROM tasks WHERE id = ?", (task.id,))
        rows = self.db.query(
            "SELECT on_time FROM task_runs WHERE task_id = ? AND (? IS NULL OR done_at > ?) "
            "ORDER BY done_at DESC, id DESC LIMIT ?",
            (task.id, offered, offered, STEP_UP_AFTER),
        )
        if len(rows) < STEP_UP_AFTER or not all(r["on_time"] for r in rows):
            return
        current, more = int(times), int(times) + 1
        self.db.execute(
            "UPDATE tasks SET step_up_offered_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), task.id),
        )
        await self.services.autonomy.stage(
            STEP_UP_CATEGORY,
            self.store.get_member(task.assignee),
            f"Step up: {task.title}, {more} times a week instead of {current}",
            {"task": task.id, "times": more},
            STEP_UP_EXECUTOR,
        )

    async def _step_up(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        task_id, times = int(payload["task"]), float(payload["times"])
        self.db.execute("UPDATE tasks SET times_per_week = ? WHERE id = ?", (times, task_id))
        task = self.get(task_id)
        return f"{task.title}: {self.summary(task)}, from now on."

    async def cancel(self, task_id: int, by: Member, *, interactive: bool = False) -> str:
        """Nobody needs to do it after all (deleting a task keeps its record)."""
        task = self.get(task_id)
        if task.status in ("done", "cancelled"):
            return SETTLED_TEXT
        self.db.execute(
            "UPDATE tasks SET status = 'cancelled', completed_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), task_id),
        )
        self.withdraw_prompt(task)
        await self.changed(self.get(task_id), "cancelled", interactive)
        if task.holds_target:
            await self._release(task)
        return CANCELLED_TEXT.format(title=task.title)

    async def restore(self, task_id: int) -> Task:
        """F64i: a task cancelled by mistake (an Undo) is open again, as it was."""
        task = self.get(task_id)
        if task.status != "cancelled":
            return task
        self.db.execute(
            "UPDATE tasks SET status = 'open', completed_at = NULL WHERE id = ?", (task_id,)
        )
        task = self.get(task_id)
        await self.prompt(task)
        await self.changed(task, "reopened", False)
        return task

    async def reschedule(
        self,
        task_id: int,
        due_on: date | None,
        *,
        due_time: time | Keep | None = KEEP,
        from_time: time | Keep | None = KEEP,
        interactive: bool = False,
    ) -> str:
        """A new date, and a new time if given (bug #54). A snooze ends and the nudge is
        asked again for the new moment, so nothing comes at the old one. A repeating
        chore's time is its schedule's: every round takes it (bug #56)."""
        task = self.get(task_id)
        if task.status in ("done", "cancelled"):
            return SETTLED_TEXT
        new_due = task.due_time if isinstance(due_time, Keep) else due_time
        new_from = task.from_time if isinstance(from_time, Keep) else from_time
        repeat = task.repeat
        if repeat is not None and not isinstance(due_time, Keep):
            repeat, new_due = replace(repeat, at=due_time), None
        if due_on is None:
            new_due = new_from = None
        if new_from and (new_due is None or new_from >= new_due):
            raise ValueError("a window needs its start before its end")
        self.db.execute(
            "UPDATE tasks SET due_on = ?, due_time = ?, from_time = ?, repeat = ?, "
            "round_until = NULL, status = 'open', snoozed_until = NULL, overdue_reminders = 0, "
            "overdue_reminded_on = NULL WHERE id = ?",
            (
                due_on.isoformat() if due_on else None,
                new_due.strftime("%H:%M") if new_due else None,
                new_from.strftime("%H:%M") if new_from else None,
                json.dumps(repeat.to_json()) if repeat else None,
                task_id,
            ),
        )
        self.withdraw_prompt(task)
        self._end_own_snoozes(task_id)  # a new day is for everyone who has it (F19c)
        task = self.get(task_id)
        if due_on is not None:
            if task.either:
                for member in self.doers(task):
                    if member.reachable:
                        await self.prompt(task, member=member)
            else:
                await self.prompt(task)
        await self.changed(task, "rescheduled", interactive)
        all_of_you = self.together(task)
        both = (
            BOTH_MOVED_TEXT.format(all_of_you=all_of_you.all_of_you)
            if task.shared and interactive and not all_of_you.alone
            else ""
        )
        if due_on is None:
            return UNSCHEDULED_TEXT.format(title=task.title) + both
        return RESCHEDULED_TEXT.format(title=task.title, due=self.when_words(task)) + both

    async def ask_week_amount(self, task: Task, member: Member, text: str) -> bool:
        """F34cb, bug #178: "I plan to run 1.3 miles" when the plan says 1.5 this week. One
        question with two buttons; nothing changes until they pick. False when there's
        nothing to ask (no plan, no amount said, or the plan's own)."""
        plan = task.progression
        said = amount_said(text, plan.unit) if plan is not None else None
        if plan is None or said is None:
            return False
        day = max(task.due_on or self.today(), self.today())
        planned = plan.amount_on(day)
        if planned is None or abs(planned - said) < 1e-9:
            return False
        payload = {"task": task.id, "day": day.isoformat()}
        await self.outbox.send(
            member,
            WEEK_AMOUNT_TEXT.format(planned=f"{planned:g} {plan.unit}", said=f"{said:g}"),
            priority=Priority.REPLY,
            kind="task",
            buttons=[
                Button(
                    f"{said:g} this week", "task", {**payload, "action": "week", "amount": said}
                ),
                Button("Keep the plan", "task", {**payload, "action": "plan"}),
            ],
        )
        return True

    def _week_amount(self, task_id: int, by: Member, day: date, amount: float | None) -> str:
        task = self.get(task_id)
        if task.progression is None:
            return "That task has no plan any more."
        task = self.set_progression(task_id, by, task.progression.for_week(day, amount))
        assert task.progression is not None
        now = f"{task.progression.amount_on(day):g} {task.progression.unit}"
        if amount is None:
            return WEEK_AMOUNT_KEPT.format(planned=now)
        return WEEK_AMOUNT_SET.format(said=now[:1].upper() + now[1:])

    async def skip_round(
        self, task_id: int, by: Member, day: date | None = None, *, interactive: bool = False
    ) -> str:
        """F34c, bug #178: "no run today": the round moves to the next day it can be (the
        rest rule kept), or to the day they named. Nothing is recorded as missed, so the
        end-of-day list and overdue reminders leave today alone."""
        task = self.get(task_id)
        if task.status in ("done", "cancelled"):
            return SETTLED_TEXT
        if task.repeat is None:
            raise ValueError("only a repeating chore has rounds; a one-off is rescheduled")
        today = self.today()
        target = self._after_rest(task, day or today + timedelta(days=1))
        if target <= today:
            raise ValueError("the new day has to be after today")
        await self.reschedule(task_id, target, interactive=interactive)
        moved = self.get(task_id)
        end = self.round_end(moved)
        when = target.strftime("%a %d %b")
        if end is not None and end > target:
            when += f" (or {end.strftime('%a %d %b')})"
        return SKIPPED_TEXT.format(title=moved.title, when=when)

    async def due_for_block(self, task: Task, day: date) -> Task:
        """Time blocked for it on that day: it's due then, with no time of its own (idea
        #135: blocked for Saturday, it still said "Was due Thursday"). Not asked again, as
        reschedule asks: the block holds its nudge. A repeating chore: this round only."""
        if task.status in ("done", "cancelled") or (task.due_on == day and not task.due_time):
            return task
        self.db.execute(
            "UPDATE tasks SET due_on = ?, due_time = NULL, from_time = NULL, round_until = NULL, "
            "overdue_reminders = 0, overdue_reminded_on = NULL WHERE id = ?",
            (day.isoformat(), task.id),
        )
        task = self.get(task.id)
        await self.changed(task, "rescheduled", False)
        return task

    def where_line(self, task: Task, member_id: int) -> str:
        """CV2 (Sidecar.where's words): one made task, with whose list it's on and when.
        "On both lists: Clean the garage (no date).", "For Husband: … (due Thu 22 Oct)."."""
        if task.shared or task.either:
            place = sentence(f"on {self.together(task).lists}")
        elif task.assignee is not None and task.assignee != member_id:
            place = f"For {self.services.store.get_member(task.assignee).name}"
        else:
            place = "On your list"
        when = f"due {self.when_words(task)}" if task.due_on else "no date"
        return f"{place}: {task.title} ({when})."

    def when_words(self, task: Task) -> str:
        """ "Thu 29 Oct, 2 pm", "Fri 30 Oct, 12-1 pm", or "Thu 29 Oct"."""
        assert task.due_on is not None
        day = f"{task.due_on:%a %d %b}"
        if task.due_on.year != self.today().year:  # a wrong year shows (#84)
            day += f" {task.due_on.year}"
        at = task.due_time or (task.repeat.at if task.repeat else None)
        if task.from_time and task.due_time:
            return f"{day}, {clock_words(task.from_time)}-{clock_words(task.due_time)}"
        return f"{day}, {clock_words(at)}" if at else day

    async def put_on_displays(self, task_id: int) -> Task:
        """A task kept off shared displays goes on them now (F23d: a vacuum chore, once its
        nudge goes)."""
        self.db.execute("UPDATE tasks SET off_displays = 0 WHERE id = ?", (task_id,))
        task = self.get(task_id)
        await self.changed(task, "moved", False)
        return task

    # ----- changes a module makes to its own tasks, which nobody hears about ----------

    def _set(self, task_id: int, **columns: Any) -> None:
        named = ", ".join(f"{column} = :{column}" for column in columns)
        self.db.execute(f"UPDATE tasks SET {named} WHERE id = :id", {**columns, "id": task_id})

    def set_category(self, task_id: int, category: str) -> None:
        """The kind of job it is (BD3)."""
        self._set(task_id, category=category)

    def set_reason(self, task_id: int, reason: str) -> None:
        """Why it's with whoever has it."""
        self._set(task_id, assign_reason=reason)

    def set_importance(self, task_id: int, importance: str) -> None:
        self._set(task_id, importance=importance)

    def retitle(self, task_id: int, title: str) -> None:
        """A new title and nothing else: no listener hears of it, as they do with `update`."""
        self._set(task_id, title=title)

    def from_elsewhere(self, task_id: int) -> None:
        """It was added on a display: nobody is known to have added it, so its nudges name
        no one."""
        self._set(task_id, created_by=None)

    def set_for_both(self, task_id: int, *, shared: bool, either: bool | None = None) -> None:
        """On everyone's list (or not), and whether either may do it; nobody's asked again."""
        if either is None:
            self._set(task_id, shared=int(shared))
        else:
            self._set(task_id, either=int(either), shared=int(shared))

    def set_off_displays(self, task_id: int, off: bool) -> None:
        self._set(task_id, off_displays=int(off))

    def end_snooze(self, task_id: int) -> None:
        """A snooze ends now, without asking about it."""
        self._set(task_id, status="open", snoozed_until=None)

    def close(self, task_id: int) -> None:
        """Done with no one doing it (a split task, its parts all done)."""
        self._set(task_id, status="done", completed_at=to_utc_iso(clock.now()))

    def raised_overdue(self, task_id: int, times: int, on: date) -> None:
        """It's overdue and was raised again: for the `times`th time, on this day (C2c)."""
        self._set(task_id, overdue_reminders=times, overdue_reminded_on=on.isoformat())

    def copy_people(self, task_id: int, other: Task) -> None:
        """For the same people as another task (a part of it)."""
        self._keep_people(task_id, other.people if other.for_some else None)

    def _chosen(self, people: Collection[int] | None) -> frozenset[int] | None:
        """Who a set takes in (for nobody in particular, all who share the household's
        chores); None when that's everyone here."""
        members = self.store.list_members()
        here = {m.id for m in members}
        if people is None:
            people = [m.id for m in members if self.shares_chores(m)] or here
        some = here & set(people)
        if not some:
            raise ValueError("a shared task needs someone who's here")
        return None if some == here else frozenset(some)

    def shares_chores(self, member: Member) -> bool:
        """HH8: whether a task for everyone here is for them too."""
        return self.store.preferences(member.id, TasksPreferences).shares_chores

    def _keep_people(self, task_id: int, people: Collection[int] | None) -> None:
        with self.db.transaction():
            self.db.execute("DELETE FROM task_people WHERE task_id = ?", (task_id,))
            for member_id in people or ():
                self.db.execute(
                    "INSERT INTO task_people (task_id, member_id) VALUES (?, ?)",
                    (task_id, member_id),
                )
            self._set(task_id, for_some=int(people is not None))
            if people and self.get(task_id).assignee not in people:
                self._set(task_id, assignee=min(people))  # never kept for someone left out

    def _task(self, row: dict[str, Any]) -> Task:
        task = _task_from_row(row)
        if not row["for_some"]:
            return task
        kept = self.db.query("SELECT member_id FROM task_people WHERE task_id = ?", (task.id,))
        return replace(task, for_some=True, people=frozenset(r["member_id"] for r in kept))

    def doers(self, task: Task) -> list[Member]:
        """Everyone whose list it's on: its person, or all it's shared with."""
        return [m for m in self.store.list_members() if task.is_for(m.id)]

    def together(self, task: Task) -> Together:
        """The words for the people it's shared with ("either of you", or their names)."""
        return together(self.store, task.people if task.for_some else None)

    def few(self, task: Task) -> str:
        """ "Ada or Cal", for a task only some of the house share; else empty."""
        return self.together(task).any_of_you if task.for_some and task.together else ""

    async def make_either(self, task_id: int, people: Collection[int] | None = None) -> Task:
        """Anyone can do it (bug #26, "one of us"), or any of `people` (HH6): on each one's
        list, asked of each, and whoever does it closes it."""
        self._keep_people(task_id, self._chosen(people))
        self.db.execute("UPDATE tasks SET either = 1, shared = 1 WHERE id = ?", (task_id,))
        task = self.get(task_id)
        self.withdraw_prompt(task)  # one nudge each, not a second for whoever had it
        for member in self.doers(task):
            if member.reachable:
                await self.prompt(task, member=member)
        return task

    def snooze(
        self,
        task_id: int,
        for_: timedelta = SNOOZE_FOR,
        *,
        until: datetime | None = None,
        by: Member | None = None,
    ) -> str:
        """Put a task off for a few hours, or until a time they gave ("tonight at 9", #18).
        On both lists, it's put off for `by` alone (F19c, idea #86)."""
        task = self.get(task_id)
        if task.status in ("done", "cancelled"):
            return SETTLED_TEXT
        if by is not None and task.shared:
            return self._snooze_for(task, by, until or clock.now() + for_, said=until is not None)
        self.db.execute(
            "UPDATE tasks SET status = 'snoozed', snoozed_until = ? WHERE id = ?",
            (to_utc_iso(until or clock.now() + for_), task_id),
        )
        self.withdraw_prompt(task)
        if until is not None:
            return UNTIL_TEXT.format(title=task.title, when=self._until_words(until))
        return LATER_TEXT.format(title=task.title)

    def _snooze_for(self, task: Task, by: Member, until: datetime, *, said: bool) -> str:
        """Erin's idea #86: "only snooze it for that user". Their nudges wait; the task stays
        open, on the other's list and on displays as it was."""
        self.db.execute(
            "INSERT INTO task_snoozes (task_id, member_id, until) VALUES (?, ?, ?) "
            "ON CONFLICT (task_id, member_id) DO UPDATE SET until = excluded.until",
            (task.id, by.id, to_utc_iso(until)),
        )
        self.outbox.withdraw(nudges_for(task.id), by)
        text = (
            YOURS_UNTIL_TEXT.format(title=task.title, when=self._until_words(until))
            if said
            else YOURS_LATER_TEXT.format(title=task.title)
        )
        others = [
            m.name
            for m in self.doers(task)
            if m.id != by.id and m.reachable and not self._own_snooze(task, m)
        ]
        if others:
            text += STILL_ON_TEXT.format(whose=" and ".join(f"{n}'s" for n in others))
        return text

    def _until_words(self, until: datetime) -> str:
        local = until.astimezone(self.tz())
        when = clock_words(local)
        # Bug #54: which day, when it isn't today; #104: "until 2 pm" became "tomorrow".
        return f"{local:%a %d %b}, {when}" if local.date() != self.today() else f"{when} today"

    def put_off_until(self, task: Task, member: Member | None = None) -> datetime | None:
        """When a snooze that hasn't ended runs out ("tonight at 9", #18), else None. With a
        `member`, their own put-off of a shared task counts too (F19c)."""
        until = self.db.scalar(
            "SELECT snoozed_until FROM tasks WHERE id = ? AND status = 'snoozed'", (task.id,)
        )
        if until and (when := datetime.fromisoformat(until)) > clock.now():
            return when
        return self._own_snooze(task, member) if member is not None else None

    def _own_snooze(self, task: Task, member: Member) -> datetime | None:
        until = self.db.scalar(
            "SELECT until FROM task_snoozes WHERE task_id = ? AND member_id = ? AND until > ?",
            (task.id, member.id, to_utc_iso(clock.now())),
        )
        return datetime.fromisoformat(until) if until else None

    def _end_own_snoozes(self, task_id: int) -> None:
        """Done, or moved to a new day: nobody's own put-off of it stands (F19c)."""
        self.db.execute("DELETE FROM task_snoozes WHERE task_id = ?", (task_id,))

    def withdraw_prompt(self, task: Task) -> bool:
        """Take back any of the task's nudges that haven't gone out yet (shared ones too).
        True if there was one."""
        withdrawn = False
        row = self.db.one("SELECT prompt_outbox_id FROM tasks WHERE id = ?", (task.id,))
        if row and row["prompt_outbox_id"]:
            withdrawn = self.outbox.cancel(row["prompt_outbox_id"])
        return self.outbox.withdraw(nudges_for(task.id)) or withdrawn

    async def resurface(self) -> int:
        """Snoozed tasks whose time has come are offered again; one person's put-off of a
        shared task, to that person (F19c)."""
        now = to_utc_iso(clock.now())
        rows = self.db.query(
            "SELECT * FROM tasks WHERE status = 'snoozed' AND snoozed_until <= ?", (now,)
        )
        for row in rows:
            self.db.execute(
                "UPDATE tasks SET status = 'open', snoozed_until = NULL WHERE id = ?", (row["id"],)
            )
            await self.prompt(self.get(row["id"]))
        own = self.db.query("SELECT * FROM task_snoozes WHERE until <= ?", (now,))
        for row in own:
            self.db.execute(
                "DELETE FROM task_snoozes WHERE task_id = ? AND member_id = ?",
                (row["task_id"], row["member_id"]),
            )
            task = self.get(row["task_id"])
            if task.status == "open" and task.shared and task.is_for(row["member_id"]):
                await self.prompt(task, member=self.store.get_member(row["member_id"]))
        return len(rows) + len(own)

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        task_id = int(event.button.payload["task"])
        action = event.button.payload.get("action")
        if action == "list_done":
            await self._list_done(event)
            return
        if action == "done":
            reply = await self.complete(
                task_id, event.member, interactive=True, tapped=event.button.message_id
            )
        elif action == "not_sure":
            reply = NOT_SURE_TEXT  # Rx1: it stays open, and nothing is advised
        elif action in ("week", "plan"):  # F34cb: this week's amount, or the plan's
            amount = event.button.payload.get("amount") if action == "week" else None
            day = date.fromisoformat(str(event.button.payload["day"]))
            reply = self._week_amount(
                task_id, event.member, day, float(amount) if amount is not None else None
            )
        elif minutes := event.button.payload.get("minutes"):  # a nudge's own Later (laundry)
            until = clock.now() + timedelta(minutes=int(minutes))
            reply = self.snooze(task_id, until=until, by=event.member)
        else:
            reply = self.snooze(task_id, by=event.member)
        if event.button.message_id is not None:
            await self.outbox.edit(event.member, event.button.message_id, reply)


def _praise(task: Task) -> str:
    return praise.word(str(task.id))


def _short(title: str, limit: int = 28) -> str:
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


def _label(task: Task, today: date) -> str:
    """What a nudge opens with, for the day it goes out. At most three words, so the
    phrasing check reads it as a label rather than an order."""
    if task.check_in:
        return "Check-in"
    if task.due_on is None:
        return "To do"
    days = (task.due_on - today).days
    if days == 0:
        return "Due today"
    if days == 1:
        return "Due tomorrow"
    if days == -1:
        return "Was due yesterday"
    named = f"{task.due_on:%A}" if abs(days) < 7 else f"{task.due_on.day} {task.due_on:%b}"
    return f"Due {named}" if days > 0 else f"Was due {named}"


def _on(day: date, at: time, tz: ZoneInfo) -> datetime:
    """That wall-clock time on that day, in the family's timezone."""
    return datetime(day.year, day.month, day.day, at.hour, at.minute, tzinfo=tz)


def _days(value: float) -> str:
    return f"{value:g} day{'s' if value != 1 else ''}"


_LEVEL_TAG = re.compile(r"^\((low|medium|high)\)", re.IGNORECASE)
_LEVEL_ORDER = {"low": 0, "medium": 1, "high": 2}
_LEVEL_LEAD = {
    "low": "A lighter version for today:",
    "medium": "A middle version for today:",
    "high": "The full version for today:",
}
_LEVEL_WORD = {"low": "lighter", "medium": "middle", "high": "full"}


def _step_level(step: str) -> str | None:
    m = _LEVEL_TAG.match(step_depth(step)[1])
    return m.group(1).lower() if m else None


def _step_levels(steps: Sequence[str]) -> list[str | None]:
    """Each step's (Low)/(Medium)/(High) tag; a sub-step without one has its step's (F62c)."""
    levels: list[str | None] = []
    above: list[str | None] = []  # the tag in force at each depth
    for step in steps:
        depth = step_depth(step)[0]
        own = _step_level(step)
        above = above[:depth]
        tag = own or (above[-1] if above else None)
        above.append(tag)
        levels.append(tag)
    return levels


def _quoted(steps: Sequence[str]) -> str:
    """Steps as `> ` quotes, so the PDA shield keeps them word for word (steps are usually
    commands: "Wipe the counters"). F62c: sub-steps indented under theirs, with dashes."""
    lines = []
    for step in steps:
        depth, text = step_depth(step)
        lines.append(f">{'  ' * depth} {'-' * (depth + 1)} {text}")
    return "\n".join(lines)


def _board(ctx: ToolContext) -> TaskBoard:
    board = ctx.services.maybe(keys.taskboard)
    assert board is not None
    return board


# P6: "new rule: the grocery order happens on Sundays" became a task (eval
# rule-husband-groceries). Said as a rule, it's propose_rule, unless it's a reminder.
CALLED_A_RULE = re.compile(r"\b(?:new|house(?:hold)?) rule\b|\bmake (?:it|that|this) a rule\b")


@tool(
    "create_task",
    "Add a household task and nudge whoever does it at a good moment. assign_to says who: 'me' "
    "when the person asking will do it ('I want to...', 'I'll...', 'remind me to...'), a family "
    "member's name when they name someone ('have my husband get the pacifier', 'ask him to...'), "
    "'both' when anyone here can do it ('one of us', 'either of us': on everyone's list, whoever "
    "does it closes it), several names when only those can ('Ada or Cal'; 'me or Ada'), or "
    "'anyone' when it just needs doing ('can someone...'); then Themi works out who has room for "
    "it. A small thing at a set time where a nudge is all they want ('remind me to drink green "
    "tea at 2') is add_reminder, not a task. For a picture of several to-dos, use "
    "tasks_from_picture. An errand at a place at a clock time ('pick up Pepper from the kennel at "
    "4') is add_calendar_event, not a task; with no time it's a task.",
    {
        "title": {"type": "string", "description": "What needs doing, e.g. 'Call the vet'."},
        "kind": {"type": "string", "enum": TASK_KINDS},
        "effort": {
            "type": "integer",
            "enum": [1, 2, 3, 4, 5],
            "description": "1 = a quick thing, 5 = a big draining job.",
        },
        "due_date": {
            "type": "string",
            "description": "YYYY-MM-DD if it has a date, else an empty string.",
        },
        "due_time": {
            "type": "string",
            "description": "HH:MM (24-hour) if they gave a time of day ('around 2' is 14:00), "
            "or a window's end ('between 2 and 3' is 15:00), else an empty string. Nothing is "
            "asked about before it's due.",
        },
        "from_time": {
            "type": "string",
            "description": "HH:MM for a window's start ('between 2 and 3' is 14:00; the "
            "nudge comes then and it's overdue after due_time), else an empty string.",
        },
        "assign_to": {
            "type": "string",
            "description": "'me', a family member's name, 'both', 'anyone', or "
            "'someone else' (anyone but the person asking).",
        },
        "steps": {
            "type": "array",
            "items": {"type": "string"},
            "description": "The steps of the job, in their words and order (tags like "
            "'(Optional/Bonus)' included), or an empty list. A sub-step starts with '-- ' "
            "and goes under the step before it ('--- ' under a sub-step).",
        },
        "check_in": {
            "type": "boolean",
            "description": "True when they want Themi to check in on whether they did it "
            "('check in with me about running'), rather than to remind them of a job.",
        },
        "importance": {
            "type": "string",
            "enum": list(IMPORTANCE),
            "description": "'high' when it's important: there are consequences if it's never "
            "done ('important', 'we can't forget this', bills, medicine); 'low' for a "
            "nice-to-have; else 'normal'. Urgent is the due date, not this: 'urgent' or "
            "'asap' with no date is due today.",
        },
    },
)
async def create_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    said = ctx.request_text.lower()
    if CALLED_A_RULE.search(said) and "remind" not in said:
        raise ToolFailed(
            "Not created: they called it a rule, so it's propose_rule (a draft they lock in "
            "themselves), not a task."
        )
    due = None
    if args["due_date"]:
        try:
            due = day_arg(args["due_date"], _board(ctx).today())
        except ValueError:
            return "Not created: the due date should look like 2026-11-03."
    try:
        due_time = time.fromisoformat(args["due_time"]) if args["due_time"] else None
        from_time = time.fromisoformat(args["from_time"]) if args["from_time"] else None
    except ValueError:
        return "Not created: times should look like 14:30."
    if from_time and (due_time is None or from_time >= due_time):
        return "Not created: a window needs its start (from_time) before its end (due_time)."
    if due_time and due is None:
        due = _board(ctx).today()  # a time with no date means today
    if due is None and URGENT_WORDS.search(ctx.request_text.lower()):
        due = _board(ctx).today()  # T1: urgent is a due date that's soon
    _not_an_errand_at_a_time(ctx, due_time)
    try:
        chosen, both, people = _assignee(ctx, args["assign_to"])
    except ValueError as exc:
        return f"Not created: {exc}."
    _numbers_where_found(ctx, [args["title"], *(args.get("steps") or [])], "", "Not created")
    whose = [chosen] if chosen is not None else ctx.services.store.list_members()
    same = next(
        (
            t
            for m in whose
            for t in _board(ctx).open_for(m)
            if title_matches(args["title"], t.title)
        ),
        None,
    )
    if same is None and CHANGE_IT.search(said):  # F30a (#163): "update the task you made"
        same = next(
            (
                r
                for r in recent_tasks(ctx, _board(ctx))
                if r.kind == args["kind"] and (chosen is None or r.assignee == chosen.id)
            ),
            None,
        )
        if same is not None:
            return (
                f"Not created: they asked to change task {same.id} ({same.title}), made just "
                "now. Use update_task on it, with the new title and all the steps."
            )
    if same is not None:  # bug #56: a second "Mimi pill" to change the first one's time
        return (  # bug #88: the model asked instead, and couldn't make it both of theirs
            f"Not created: task {same.id} ({same.title}) is already open. Change that one "
            "instead, now, to everything they asked for (don't ask them first): its day or "
            "time with reschedule_task (a repeating chore's time goes for every round), who "
            "does it with update_task's assign_to, its schedule with set_task_schedule; said "
            "to be urgent or running out (CV3), reschedule_task to today and "
            "set_task_importance high. If this is a different job, give it a title that says "
            "how."
        )
    twins = {
        t.id: t
        for m in whose
        for t in _board(ctx).open_for(m)
        if t.id not in ctx.named_twins and near_twin(args["title"], t.title)
    }
    if twins:  # bug #132: "cat feeders" beside his "Refill auto feeders"
        ctx.named_twins.update(twins)
        named = "; ".join(_twin_words(ctx, t) for t in twins.values())
        return (
            f"Not created: it may be one that's already open: {named}. If it's that one, "
            "change it instead, now (don't ask them first). Said to be urgent: "
            "reschedule_task to today (a repeating chore's later rounds stay as they are) and "
            "set_task_importance high; whoever has it gets a nudge. If it's a different job, "
            "call create_task again just as it was."
        )
    try:
        task = await _board(ctx).create(
            ctx.member,
            args["title"],
            args["kind"],
            args["effort"],
            due,
            interactive=True,
            assignee=chosen,
            steps=args["steps"],
            check_in=bool(args["check_in"]),
            due_time=due_time,
            from_time=from_time,
            nudge=not both,
            importance=args["importance"],
        )
        if both:
            task = await _board(ctx).make_either(task.id, people)
    except ValueError as exc:
        return f"Not created: {exc}"
    ctx.tasks.append(task.id)
    from themi.standard.lists import taken_off_for_task  # lists builds on tasks' groups

    off = taken_off_for_task(ctx, task.title)  # F80g: "make it a task, not a list item"
    # CV2: the reply opens with where it went, unless the model's own words name it.
    ctx.made.append((task.title, _board(ctx).where_line(task, ctx.member.id)))
    assignee = ctx.services.store.get_member(task.assignee) if task.assignee else ctx.member
    nudged, tell = f"{assignee.name} gets", ""
    if both:  # bug #97: this said "assigned to Michael", and so did the reply
        them = _board(ctx).together(task)
        who = (
            f"for {them.all_of_them}, on {them.lists} (any one of them can do it; whoever "
            "does it closes it)"
        )
        nudged, tell = "Each of them gets", f" Say it's on {them.lists}, not one person's."
    elif assignee.id == ctx.member.id:
        who = f"and assigned to {assignee.name} (the person asking)"
    else:
        who = f"and assigned to {assignee.name}"
        tell = f" Let {ctx.member.name} know it went to {assignee.name}."
    due = f", due {_board(ctx).when_words(task)}" if task.due_on else ""
    said = (
        _RELATIVE_DAY.search(task.title)
        if task.due_on and task.due_on != _board(ctx).today()
        else None
    )
    rename = (  # bug #95: "...the tutoring session today", read tomorrow
        f' Its title says "{said.group(0)}", which won\'t be true then: rename it now with '
        "update_task to name the thing itself and its date (from the calendar or the "
        "conversation, e.g. 'Send the invoice for Tutor Gabriel (Thu 29 Oct)')."
        if said
        else ""
    )
    return (
        f"Task {task.id} created {who}{due}.{off}"
        + ("" if both else f" Why: {task.assign_reason}")
        + f" {nudged} a gentle nudge at a good moment.{tell}{rename} Say its title "
        "and when in one line."
    )


A_TASK = re.compile(r"\b(?:tasks?|to-?dos?|remind(?:er)?|chores?|list|not an event)\b", re.I)
AT_CLOCK = re.compile(r"\bat\s+(?:\d{1,2}(?::\d{2})?\b|noon\b)", re.I)


def _not_an_errand_at_a_time(ctx: ToolContext, due_time: time | None) -> None:
    """F83f (bug #339): "pick up Lysa from the Bird Hotel at 4" became a task, so it had no
    drive time. Somewhere they saved, at a clock time, is an event, unless they said it's a
    task or a reminder ("by 4" is a deadline, and stays one)."""
    said = ctx.request_text
    if due_time is None or not AT_CLOCK.search(said) or A_TASK.search(said):
        return
    memory = ctx.services.maybe(keys.memory)
    if memory is None or ctx.services.maybe(keys.events) is None:
        return
    places = memory.places.mentioned(ctx.member, said)
    if not places or ctx.services.tools.get("add_calendar_event") is None:
        return
    ctx.groups.add("calendar")
    raise ToolFailed(
        f"Not created: being at {places[0].name} at a set time is an event, so Themi can say "
        "when to leave. Use add_calendar_event now, with the time they said as its start and "
        f"location '{places[0].name}'."
    )


def _twin_words(ctx: ToolContext, task: Task) -> str:
    """ "task 23 (Refill auto feeders, Michael's, every Thursday, due Thu 05 Nov)"."""
    if task.either or task.assignee is None:
        whose = _board(ctx).together(task).any_of_them
    else:
        whose = f"{ctx.services.store.get_member(task.assignee).name}'s"
    parts = [task.title, whose]
    if task.repeat is not None:
        schedule = read_back(task.repeat)
        parts.append(schedule[0].lower() + schedule[1:])
    if task.due_on is not None:
        parts.append(f"due {_board(ctx).when_words(task)}")
    return f"task {task.id} ({', '.join(parts)})"


def _numbers_where_found(ctx: ToolContext, texts: list[str], had: str, refused: str) -> None:
    """F31c (reply 306): a phone number from the web goes on the step for its place."""
    web = ctx.services.maybe(keys.web_search)
    if web is None:
        return
    known = f"{ctx.request_text} {ctx.previous_text} {had}"
    problem = web.misplaced_number(ctx.member.id, [t for t in texts if t], known)
    if problem is not None:
        raise ToolFailed(problem.replace("Not changed", refused, 1))


@tool(
    "update_task",
    "Rename a task, replace its steps (the full new list, in their words), e.g. when someone "
    "adds, removes or reorders steps of a chore, or change who does a one-off task. Empty "
    "title or steps keep what's there; clear_steps removes them all. assign_to as for "
    "create_task ('me', a name, several names, 'both', 'someone else'), or '' to keep.",
    {
        "task_id": {"type": "integer"},
        "title": {"type": "string", "description": "A new title, or an empty string."},
        "steps": {"type": "array", "items": {"type": "string"}},
        "clear_steps": {"type": "boolean"},
        "assign_to": {"type": "string"},
    },
)
async def update_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    board = _board(ctx)
    steps = [] if args["clear_steps"] else (args["steps"] or None)
    title = str(args["title"] or "").strip()
    try:
        # F30a (#163): everything is checked before anything is saved, so a refusal is true
        task = board.get(args["task_id"])
        if not board.can_edit(task, ctx.member):
            raise PermissionDenied("not theirs")
        if task.status in ("done", "cancelled") and (title or steps is not None):
            raise ToolFailed(
                f"Task {task.id} ({task.title}) is closed. To do something new, create a task."
            )
        _not_the_recent_one(ctx, board, task, title)
        if title:
            for check in board.rename_checks:
                check(task, title)
        if title and steps is None:  # F83f: "Lysa, not Lysol" is the steps' word too
            steps = corrected_steps(task.title, title, task.steps, ctx.request_text)
        _numbers_where_found(
            ctx, [title, *(steps or [])], " ".join([task.title, *task.steps]), "Not changed"
        )
        old_title, old_steps = task.title, task.steps
        chosen, both, people = None, False, None
        if args["assign_to"].strip():
            if task.repeats:
                raise ValueError(
                    "a chore's people are its schedule's: set_task_schedule's either, or "
                    "assign it when it's made"
                )
            chosen, both, people = _assignee(ctx, args["assign_to"])
        task = await board.update(
            task.id, ctx.member, title=title or None, steps=steps, interactive=True
        )
        if chosen is not None or both:
            task = await board.reassign(task.id, chosen, shared=both, people=people)
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    except PermissionDenied as exc:
        raise ToolFailed("That task isn't theirs to change.") from exc
    except ValueError as exc:
        raise ToolFailed(str(exc)) from exc
    if task.title != old_title:  # F83f: the reply says the new title, not "Done."
        ctx.made[:] = [m for m in ctx.made if m[0] != old_title]
        too = ", in its steps too" if task.steps != old_steps and not args["steps"] else ""
        ctx.made.append((task.title, f"It's now: {task.title}{too}."))
    steps_now = "; ".join(task.steps) if task.steps else "none"
    if task.shared:
        them = board.together(task)
        who = f"{them.all_of_them} (on {them.lists}; whoever does it closes it)"
    else:
        who = ctx.services.store.get_member(task.assignee).name if task.assignee else "nobody yet"
    return f"Task {task.id} is now: {task.title}. Steps: {steps_now}. Who: {who}."


def corrected_steps(old: str, new: str, steps: Sequence[str], said: str) -> list[str] | None:
    """F83f (bug #339): the steps with a corrected word put right as in the title ("Lysa,
    not Lysol"), or None when there's nothing to put right. A word is corrected when they
    say "not <it>" or the new one is a near spelling of it; "Call" renamed "Email" isn't."""
    before, after = old.split(), new.split()
    swaps: list[tuple[str, str]] = []
    match = SequenceMatcher(None, [w.lower() for w in before], [w.lower() for w in after])
    for op, a, b, c, d in match.get_opcodes():
        if op != "replace":
            continue
        was = " ".join(before[a:b]).strip(".,;:!?")
        now = " ".join(after[c:d]).strip(".,;:!?")
        told = re.search(rf"\bnot\s+(?:the\s+|a\s+)?{re.escape(was)}(?!\w)", said, re.I)
        near = SequenceMatcher(None, was.lower(), now.lower()).ratio() >= 0.6
        if was and now and len(was) > 2 and (told or near):
            swaps.append((was, now))
    fixed = list(steps)
    for was, now in swaps:
        word = re.compile(rf"(?<!\w){re.escape(was)}(?!\w)", re.I)
        fixed = [word.sub(lambda _, now=now: now, step) for step in fixed]
    return fixed if fixed != list(steps) else None


RECENT = timedelta(minutes=30)  # "the task you just made" (F30a)
CHANGE_IT = re.compile(r"\b(?:update|change|edit|fix|instead|rather)\b")


def recent_tasks(ctx: ToolContext, board: TaskBoard) -> list[Task]:
    """Open tasks this person made in the last half hour, newest first, and this turn's."""
    since = to_utc_iso(clock.now() - RECENT)
    rows = board.db.query(
        "SELECT id FROM tasks WHERE created_by = ? AND created_at >= ? "
        "AND status IN ('open', 'snoozed') ORDER BY id DESC",
        (ctx.member.id, since),
    )
    ids = [*dict.fromkeys([*reversed(ctx.tasks), *(r["id"] for r in rows)])]
    return [board.get(i) for i in ids]


def _not_the_recent_one(ctx: ToolContext, board: TaskBoard, task: Task, title: str) -> None:
    """Bug #163: "update the task you just made" changed task 60, an old chore, not 78.
    With a task made just now, another one that their message doesn't name is refused."""
    recent = recent_tasks(ctx, board)
    if not recent or task.id in {r.id for r in recent}:
        return
    said = f"{ctx.request_text} {title}"
    if words_in_common(ctx.request_text, task.title) or (
        title and words_in_common(said, task.title) >= 2
    ):
        return
    newest = recent[0]
    made = clock_words(_local(newest_created(board, newest.id), ctx))
    raise ToolFailed(
        f"Their message doesn't name task {task.id} ({task.title}). They likely mean task "
        f"{newest.id} ({newest.title}), made at {made}.",
        refused="not_named",
    )


def newest_created(board: TaskBoard, task_id: int) -> datetime:
    return datetime.fromisoformat(
        board.db.scalar("SELECT created_at FROM tasks WHERE id = ?", (task_id,))
    )


def _local(moment: datetime, ctx: ToolContext) -> datetime:
    family = ctx.services.store.get_family()
    return moment.astimezone(ZoneInfo(family.timezone if family else "UTC"))


def _assignee(ctx: ToolContext, said: str) -> tuple[Member | None, bool, set[int] | None]:
    """Who assign_to names, whether it's shared ("one of us", bug #26), and with whom when
    that's not everyone ("Ada or Cal", HH6). Nobody in particular ('anyone', '') is (None,
    False, None). ValueError for a name not in the family."""
    target = said.strip().lower()
    if target in (*BOTH_WORDS, *EVERYONE):
        return None, True, _spoken_of(ctx)
    if target in ("me", "myself", "the person asking"):
        return ctx.member, False, None
    if target in OTHER_WORDS:  # "can someone else deal with it?"
        others = [m for m in ctx.services.store.list_members() if m.id != ctx.member.id]
        others = [m for m in others if _board(ctx).shares_chores(m)] or others
        if len(others) > 1:  # HH8: any of them, never back to who asked
            return None, True, {m.id for m in others}
        return (others[0] if others else None), False, None
    if target in ("anyone", "someone", ""):
        return None, False, None
    if several := people_named(ctx, said):
        return None, True, several
    return who_is(said, ctx.member, ctx.services.store), False, None


WE_TWO = re.compile(
    r"\b(?:we|us|our|we'll|we've|both of us|(?:and|or) (?:i|me)|(?:i|me) (?:and|or))\b"
)


def _spoken_of(ctx: ToolContext) -> set[int] | None:
    """HH8: "Cal and I should clean the garage" is for those two; None for everyone."""
    said = ctx.request_text.lower().replace("\u2019", "'")
    others = [m for m in ctx.services.store.list_members() if m.id != ctx.member.id]
    spoken = {m.id for m in others if re.search(rf"\b{re.escape(m.name.lower())}\b", said)}
    if not spoken or len(spoken) == len(others) or not WE_TWO.search(said):
        return None
    return {ctx.member.id, *spoken}


def people_named(ctx: ToolContext, said: str) -> set[int] | None:
    found = people_in(said, ctx.member, ctx.services.store)
    return {m.id for m in found} if found is not None else None


# Bug #110: "Any time you are going to assign Erin…" was saved "this once" (the model's
# once). Said like that, it's every round, unless they said it's only the once too.
EVERY_ROUND = re.compile(
    r"^(?!.*\b(?:next time|this time|just once|only once)\b)"
    r".*\b(?:any ?time|every ?time|whenever|always|each time)\b",
    re.IGNORECASE | re.DOTALL,
)


# "…, first send me a task to declutter the kitchen": what follows names the chore done first.
# EV7: "every time" as a hold-back's repeat is holds_back's every round, not a schedule
ROUND_WORDS = re.compile(r"(?:every|each|any) ?time|whenever|always", re.IGNORECASE)
DONE_FIRST = re.compile(r"\bfirst\b,?\s+(?!then\b|and\b)([^.;!?\n]{4,120})", re.IGNORECASE)


def _right_way_round(board: TaskBoard, first: int, then: int, request: str) -> None:
    """EV1: the chore done first holds the other back. The model linked them backwards, so
    decluttering waited for cleaning; a "first ..." that names the other one is refused."""
    said = DONE_FIRST.search(request)
    if said is None:
        return
    this, other = board.get(first), board.get(then)
    if words_in_common(said[1], other.title) > words_in_common(said[1], this.title):
        raise ToolFailed(
            f"That's backwards: {other.title} is the one done first, so it's the one to "
            f"schedule: task_id {other.id} and due_before_task {this.id}."
        )


@tool(
    "set_task_schedule",
    "Make a chore repeat, change its schedule, or stop it. repeat is a short phrase in plain "
    "words: 'every Tuesday at 6pm', 'every other Monday', 'every Tue and Fri', 'first Monday of "
    "the month', 'the 1st of every month', 'every 3 days', or 'twice a week' (counted from the "
    "last time it was done); empty to stop. Keep any time of day they gave ('Tuesday evenings' is "
    "'every Tuesday evening'), and any end ('every 2 days until 30 Oct' for a course of "
    "medicine). due_before_task: the id of another chore this one is due the day before "
    "('cardboard before garbage day'), else 0; repeat can then be empty. holds_back: true when "
    "that other chore waits until this one is done ('any time Dana has the kitchen, first Eli "
    "declutters it; once that's done Dana can clean it'): task_id is the one done first (the "
    "decluttering), due_before_task the one that waits. It holds back every round ('any time', "
    "'whenever'), or with once true only the next ('next time'); else both false. "
    "at_least_every_days: overdue after that many days (0 for none). escalate_after_days: past "
    "that, escalate (0 for none); escalate_to 'both' when they want it on everyone's list (shared "
    "until done), else 'owner'. missed: 'roll' on to the next date if a round passes undone "
    "(usual), 'catch_up' to keep it owed, or 'next_day' ('if I miss a day, prompt me the next "
    "day'). Either-day rounds, rest days and sunset go in the phrase: 'every Tue, Thu and Sat or "
    "Sun at 2pm, at least an hour before sunset, never two days in a row', 'every day 30 minutes "
    "before sunset'. either: true when more than one of them can do it each time (it's on all "
    "their lists). among: the names, when either or escalate_to 'both' is for only some of the "
    "home ('Ada and Cal'), 'everyone' to open it to all, else empty (kept as it is). Use it after "
    "create_task, also for repeating reminders ('always remind me about the bins on Tuesdays'). "
    "Themi reads the saved schedule back to them itself.",
    {
        "task_id": {"type": "integer"},
        "repeat": {"type": "string"},
        "at_least_every_days": {"type": "number"},
        "escalate_after_days": {"type": "number"},
        "escalate_to": {"type": "string", "enum": ["owner", "both"]},
        "missed": {"type": "string", "enum": list(MISSED)},
        "due_before_task": {"type": "integer"},
        "either": {"type": "boolean"},
        "among": {"type": "string", "default": ""},
        "holds_back": {"type": "boolean"},
        "once": {"type": "boolean"},
    },
)
async def set_task_schedule(ctx: ToolContext, args: dict[str, Any]) -> str:
    board = _board(ctx)
    phrase = args["repeat"].strip()
    if args["holds_back"] and args["due_before_task"] and ROUND_WORDS.fullmatch(phrase):
        phrase = ""
    try:
        if args["holds_back"] and args["due_before_task"]:
            _right_way_round(board, args["task_id"], args["due_before_task"], ctx.request_text)
        await _check_meant(ctx, board.get(args["task_id"]), "Not changed")
        repeat = parse(phrase, board.today()) if phrase else None
        people = _among(ctx, str(args.get("among") or ""))
        task = await board.set_schedule(
            args["task_id"],
            ctx.member,
            repeat=repeat,
            minimum_days=float(args["at_least_every_days"]),
            escalate_days=float(args["escalate_after_days"]),
            escalate_to=args["escalate_to"],
            missed=args["missed"],
            due_before_task=args["due_before_task"] or None,
            either=bool(args["either"]),
            holds_target=bool(args["holds_back"]),
            once=bool(args["once"]) and not EVERY_ROUND.search(ctx.request_text),
            people=people,
        )
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    except PermissionDenied as exc:
        raise ToolFailed("That task isn't theirs to change.") from exc
    except ValueError as exc:  # RepeatError included: its message lists phrases that work
        raise ToolFailed(str(exc)) from exc
    if not task.repeats:
        return f"Task {task.id} ({task.title}) doesn't repeat any more."
    # The read-back is built here from what was stored, and sent as it is.
    text = f"Saved: {board.summary(task)}."
    upcoming = board.next_dates(task, 1) if task.repeat else []
    if upcoming:
        when = upcoming[0]
        clock_time = f", {clock_words(when)}" if task.repeat and task.repeat.at else ""
        text += f" Next: {when:%a %d %b}{clock_time}."
    elif task.due_on is not None and task.due_before_task is not None:
        text += f" Next: {task.due_on:%a %d %b}."
    await ctx.services.outbox.send(ctx.member, text, priority=Priority.REPLY)
    return (
        f"Task {task.id} ({task.title}) is scheduled, and it was read back to them already, "
        f'word for word: "{text}". Don\'t restate the schedule; a short acknowledgement is '
        "enough, or ask if anything sounds wrong. If they asked for something that read-back "
        "doesn't show, say which part isn't set up and keep it with remember_fact."
    )


def _among(ctx: ToolContext, said: str) -> set[int] | None:
    """HH6: who a chore is shared with; None to keep who it is."""
    if not said.strip():
        return None
    if said.strip().lower() in (*BOTH_WORDS, "everyone", "all", "all of us"):
        return {m.id for m in ctx.services.store.list_members()}
    if (several := people_named(ctx, said)) is None:
        raise ValueError(f"among takes two or more names of people here, not '{said.strip()}'")
    return several


def _day_words(day: date, today: date) -> str:
    """ "Thu 29 Oct", with the year only when it isn't this one (bug #70 read "2020")."""
    return f"{day:%a %d %b}" if day.year == today.year else f"{day:%a %d %b %Y}"


def clock_words(moment: datetime | time) -> str:
    return region.clock(moment)


def _not_settled(task: Task) -> None:
    """F45e (reply 495): a task done or taken off already is nothing to do: declined, so
    the turn can't end "Done." over it."""
    if task.status == "done":
        raise ToolDeclined(
            f"{task.title} was already done; nothing changed. Say so, and if it isn't the "
            "task they meant, ask which one."
        )
    if task.status == "cancelled":
        raise ToolDeclined(
            f"{task.title} was already taken off the list; nothing changed. Say so, and if "
            "it isn't the task they meant, ask which one."
        )


@tool(
    "complete_task",
    "Mark a task done when someone says it's been taken care of. Themi tells them it's done "
    "itself, its warm word included. An item on one of their routines isn't a task: tick "
    "it with tick_routine_item (ask more_tools for it if it isn't here) before saying it "
    "can't be found.",
    {"task_id": {"type": "integer"}},
)
async def complete_task(ctx: ToolContext, args: dict[str, Any]) -> str | DoneLine:
    try:
        task = _board(ctx).get(args["task_id"])
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    if task.id in ctx.closed:  # F76c (reply 693): closed this turn; its line says so
        return DoneLine(ctx.closed[task.id][1], asked=True)
    _not_settled(task)
    if task.medicine and UNSURE.search(ctx.request_text):
        raise ToolFailed(  # Rx1, idea #48: "take it if you aren't sure" was the wrong advice
            "Not marked done: they aren't sure they took it. Leave it open. Say, gently, that "
            "the safe way is no second dose until they've checked, or until their doctor or "
            "pharmacist says; never tell them to take it, and give no other dose advice."
        )
    text = ctx.request_text
    if " ".join(re.findall(r"[a-z]+", text.lower())) in NOT_DONE:
        raise ToolFailed(
            "Not marked done: they said no. Nothing is done; leave it open, and offer to move "
            "it or hand it on only if that helps."
        )
    if QUESTION.search(text) and not SAYS_DONE.search(text):
        raise ToolFailed(  # #92: "Didn't I just clean the bird cage?" marked it done
            "Not marked done: they asked a question, not said it's done. Answer it (when it "
            "was last done is in its details); mark it done only when they say it is."
        )
    if NOT_NEEDED.search(text) and not DID_ANYWAY.search(text) and not SAYS_DONE.search(text):
        raise ToolFailed(
            "Not marked done: they said it isn't needed, not that it's done. If they mean this "
            "task, take it off the list with cancel_task."
        )
    await _check_meant(ctx, task, "Not marked done", must_name=True)
    board = _board(ctx)
    on = board.today() - timedelta(days=1) if DONE_YESTERDAY.search(text) else None
    said = await board.complete(task.id, ctx.member, interactive=True, on=on)
    ctx.done.append(said)
    return (
        f'Done, and Themi tells them itself, word for word: "{said}" Don\'t say it again; '
        "reply only about anything else they said, or nothing."
    )


def names_task(title: str, request: str, previous: str = "", said_before: str = "") -> bool:
    """Something said names this task: their message or the one before it, Themi's last one
    (the nudge they're answering), or all of them ("all done", "everything") (#97)."""
    said = (request, previous, said_before)
    return any(words_in_common(text, title) for text in said) or bool(ALL_OF_THEM.search(request))


async def _check_meant(
    ctx: ToolContext, task: Task, not_done: str, *, must_name: bool = False
) -> None:
    """What they said names this task, and not another open one: by meaning (P8b), or by
    words when that can't be told in time. `must_name`: a done needs its task named; a
    change only must not name another one."""
    related = must_name and RELATED.search(ctx.request_text)
    done = just_done(ctx) if related else []
    if (
        related
        and done
        and task.title not in done
        and not words_in_common(ctx.request_text, task.title)
    ):
        raise _not_named(task, ctx)  # F65b, F76c: they mean the ones just closed
    board = _board(ctx)
    rows = board.db.query(
        f"SELECT id FROM tasks WHERE status IN ('open', 'snoozed') AND {board.shown()} AND id != ?",
        (task.id,),
    )
    others = [board.get(r["id"]) for r in rows]
    namer = ctx.services.task_namer
    titles = {task.id: task.title} | {t.id: t.title for t in others}
    said = Said(ctx.request_text, ctx.previous_text, ctx.said_before)
    named = None if namer is None else await namer.named(ctx.member.id, said, titles)
    if named is None:  # the word check, as before P8b
        meant = meant_instead(task.title, others, ctx.request_text, ctx.said_before)
        if meant is not None:
            raise _names_other(task, meant, not_done)
        if must_name and not names_task(
            task.title, ctx.request_text, ctx.previous_text, ctx.said_before
        ):
            raise _not_named(task, ctx)
        return
    if task.id in named:
        return
    if named:
        raise _names_other(task, board.get(min(named)), not_done)
    if must_name:
        raise _not_named(task, ctx)


def _names_other(task: Task, meant: Task, not_done: str) -> ToolFailed:
    return ToolFailed(
        f"{not_done}: what they said names task {meant.id} ({meant.title}), not task "
        f"{task.id} ({task.title}). Use the one they mean, and say which by name.",
        refused=naming.NAMES_OTHER,
    )


# F65b (bug #282): "Check off the related task" right after Themi closed it with a weight
RELATED = re.compile(  # F76c (bug #319): "the related tasks", "those tasks" too
    r"\b(?:the related|related|that|those|these|the same|its) tasks?\b", re.IGNORECASE
)
JUST_NOW = timedelta(minutes=30)  # F76c: done this long ago is "just marked done"
JUST_DONE = re.compile(r"And '(.+?)' is done\.|Marked done: (.+?)\. ")


def just_done(ctx: ToolContext) -> list[str]:
    """F65b, F76c: the tasks Themi's last message said it marked done, and theirs done in
    the last half hour (bug #319: the message was "Saved both.")."""
    said = [a or b for a, b in JUST_DONE.findall(ctx.said_before + " ")]
    board = ctx.services.maybe(keys.taskboard)
    lately = [t.title for t, _ in board.done_lately(ctx.member, JUST_NOW, 3)] if board else []
    return list(dict.fromkeys([*said, *lately]))


def _titles_said(titles: list[str]) -> str:
    quoted = [f'"{t}"' for t in titles]
    if len(quoted) == 1:
        return f"{quoted[0]} is done already."
    return f"{', '.join(quoted[:-1])} and {quoted[-1]} are done already."


def _not_named(task: Task, ctx: ToolContext | None = None) -> ToolFailed:
    done = just_done(ctx) if ctx is not None else []
    if ctx is not None and done and RELATED.search(ctx.request_text):
        titles = " and ".join(done)
        return ToolFailed(
            f"Not marked done: the tasks they mean are the ones Themi just marked done: "
            f"{titles}. Say they're done already; don't mark {task.title}.",
            reply=_titles_said(done),
            refused=naming.NOT_NAMED,
        )
    return ToolFailed(  # bug #119: the reply said "Marked done" anyway, so Themi says it
        f"Not marked done: nothing they said names {task.title}, and neither did Themi's "
        "last message. Mark only what they say is done; ask if it isn't clear.",
        reply=f"\"{task.title}\" is still open: I couldn't tell that's the one you meant. "
        "Is it done?",
        refused=naming.NOT_NAMED,
    )


class _Titled(Protocol):
    @property
    def title(self) -> str: ...


def meant_instead[TitledT: _Titled](
    title: str, others: Sequence[TitledT], request: str, said_before: str = ""
) -> TitledT | None:
    """Another open task the conversation names, when it names nothing of this one ("We
    contacted Erin's parents" marked the bins done, 2026-10-29). A short answer ("Yes please")
    is read with what Themi asked before it (#92). Just "done" names nothing: no check."""
    texts = [request]
    if answers(request):  # F65b: "Yes, that one's done, but …" too
        texts.append(said_before)
    for said in texts:
        if words_in_common(said, title):
            return None
        scored = [(words_in_common(said, t.title), t) for t in others]
        best = max(scored, key=lambda pair: pair[0], default=None)
        if best is not None and best[0] >= 2:
            return best[1]
        if best is not None and best[0]:
            return None  # a word of another's isn't enough to go on
    return None


@tool(
    "cancel_task",
    "Take a task off the list when it no longer needs doing (not when it's done).",
    {"task_id": {"type": "integer"}},
)
async def cancel_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    try:
        task = _board(ctx).get(args["task_id"])
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    _not_settled(task)
    await _check_meant(ctx, task, "Not taken off")
    return await _board(ctx).cancel(task.id, ctx.member, interactive=True)


@tool(
    "reschedule_task",
    "Change when a task is due: its day, its time, or both ('make it Friday at 1pm', 'earlier on "
    "Friday', 'at 2 and 3 tomorrow'), or take its date away. For a repeating chore, a time "
    "changes every round ('the bedtime pill at 9pm, never before'); never make a second task for "
    "it. due_date: YYYY-MM-DD, '' to keep it, 'none' to take it away. Read the day from the whole "
    "conversation: 'tomorrow' or 'Friday' said earlier still counts. due_time and from_time: "
    "HH:MM (24-hour) as for create_task, '' to keep, 'none' to clear. Anything put off earlier "
    "then waits for the new day and time.",
    {
        "task_id": {"type": "integer"},
        "due_date": {"type": "string"},
        "due_time": {"type": "string"},
        "from_time": {"type": "string"},
    },
)
async def reschedule_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    board = _board(ctx)
    try:
        task = board.get(args["task_id"])
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    _not_settled(task)
    await _check_meant(ctx, task, "Not changed")
    said = str(args["due_date"]).strip().lower()
    try:
        today = board.today()
        due = task.due_on if not said else None if said == "none" else day_arg(said, today)
        due_time = _time_arg(args["due_time"])
        from_time = _time_arg(args["from_time"])
    except ValueError as exc:
        raise ToolFailed("Not changed: dates look like 2026-11-03, and times like 14:30.") from exc
    if said and due == task.due_on and isinstance(due_time, Keep) and isinstance(from_time, Keep):
        return (  # bug #84: green tea was due Friday already, and the reply said it moved
            f"{task.title} is already due {board.when_words(task)}; nothing changed. Say so, "
            "rather than that it moved."
        )
    if due is None and said != "none":
        due = board.today() if not isinstance(due_time, Keep) else None  # a time: today
    try:
        return await board.reschedule(
            task.id, due, due_time=due_time, from_time=from_time, interactive=True
        )
    except ValueError as exc:
        raise ToolFailed(f"Not changed: {exc}.") from exc


def day_arg(text: str, today: date) -> date:
    """A date the model gave, YYYY-MM-DD. A past year is this year's, or next year's once
    that day has gone: nothing is due years ago ("Friday" became 2020-10-30, #84)."""
    day = date.fromisoformat(text)
    if day.year < today.year:
        day = day.replace(year=today.year, day=min(day.day, 28) if day.month == 2 else day.day)
        if day < today:
            day = day.replace(year=today.year + 1)
    return day


def _time_arg(value: Any) -> time | Keep | None:
    text = str(value).strip().lower()
    if not text:
        return KEEP
    return None if text == "none" else time.fromisoformat(text)


@tool(
    "snooze_task",
    "Put a task off when someone wants it later: until a time they gave ('I'll do it "
    "tonight around 9': until 21:00; HH:MM, 24-hour), on the day they gave ('tomorrow "
    "afternoon': day tomorrow's YYYY-MM-DD, until 14:00; a day alone is its morning), or "
    "for a few hours (both ''). With no day, the time is today's, or tomorrow's if that's "
    "passed. No nudge or reminder comes before then. Also for a nudge later today about a "
    "task they already have ('prompt me to run at 2pm': until 14:00): never a calendar "
    "block. A new due date or time for it is reschedule_task; a repeating chore's round "
    "that won't be today ('no run today') is skip_round.",
    {"task_id": {"type": "integer"}, "until": {"type": "string"}, "day": {"type": "string"}},
)
async def snooze_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    board = _board(ctx)
    tz = board.tz()
    now = clock.now().astimezone(tz)
    said, day = str(args["until"]).strip(), str(args["day"]).strip()
    until = None
    try:
        at = time.fromisoformat(said) if said else time(9) if day else None
        on = day_arg(day, now.date()) if day else now.date()
    except ValueError as exc:
        raise ToolFailed("Times look like 21:00, and days like 2026-11-03.") from exc
    if at is not None:  # bug #104: "tomorrow afternoon" waited for 2 pm that day
        until = datetime(on.year, on.month, on.day, at.hour, at.minute, tzinfo=tz)
        if until <= now and not day:
            until += timedelta(days=1)
        elif until <= now:
            raise ToolFailed("That time has passed; ask when they'd like it.")
    try:
        _not_settled(board.get(args["task_id"]))
        text = board.snooze(args["task_id"], until=until, by=ctx.member)
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    if await board.ask_week_amount(board.get(args["task_id"]), ctx.member, ctx.request_text):
        text += (
            " They named an amount that isn't this week's plan, and were asked which to keep "
            "(buttons). Don't ask again or change the plan."
        )
    return text


@tool(
    "skip_round",
    "A repeating chore's round won't happen today ('no run today', 'not today, maybe "
    "tomorrow or Sunday', 'skip the run till Tuesday'): it moves to the next day it can be, "
    "rest days kept, or to the day they named. Nothing counts as missed. day: YYYY-MM-DD "
    "they named, or '' for the next day it can be. A one-off is reschedule_task; a nudge "
    "later today is snooze_task.",
    {"task_id": {"type": "integer"}, "day": {"type": "string"}},
)
async def skip_round(ctx: ToolContext, args: dict[str, Any]) -> DoneLine:
    board = _board(ctx)
    said = str(args.get("day") or "").strip()
    try:
        _not_settled(board.get(int(args["task_id"])))
        day = day_arg(said, board.today()) if said else None
        text = await board.skip_round(int(args["task_id"]), ctx.member, day, interactive=True)
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    except ValueError as exc:
        raise ToolFailed(f"Not moved: {exc}.") from exc
    ctx.tasks.append(int(args["task_id"]))
    task = board.get(int(args["task_id"]))
    asked = await board.ask_week_amount(task, ctx.member, ctx.request_text)
    return DoneLine(text, asked=_named(ctx, task.title) and not asked)


def _named(ctx: ToolContext, title: str) -> bool:
    """F34c: they named the round's task ("no run today" for "Go for a run"), so the move
    is what they asked for, and its line is the reply."""
    from themi.standard.lists import name_key  # lists builds its tools from tools.py

    said = name_key(ctx.request_text).split()
    keys = [w for w in name_key(title).split() if len(w) > 2 and w not in {"for", "the", "and"}]
    return any(s.startswith(k) for k in keys for s in said)


@tool(
    "set_task_plan",
    "Give a task an amount that steps up week by week, or stop it. plan is a short phrase: "
    "'1.3 miles, then 1.5, then up 0.25 a week, on Tuesdays', '20 minutes, up 5 a week up to "
    "45 minutes', '2 km, starting 2 Nov, on Mondays'; empty to stop. Its nudges then say the "
    "week's amount ('Go for a run (1.5 miles this week)'). For training plans and the like, "
    "not one-off numbers (those are part of the title or a step). Themi reads the saved plan "
    "back to them itself.",
    {"task_id": {"type": "integer"}, "plan": {"type": "string"}},
)
async def set_task_plan(ctx: ToolContext, args: dict[str, Any]) -> str:
    board = _board(ctx)
    phrase = args["plan"].strip()
    try:
        plan = parse_plan(phrase, board.today()) if phrase else None
        task = board.set_progression(args["task_id"], ctx.member, plan)
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    except PermissionDenied as exc:
        raise ToolFailed("That task isn't theirs to change.") from exc
    except ValueError as exc:  # ProgressionError included: its message has an example
        raise ToolFailed(str(exc)) from exc
    if task.progression is None:
        return f"Task {task.id} ({task.title}) has no plan any more."
    # The read-back is built here from what was stored, and sent as it is.
    text = f"Saved for {task.title}: {plan_read_back(task.progression)}."
    week = task.progression.words_on(board.today())
    text += f" Now: {week}." if week else ""
    await ctx.services.outbox.send(ctx.member, text, priority=Priority.REPLY)
    return (
        f"Task {task.id} ({task.title}) has its plan, and it was read back to them already, "
        f'word for word: "{text}". Don\'t restate it; a short acknowledgement is enough, or '
        "ask if anything sounds wrong. If they asked for something that read-back doesn't "
        "show, say which part isn't set up and keep it with remember_fact."
    )


@tool(
    "set_task_medicine",
    "Mark a task as a medicine (or not) when they say so ('item 3 is my thyroid medicine'). "
    "A medicine's nudge asks 'Taken already?' with a Not sure button, and a 'not sure' never "
    "makes it done. Tasks whose titles name a pill, meds or a dose are marked already.",
    {"task_id": {"type": "integer"}, "medicine": {"type": "boolean"}},
)
async def set_task_medicine(ctx: ToolContext, args: dict[str, Any]) -> str:
    board = _board(ctx)
    try:
        task = board.get(args["task_id"])
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    board.db.execute(
        "UPDATE tasks SET medicine = ? WHERE id = ?", (int(bool(args["medicine"])), task.id)
    )
    return f"{task.title}: {'a medicine' if args['medicine'] else 'not a medicine'}."


# CR8a: the system prompt's rules about this module's feature.
PROMPT_RULES = (
    PromptFragment(
        "tasks.i-m-too-tired",
        "speak",
        60,
        """\
- "I'm too tired tonight" (or done for the day): say that's fine, and offer to let what's
  still open today wait until tomorrow (reschedule_task, only once they say yes). Never
  answer it with a chore.""",
    ),
    PromptFragment(
        "tasks.call-tasks-by-their",
        "speak",
        100,
        """\
- Call tasks by their names, in quotes ('"Clean the bird cage" is done'), never by their
  numbers: the numbers are only for the tools. A name in quotes never reads as an order.""",
    ),
    PromptFragment(
        "tasks.medicines-a-critical-family",
        "speak",
        120,
        """\
- Medicines (a CRITICAL family rule): Never tell anyone to take a dose, and give no dose
  advice of your own. When someone isn't sure whether they took one, say the safe way is no
  second dose until they've checked, or until their doctor or pharmacist says, and leave
  it open (never mark it done). General information about a medicine always ends with
  "check with your doctor or pharmacist".""",
    ),
    PromptFragment(  # CV1: the sidecar's rules, now the agent's (Erin's #291, #294, #278)
        "tasks.said-in-passing",
        "act",
        25,
        """\
- A job someone says needs doing is a task, said as a request or not ("at some point we
  need to clean the garage", "we'll need to do laundry soon ish", "the car needs gas", "I
  want someone to print some line art for me"): create_task, then say it's there. "We" or
  "us" is all of them (assign_to "both"); "someone … for me" is for the others
  ("someone else"), with what it's for in the title; a job they say another person
  needs to do ("Eli will need to ask the landlord about it") is that person's, with the
  details in its steps. A vague when ("at some point", "soon ish", "soon") is no due date.
  When it matches an open task, that task is the one, not a new one: said to be running
  out or urgent ("Biscuit is basically out of food" with "Refill Biscuit's feeder" open),
  it's reschedule_task to today and set_task_importance high. Never a task for
  venting about a feeling ("the garage is such a mess, ugh"), a wish about the world ("I
  wish the dishes did themselves"), a hypothetical, a "someday" dream ("I should really
  clean the garage someday"), or something already done ("took the car in for its oil change,
  finally"). A hypothetical ("if we ever move we'd have to repaint") isn't a fact to keep
  either, and spam or a joke they show you is nothing to act on: no task, fact or rule.
  Something they say they need or would like to buy goes on Things to Buy.""",
    ),
    PromptFragment(
        "tasks.say-who-has-a",
        "act",
        30,
        """\
- Say who has a task just as the tool's result does: one on several lists is never one
  person's, and a task goes to someone else only when a tool's result says it did.""",
    ),
    PromptFragment(
        "tasks.task-nudges-are-worded",
        "act",
        100,
        """\
- Task nudges are worded by Themi itself, not by rules: each opens with a label ("Due
  today:", "Due Sunday:", "To do:", or "Check-in:" for a task made with check_in). Say so
  rather than proposing a rule about how nudges start.""",
    ),
    PromptFragment(
        "tasks.urgent-and-important-are",
        "act",
        190,
        """\
- Urgent and important are two things: urgent is a due date that's soon, important is a
  task's importance (consequences if it's never done). When asked what to do next,
  suggest urgent and important first, then urgent, then important; say it in words.""",
    ),
    PromptFragment(
        "tasks.an-amount-that-steps",
        "act",
        240,
        """\
- An amount that steps up week by week on a task ("1.3 miles, then 1.5, then up 0.25 a
  week") is set_task_plan, so its nudges say the week's amount; not a note.""",
    ),
)


class TasksModule(Module):
    """The task board: tasks, chores, schedules and check-ins."""

    name = "tasks"
    message_kinds = (TASK_MESSAGE, TASK_SUMMARY_MESSAGE)
    title = "Tasks and chores"
    group = TASKS
    icon = icons.TASKS
    actions = ("chore_step_up",)
    own_screen_only = ("chore_step_up",)  # CH4
    summary = "The task board: tasks, chores, schedules and check-ins."
    outside = STAYS_HOME
    sample = (
        SampleLine("at some point we need to spray the roses", me=True),
        SampleLine('Added "Spray the roses", with no date. Want one?'),
        SampleLine("Saturday", me=True),
        SampleLine("Spray the roses is now due Saturday."),
    )
    tool_groups = (groups.SCHEDULES, groups.TASK_PICTURES)
    preferences = TasksPreferences
    migrations = Path(__file__).parent / "tasks_schema"
    ownership = own.tables({"task_people": own.member_via("tasks", "task_id")})
    optional = ("pictures",)  # F43a: the to-dos in a picture, when pictures are looked at

    def install(self, ctx: ModuleContext) -> None:
        from themi.modules.web import MenuEntry
        from themi.web import task_pages, week_pages

        ctx.prompt(*PROMPT_RULES)
        db = ctx.services.store.db
        ctx.services.medicine_people.append(  # TP4
            lambda: [
                str(r["name"])
                for r in db.query(
                    "SELECT DISTINCT m.name FROM tasks t JOIN members m ON m.id = t.assignee "
                    "WHERE t.medicine = 1 AND t.status IN ('open', 'snoozed') ORDER BY m.name"
                )
            ]
        )
        ctx.services.energy.declare_input(*THINGS_DONE)  # EM3: its `done` signals
        ctx.dashboard_panel(  # WS2: on the left, with what needs you
            "dashboard/tasks.html", 20, values=task_pages.home_panel(ctx.services), side="left"
        )
        ctx.web(
            task_pages.routes,
            MenuEntry("/tasks", "Tasks", "Everything to do", 20, icons.TASKS, main=True),
        )
        ctx.web(
            week_pages.routes,
            MenuEntry(
                "/week",
                "My week",
                "How Themi sees your week",
                20,
                icons.WEEK,
                bar_label="Week",
            ),
        )
        board = ctx.provide(
            TaskBoard(ctx.services, Matcher(ctx.services.store, ctx.get(EnergyModel)))
        )
        board.install()
        if PICTURES in ctx.services.capabilities:
            from themi.standard.task_pictures import tasks_from_picture

            ctx.tool(tasks_from_picture)  # F43a
        ctx.periodic("tasks.resurface", timedelta(minutes=15), board.resurface)
        ctx.periodic("tasks.schedules", timedelta(hours=1), board.check_schedules)
