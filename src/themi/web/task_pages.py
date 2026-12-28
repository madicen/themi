"""Tasks: what's on your list, one row each, with Done on the row and the details on tap.

Only tasks you're doing, or ones you added for someone else, are shown; editing
follows the same rule as in chat (the person doing it, whoever added it, or an
admin), whatever a form says. Done is for the tasks shown here (or any, for an
admin), and goes the same way as Done in chat or on the wall (W2).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Member, NotFound, PermissionDenied
from themi.accounts.together import Together
from themi.core import keys
from themi.core.colours import Colours
from themi.standard import priority
from themi.standard.places import day_named
from themi.standard.praise import GROUPINGS, TasksPreferences
from themi.standard.tasks import DONE_TEXT, Task, TaskBoard
from themi.web.kit import Kit, Undo

HOME_TASKS = 5  # W2: the dashboard shows the first few, with Done

# F32a: the ways the Tasks page can group them, with the words on its chips.
KIND_HEADINGS = {
    "call": "Calls",
    "errand": "Errands",
    "physical": "Around the house",
    "text": "Messages and online",
}


def grouping_of(value: str | None) -> str:
    """A grouping the page knows; anything else is by due date."""
    return value if value in GROUPINGS else "due"


def _due_heading(task: Task, today: date) -> str:
    """WS3: by when, in five: was due, today, this week (to Sunday), later, no date."""
    if task.due_on is None:
        return "No date"
    if task.due_on < today:
        return "Was due"
    if task.due_on == today:
        return "Today"
    sunday = today + timedelta(days=6 - today.weekday())
    if task.due_on <= sunday:
        return "This week"
    return "Later"


def _your_lists(who: Together) -> str:
    """Said to the one reading: "both your lists", "all your lists", "Ada's and Cal's lists"."""
    if who.chosen or who.alone:
        return who.lists
    return "both your lists" if len(who.names) == 2 else "all your lists"


def _urgency_heading(task: Task, today: date) -> str:
    urgent, important = priority.is_urgent(task, today), priority.is_important(task)
    if urgent and important:
        return "Urgent and important"
    return "Urgent" if urgent else "Important" if important else "Neither"


def _repeats_heading(task: Task, today: date) -> str:
    if task.check_in:
        return "Check-ins"
    return "Repeating chores" if task.repeats else "One-offs"


HEADINGS: dict[str, tuple[tuple[str, ...], Callable[[Task, date], str]]] = {
    "due": (("Was due", "Today", "This week", "Later", "No date"), _due_heading),
    "urgency": (("Urgent and important", "Urgent", "Important", "Neither"), _urgency_heading),
    "kind": (
        tuple(KIND_HEADINGS.values()),
        lambda task, today: KIND_HEADINGS.get(task.kind, "Around the house"),
    ),
    "repeats": (("One-offs", "Repeating chores", "Check-ins"), _repeats_heading),
}


def group_tasks(tasks: list[Task], by: str, today: date) -> list[tuple[str, list[Task]]]:
    """The tasks under headings, in order, with empty groups left out. Within a group they
    keep the page's order (overdue first, then by due date, undated last). `none`: one
    group with no heading. Words only, never a score."""
    ordered = sorted(tasks, key=lambda t: _order(t, today))
    by = grouping_of(by)
    if by == "none":
        return [("", ordered)] if ordered else []
    headings, heading_of = HEADINGS[by]
    groups: dict[str, list[Task]] = {h: [] for h in headings}
    for task in ordered:
        groups[heading_of(task, today)].append(task)
    return [(h, found) for h, found in groups.items() if found]


def home_panel(services: Any) -> Callable[[Member], dict[str, Any]]:
    """CR17a: the dashboard's "On your list" panel: the first few, and how many there are."""
    app = SimpleNamespace(services=services, store=services.store)

    def values(member: Member) -> dict[str, Any]:
        rows = task_rows(app, member, limit=HOME_TASKS)
        total = len(services.get(keys.taskboard).open_for(member))
        return {**rows, "more_tasks": total if total > HOME_TASKS else 0}

    return values


def task_rows(app: Any, member: Member, limit: int | None = None) -> dict[str, Any]:
    """What `_task_row.html` needs: the member's tasks, overdue first, then by due date
    (undated last), and those they added for someone else. Home shows the first `limit`."""
    board: TaskBoard = app.services.maybe(keys.taskboard)
    family = app.store.get_family()
    tz = ZoneInfo(family.timezone if family else "UTC")
    today = board.today()
    mine = sorted(board.open_for(member), key=lambda t: _order(t, today))
    if limit is not None:
        mine = mine[:limit]
    added = [
        t
        for t in board.added_by(member)
        if t.assignee != member.id and t.id not in {m.id for m in mine}
    ]
    if limit is not None:
        added = []
    shown = [*mine, *added]
    parts = app.services.maybe(keys.task_parts)  # F26c: where a part stands
    members = app.store.list_members()
    colours = Colours(app.services)
    grown = [m for m in members if not m.is_child and m.id != member.id]
    return {
        # WS3: a task on both lists shows the others' initials, each in their tone
        "others": {
            t.id: [(m.name[:1], m.name, colours.of(m)) for m in grown if t.is_for(m.id)]
            for t in shown
            if t.shared or t.either
        },
        "parts": {
            t.id: note.removesuffix(".")
            for t in shown
            if parts is not None and (note := parts.note(t))
        },
        "mine": mine,
        "added": added,
        "names": {m.id: m.name for m in members},
        "runs": {
            t.id: [r for r in board.runs(t.id) if not r.missed][-5:] for t in shown if t.repeats
        },
        "upcoming": {t.id: board.next_dates(t) for t in shown if t.repeat},
        "summary": board.summary,
        "lists_of": lambda t: _your_lists(board.together(t)),
        "today": today,
        "tomorrow": today + timedelta(days=1),
        "tz": tz,
    }


