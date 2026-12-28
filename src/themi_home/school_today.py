"""KT1: "What's on Allie's day?" in a parent's chat: her events, her jobs due, her reminders
and her activities today, as her parents may see them. A Tween's "just me" things aren't in
it at all: no item, no count, no hint that any exist. "Me and my parents" and "family" are.
"""

from __future__ import annotations

from typing import Any

from themi import region
from themi.accounts import Child
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi_home import keys
from themi_home.privacy_scope import PARENTS
from themi_home.school import SchoolJobs


def her_today(jobs: SchoolJobs, child: Child, audience: str = PARENTS) -> str:
    """Her day in plain lines, as `audience` may see it."""
    board = jobs.board()
    today = jobs.today()
    lines: list[str] = []
    reader = jobs.services.maybe(keys.calendars)
    if reader is not None:
        from datetime import datetime, time, timedelta

        start = datetime.combine(today, time(0), jobs.zone())
        seen: set[str] = set()
        for member in jobs.children.guardians(child.id):
            for entry in reader.entries(member, start, start + timedelta(days=1)):
                if jobs.is_hers(child, entry.title, entry.location) and entry.title not in seen:
                    seen.add(entry.title)
                    at = entry.starts_at.astimezone(jobs.zone())
                    when = "" if entry.all_day else f" at {region.clock(at).upper()}"
                    lines.append(f"{entry.title}{when.lower()}")
    task_ids = [j.task_id for j in jobs.jobs(child.id)]
    if jobs.talk is not None:
        task_ids += jobs.talk.picks(child.id, audience)
    due = []
    for task_id in task_ids:
        task = board.get(task_id)
        if task is not None and task.status == "open" and task.due_on and task.due_on <= today:
            due.append(task.title)
    if due:
        lines.append(child.spoken("Her jobs: ") + ", ".join(due))
    if jobs.reminders is not None:
        mine = jobs.reminders.today(child.id, audience)
        if mine:
            lines.append(child.spoken("Reminders she set: ") + ", ".join(r.words for r in mine))
    if jobs.lists is not None:  # KT2: the lists she shares with them
        for found in jobs.lists.lists(child.id, audience):
            items = ", ".join(found.items) or "nothing on it yet"
            lines.append(f"{child.their.capitalize()} {found.name} list: {items}")
    if jobs.dinner is not None and (dinner := jobs.dinner.for_parents(child)):
        lines.append(dinner)  # KT7
    if jobs.money is not None and (jar := jobs.money.for_parents(child, audience)):
        lines.append(jar)  # KT8
    if not lines:
        return f"Nothing on {child.called}'s day that I can see."
    return f"{child.called} today:\n" + "\n".join(f"- {line}" for line in lines)


@tool(
    "child_today",
    "What's on a school-age or tween child's day today, for a guardian: the events, the jobs due "
    "and the reminders the child shares. child: the name or ''.",
    {"child": {"type": "string"}},
)
async def child_today(ctx: ToolContext, args: dict[str, Any]) -> str:
    jobs: SchoolJobs | None = ctx.services.maybe(keys.school_jobs)
    if jobs is None:
        raise ToolFailed("The School age module isn't on.")
    mine = [c for c in jobs.school_age() if jobs.children.can_act_for(ctx.member.id, c.id)]
    if not mine:
        raise ToolFailed("No child of theirs is in the School age or Tween stage.")
    said = " ".join(str(args.get("child", "")).split()).casefold()
    if said and said not in ("she", "her", "he", "him", "they", "them"):
        found = [c for c in mine if said in (c.name.casefold(), c.called.casefold())]
        if not found:
            raise ToolFailed(f"None of their school-age children is called {args['child']}.")
        mine = found
    if len(mine) > 1:
        names = " or ".join(c.called for c in mine)
        raise ToolAsks(f"Ask which child ({names}).", f"Which one: {names}?")
    return her_today(jobs, mine[0])