def _order(task: Task, today: date) -> tuple[int, date, int]:
    if task.due_on is None:
        return (2, date.max, task.id)
    return (0 if task.due_on < today else 1, task.due_on, task.id)


SHOWN = {"all": "All", "mine": "Mine", "shared": "Shared"}  # WS3's filter
CALLS = ("call ", "phone ", "ring ")
TEXTS = ("text ", "email ", "message ", "reply ")
DAY_PHRASE = re.compile(
    r"\s*\b(?:on\s+|by\s+|this\s+|next\s+)?(today|tonight|tomorrow|tmrw|monday|tuesday|wednesday|"
    r"thursday|friday|saturday|sunday)\b",
    re.IGNORECASE,
)


def tasks_line(count: int, due_today: int) -> str:
    """ "6 on your list, 2 due today" """
    if not count:
        return "Nothing on your list."
    return f"{count} on your list" + (f", {due_today} due today" if due_today else "")


def title_without_day(text: str) -> str:
    """ "Call the vet Friday" -> "Call the vet": the day is its due date now."""
    title = DAY_PHRASE.sub("", text, count=1).strip(" ,.")
    return title[:1].upper() + title[1:] if title else text


def kind_of(title: str) -> str:
    low = title.lower() + " "
    if low.startswith(CALLS):
        return "call"
    if low.startswith(TEXTS):
        return "text"
    return "errand"


def later_until(
    when: str, day: str, today: date, summary: Any, member: Member, tz: ZoneInfo
) -> datetime | None:
    """When "put it off" puts it off to: the morning (their morning message's time, else
    8) of tomorrow, next Monday, or a day they picked after today."""
    if when == "tomorrow":
        on = today + timedelta(days=1)
    elif when == "week":
        on = today + timedelta(days=7 - today.weekday())
    else:
        try:
            on = date.fromisoformat(day)
        except ValueError:
            return None
        if on <= today:
            return None
    at = time(8)
    if summary is not None:
        from themi.standard.day_summary import DaySummaryPreferences

        at = (
            summary.services.store.preferences(member.id, DaySummaryPreferences).morning_summary
            or at
        )
    # not datetime.combine: "combine" is the energy model's word (test_architecture)
    return datetime(on.year, on.month, on.day, at.hour, at.minute, tzinfo=tz)


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def zone() -> ZoneInfo:
        family = app.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def board() -> TaskBoard:
        assert app.services.maybe(keys.taskboard) is not None
        return app.services.maybe(keys.taskboard)

    @router.get("/tasks", response_class=HTMLResponse)
    def tasks_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        rows = task_rows(app, session.member)
        asked = request.query_params.get("group")  # a shared link: shown once, not saved
        saved = app.store.preferences(session.member.id, TasksPreferences).task_grouping
        by = grouping_of(asked if asked is not None else saved)
        show = request.query_params.get("show", "all")  # WS3: Mine / Shared
        show = show if show in SHOWN else "all"
        shown = [
            t for t in rows["mine"] if show == "all" or (t.shared or t.either) == (show == "shared")
        ]
        today = rows["today"]
        due_today = sum(1 for t in rows["mine"] if t.due_on is not None and t.due_on <= today)
        return kit.with_flash(
            request,
            "tasks.html",
            session,
            **rows,
            grouping=by,
            groupings=GROUPINGS,
            groups=group_tasks(shown, by, today),
            show=show,
            shown_choices=SHOWN,
            line=tasks_line(len(rows["mine"]), due_today),
            opened=request.query_params.get("open", ""),
        )

    @router.get("/tasks/heard", response_class=HTMLResponse)
    def heard(request: Request, text: str = "") -> HTMLResponse:
        """WS3: the date Themi heard in what's typed, said before Add ("Due Fri 25 Dec")."""
        kit.current(request)
        day = day_named(text, board().today())
        words = f"Due {day:%a %-d %b}" if day else ("No date" if text.strip() else "")
        return HTMLResponse(f'<span id="heard" class="heard">{words}</span>')

    @router.post("/tasks/add")
    async def add_task(request: Request) -> Response:
        """WS3: a task of their own from the top of the page, due on the day it names."""
        session, form = await kit.checked(request)
        text = " ".join(str(form.get("text", "")).split())[:200]
        if not text:
            return kit.redirect("/tasks", "Type what the task is first.")
        today = board().today()
        day = day_named(text, today)
        title = title_without_day(text) if day else text
        task = await board().create(
            session.member, title, kind_of(title), 1, day, interactive=True, nudge=False,
            assignee=session.member,
        )  # fmt: skip
        when = f", due {day:%a %-d %b}" if day else ""
        return kit.redirect(f"/tasks#task-{task.id}", f"Added {task.title}{when}.")

    @router.post("/tasks/{task_id:int}/later")
    async def put_off(request: Request, task_id: int) -> Response:
        """WS3: put it off (as Telegram's "Later" does): tomorrow, next week or a day."""
        session, form = await kit.checked(request)
        member = session.member
        try:
            task = board().get(task_id)
        except NotFound:
            return kit.redirect("/tasks", "That task isn't there any more.")
        shown = {t.id for t in [*board().open_for(member), *board().added_by(member)]}
        if not (member.is_admin or task.id in shown):
            return kit.redirect("/tasks", "That task isn't one you can change here.")
        until = later_until(str(form.get("when", "")), str(form.get("day", "")), board().today(),
                            app.services.maybe(keys.day_summary), member, zone())  # fmt: skip
        if until is None:
            return kit.redirect(f"/tasks?open={task_id}#task-{task_id}", "Pick a day after today.")
        return kit.redirect("/tasks", board().snooze(task_id, until=until, by=member))

    @router.post("/tasks/{task_id:int}/steps/{index:int}")
    async def tick_step(request: Request, task_id: int, index: int) -> Response:
        """WS3: one of its steps ticked, or unticked, on the open row."""
        session, form = await kit.checked(request)
        member = session.member
        try:
            task = board().get(task_id)
        except NotFound:
            return kit.redirect("/tasks", "That task isn't there any more.")
        shown = {t.id for t in [*board().open_for(member), *board().added_by(member)]}
        if not (member.is_admin or task.id in shown):
            return kit.redirect("/tasks", "That task isn't one you can change here.")
        board().tick_step(task_id, index, form.get("done") == "1")
        return kit.redirect(f"/tasks?open={task_id}#task-{task_id}")

    @router.post("/tasks/grouping")
    async def save_grouping(request: Request) -> Response:
        session, form = await kit.checked(request)
        by = grouping_of(str(form.get("group", "")))
        app.store.save_preferences(
            session.member, session.member.id, TasksPreferences, task_grouping=by
        )
        return kit.redirect("/tasks")

    @router.post("/tasks/{task_id:int}/done")
    async def done(request: Request, task_id: int) -> Response:
        session, form = await kit.checked(request)
        member = session.member
        back = "/" if form.get("back") == "home" else "/tasks"
        try:
            task = board().get(task_id)
        except NotFound:
            task = None
        shown = {t.id for t in [*board().open_for(member), *board().added_by(member)]}
        undo = None
        if task is None or not (member.is_admin or task.id in shown):
            said = "That task isn't one you can mark done here."
        else:
            said = await board().complete(task.id, member, interactive=True)
            mark = board().done_mark(task.id)  # WS1: its Undo takes back this Done, no other
            where = "home" if back == "/" else "tasks"
            if mark and said.startswith(DONE_TEXT.split("{")[0]):  # done now, not before
                undo = Undo(f"/tasks/{task.id}/undo", {"mark": mark, "back": where})
        if request.headers.get("HX-Request"):
            return kit.page(
                request,
                "_task_done.html",
                title=task.title if task else "",
                said=said,
                undo=undo,
                csrf=session.csrf_token,
            )
        return kit.redirect(back, said, undo)

    @router.post("/tasks/{task_id:int}/undo")
    async def undo_done(request: Request, task_id: int) -> Response:
        """WS1: the toast's Undo after Done: the task back as it was, if nothing's changed."""
        session, form = await kit.checked(request)
        back = "/" if form.get("back") == "home" else "/tasks"
        try:
            task = board().get(task_id)
        except NotFound:
            return kit.redirect(back, "That task isn't there any more.")
        member = session.member
        mine = task.assignee in (None, member.id) or task.created_by == member.id
        mine = mine or (task.shared and task.is_for(member.id))
        if not (member.is_admin or mine):
            return kit.redirect(back, "That task isn't one you can change here.")
        said = await board().undo_done(task_id, member, str(form.get("mark", "")))
        return kit.redirect(back, said)

    @router.post("/tasks/{task_id:int}/edit")
    async def edit_task(request: Request, task_id: int) -> Response:
        session, form = await kit.checked(request)
        steps = str(form.get("steps", "")).splitlines()
        try:
            await board().update(
                task_id, session.member, title=str(form.get("title", "")), steps=steps
            )
        except (NotFound, PermissionDenied):
            return kit.redirect("/tasks", "That task isn't one you can change.")
        except ValueError as exc:
            return kit.redirect("/tasks", str(exc))
        return kit.redirect("/tasks", "Saved.")

    return router
