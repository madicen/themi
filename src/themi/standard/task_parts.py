"""A task's steps split into tasks of their own (F26c, Michael's idea #142).

"Split Merlin's cat box up", "I'll do the first part", "give her the last step":
`split_task` turns every step of a one-off task into a task of its own, a part. The steps
they name go to whoever they say ('me', the partner, either of you: whoever has room);
the rest stay with the task's assignee. A due date they give is the part's; otherwise
each part keeps the task's.

- Each part is a task in its own right: on the lists and displays, nudged, counted for
  capacity and in "too much today" (O1a), so a low-energy day can offer just one part.
- The original stays as the parent, off every list and display while its parts stand in
  for it (set aside on the task board, so every query of open tasks leaves it out, and
  `off_displays`). Each part says where it
  stands ("part 2 of 3 of Split Merlin's cat box; 1 of 3 parts done").
- When the last part is settled, the parent is checked off on its own: done if any part
  was done, taken off the list if every part was.
- A repeating chore's steps aren't split (its schedule is its own): refused, saying so.
- `unsplit_task` puts it back together (F44d): the open parts are taken off quietly, and
  the parent is back on the lists and displays with its own title and steps.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from themi import clock
from themi.accounts import Member, NotFound
from themi.core import groups, keys
from themi.core.tools import ToolContext, ToolDeclined, ToolFailed, tool
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import Module, ModuleContext
from themi.modules.groups import TASKS
from themi.standard.tasks import Task, TaskBoard, TaskChange, top_steps

log = logging.getLogger(__name__)

MAX_TITLE = 120
SPLIT = "SELECT parent_id FROM task_parts"  # tasks whose parts stand in for them
WHO = ("me", "partner", "either", "")


@dataclass(frozen=True)
class Part:
    step: int  # 1-based, as people count
    who: str  # 'me', 'partner', 'either' or '' (the task's assignee)
    due_on: date | None


def part_title(parent: str, step: str) -> str:
    """ "Split Merlin's cat box: Scoop the old litter", so each part reads on its own (a
    display shows titles alone)."""
    return f"{parent}: {step}"[:MAX_TITLE]


def part_effort(effort: int, parts: int) -> int:
    return max(1, round(effort / parts))


class TaskParts:
    def __init__(self, board: TaskBoard) -> None:
        self.board = board
        self.services = board.services
        self.store = board.store
        self.db = board.db

    def install(self) -> None:
        self.services.provide(keys.task_parts, self)
        self.board.change_listeners.append(self._changed)
        self.board.display_notes.append(self.note)
        self.board.set_aside.append(SPLIT)  # the parts stand in for it
        self.board.rename_checks.append(self._not_the_parents_title)

    # ----- reading ------------------------------------------------------------------

    def parts(self, parent_id: int) -> list[Task]:
        rows = self.db.query(
            "SELECT task_id FROM task_parts WHERE parent_id = ? ORDER BY position", (parent_id,)
        )
        return [self.board.get(r["task_id"]) for r in rows]

    def parent_of(self, task_id: int) -> Task | None:
        parent = self.db.scalar("SELECT parent_id FROM task_parts WHERE task_id = ?", (task_id,))
        return self.board.get(parent) if parent is not None else None

    def progress(self, parent_id: int) -> tuple[int, int]:
        """(parts done, parts in all)."""
        parts = self.parts(parent_id)
        return sum(p.status == "done" for p in parts), len(parts)

    def note(self, task: Task) -> str | None:
        """A part's place, for the open items and the website: "Part 2 of 3 of Split
        Merlin's cat box; 1 of 3 parts done." """
        row = self.db.one(
            "SELECT parent_id, position FROM task_parts WHERE task_id = ?", (task.id,)
        )
        if row is None:
            return None
        parent = self.board.get(row["parent_id"])
        done, total = self.progress(parent.id)
        return f"Part {row['position']} of {total} of {parent.title}; {done} of {total} parts done."

    # ----- splitting ----------------------------------------------------------------

    async def split(self, task: Task, by: Member, chosen: list[Part]) -> list[Task]:
        """Every step becomes a part: the chosen ones as they say, the rest staying with
        the task's assignee. ToolDeclined says why it can't be."""
        if task.status not in ("open", "snoozed"):
            raise ToolDeclined(f"{task.title} is settled already; there's nothing to split.")
        if task.repeats:
            raise ToolDeclined(
                f"{task.title} repeats, and a repeating chore's steps aren't split: its "
                "schedule is its own. Nothing was changed."
            )
        if self.parts(task.id):
            raise ToolDeclined(f"{task.title} is split already. Nothing was changed.")
        if self.parent_of(task.id) is not None:
            raise ToolDeclined(f"{task.title} is a part already. Nothing was changed.")
        tops = top_steps(task.steps)  # F62c: a step goes with its sub-steps
        if len(tops) < 2:
            raise ToolDeclined(
                f"{task.title} has {'one step' if tops else 'no steps'}, so there's "
                "nothing to split. Nothing was changed."
            )
        by_step: dict[int, Part] = {}
        for part in chosen:
            if not 1 <= part.step <= len(tops):
                raise ToolFailed(
                    f"{task.title} has {len(tops)} steps; there's no step {part.step}."
                )
            if part.who not in WHO:
                raise ToolFailed(f"who is one of {', '.join(repr(w) for w in WHO)}.")
            by_step[part.step] = part
        made = []
        for number, (step, subs) in enumerate(tops, start=1):
            part = by_step.get(number, Part(number, "", None))
            made.append(await self._make(task, by, number, step, part, subs))
        self.db.execute("UPDATE tasks SET off_displays = 1 WHERE id = ?", (task.id,))
        if task.status == "snoozed":
            self.db.execute(
                "UPDATE tasks SET status = 'open', snoozed_until = NULL WHERE id = ?", (task.id,)
            )
        self.board.withdraw_prompt(task)
        await self.board._changed(self.board.get(task.id), "split", True)
        return made

    async def _make(
        self, parent: Task, by: Member, number: int, step: str, part: Part,
        subs: Sequence[str] = (),
    ) -> Task:  # fmt: skip
        assignee = self._assignee(parent, by, part.who)
        # F66d, bug #292: a part left with the task ('') of a task on both lists is too
        together = part.who == "" and (parent.shared or parent.either)
        made = await self.board.create(
            by,
            part_title(parent.title, step),
            parent.kind,
            part_effort(parent.effort, len(top_steps(parent.steps))),
            part.due_on or parent.due_on,
            interactive=True,
            assignee=assignee,
            due_time=parent.due_time if part.due_on is None else None,
            importance=parent.importance,
            steps=subs,  # F62c: the step's sub-steps are the part's own steps
            nudge=not together,
        )
        if together:
            self.db.execute(
                "UPDATE tasks SET either = ?, shared = ? WHERE id = ?",
                (int(parent.either), int(parent.shared), made.id),
            )
            made = self.board.get(made.id)
        self.db.execute(
            "INSERT INTO task_parts (task_id, parent_id, position) VALUES (?, ?, ?)",
            (made.id, parent.id, number),
        )
        return made

    def _assignee(self, parent: Task, by: Member, who: str) -> Member | None:
        """None lets matching decide (either of you: whoever has room)."""
        if who == "me":
            return by
        if who == "partner":
            others = [m for m in self.store.list_members() if m.id != by.id]
            if len(others) != 1:
                raise ToolFailed("Name who should do it; 'partner' fits a household of two.")
            return others[0]
        if who == "either" or parent.assignee is None:
            return None
        return self.store.get_member(parent.assignee)

    # ----- putting back together (F44d) ---------------------------------------------

    async def unsplit(self, task: Task, by: Member) -> tuple[Task, list[str]]:
        """The reverse of `split`, given the task or any of its parts: its open parts are
        cancelled quietly, the split is forgotten, and the task is back on the lists and
        displays with its own title and steps. Returns it and the steps done already.
        ToolDeclined says why it can't be."""
        parent = self.parent_of(task.id) or task
        parts = self.parts(parent.id)
        if not parts:
            raise ToolDeclined(f"{parent.title} isn't split. Nothing was changed.")
        if parent.status not in ("open", "snoozed"):
            raise ToolDeclined(f"{parent.title} is finished already. Nothing was changed.")
        positions = {
            r["task_id"]: r["position"]
            for r in self.db.query(
                "SELECT task_id, position FROM task_parts WHERE parent_id = ?", (parent.id,)
            )
        }
        # The split goes first, so a part's cancelling doesn't settle the parent (`_changed`).
        self.db.execute("DELETE FROM task_parts WHERE parent_id = ?", (parent.id,))
        self.db.execute("UPDATE tasks SET off_displays = 0 WHERE id = ?", (parent.id,))
        done = []
        for part in parts:
            if part.status in ("open", "snoozed"):
                await self.board.cancel(part.id, by)  # quietly: no "Taken off the list"
            elif part.status == "done":
                done.append(self._step_of(parent, part, positions.get(part.id)))
        back = self.board.get(parent.id)
        await self.board.prompt(back)  # its nudge was withdrawn at the split
        await self.board._changed(back, "edited", True)
        return back, done

    def _step_of(self, parent: Task, part: Task, position: int | None) -> str:
        tops = top_steps(parent.steps)
        if position is not None and 1 <= position <= len(tops):
            return tops[position - 1][0]
        return part.title.removeprefix(f"{parent.title}: ")

    def _not_the_parents_title(self, task: Task, title: str) -> None:
        """Michael's improvised merge (2026-11-14): a part renamed to its parent's title
        isn't the task again; `unsplit_task` is."""
        parent = self.parent_of(task.id)
        if parent is not None and _same(title, parent.title):
            raise ToolFailed(
                f"That's a part of {parent.title}; use unsplit_task to make it one task "
                "again. Nothing was changed."
            )

    # ----- settling -----------------------------------------------------------------

    async def _changed(self, task: Task, change: TaskChange, interactive: bool) -> None:
        if change not in ("done", "cancelled"):
            return
        parent = self.parent_of(task.id)
        if parent is None or parent.status not in ("open", "snoozed"):
            return
        parts = self.parts(parent.id)
        if any(p.status in ("open", "snoozed") for p in parts):
            return
        if any(p.status == "done" for p in parts):
            self.db.execute(
                "UPDATE tasks SET status = 'done', completed_at = ? WHERE id = ?",
                (to_utc_iso(clock.now()), parent.id),
            )
            await self.board._changed(self.board.get(parent.id), "done", interactive)
        else:
            await self.board.cancel(parent.id, self._settler(task), interactive=interactive)

    def _settler(self, task: Task) -> Member:
        if task.assignee is not None:
            return self.store.get_member(task.assignee)
        return next(m for m in self.store.list_members() if m.is_admin)


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()).rstrip(".").casefold() == " ".join(b.split()).rstrip(".").casefold()


def _parts_of(args: dict[str, Any]) -> list[Part]:
    chosen = []
    for item in args.get("parts") or []:
        due = str(item.get("due") or "").strip()
        try:
            due_on = date.fromisoformat(due) if due else None
        except ValueError as exc:
            raise ToolFailed(f"'{due}' isn't a date like 2026-11-10.") from exc
        chosen.append(Part(int(item.get("step") or 0), str(item.get("who") or ""), due_on))
    return chosen


@tool(
    "split_task",
    "Split a one-off task's steps into tasks of their own, which can be done apart or by "
    "different people ('split the cat box up', 'I'll do the first part', 'give her the last "
    "step'). Every step becomes a part; parts: only the steps they named, each with who "
    "('me', 'partner', 'either' for whoever has room, '' to stay with the task's assignee) "
    "and due ('YYYY-MM-DD' or '' for the task's). The task is checked off when its last part "
    "is. Not for a repeating chore.",
    {
        "task_id": {"type": "integer"},
        "parts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "step": {"type": "integer", "description": "1 for the first step"},
                    "who": {"type": "string", "enum": list(WHO)},
                    "due": {"type": "string"},
                },
                "required": ["step", "who", "due"],
            },
        },
    },
)
async def split_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    parts = ctx.services.maybe(keys.task_parts)
    assert parts is not None
    try:
        task = parts.board.get(int(args["task_id"]))
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    made = await parts.split(task, ctx.member, _parts_of(args))
    names = {m.id: m.name for m in ctx.services.store.list_members()}

    def whose(p: Task) -> str:
        if p.shared:
            return "on both lists"
        name = names.get(p.assignee or 0, "nobody yet")
        return f"{name}, the person asking" if p.assignee == ctx.member.id else name

    lines = [
        f"- {p.title} ({whose(p)}{', due ' + p.due_on.isoformat() if p.due_on else ''})"
        for p in made
    ]
    holders = {whose(p) for p in made}
    if len(holders) == 1:  # F66d, bug #292: said in a form the reply can't get wrong
        every = "Both parts" if len(made) == 2 else f"All {len(made)} parts"
        (held,) = holders
        place = "are on both lists" if held == "on both lists" else f"are {held.split(',')[0]}'s"
        summary = f"\n{every} {place}. Say exactly that."
    else:
        summary = "\nSay who has which part, briefly, as above."
    return (
        f"Split {task.title} into {len(made)} parts, each a task of its own:\n"
        + "\n".join(lines)
        + summary
        + "\nIt's checked off when the last part is done."
        + "\nThey can be put back together with unsplit_task."
    )


@tool(
    "unsplit_task",
    "Put a split task back together, as one task with its steps again ('put it back "
    "together', 'recombine them', 'merge the parts back', 'make them one task again', 'as "
    "steps again'). task_id: the task or any of its parts. Its open parts are taken off; "
    "parts done already stay done.",
    {"task_id": {"type": "integer"}},
)
async def unsplit_task(ctx: ToolContext, args: dict[str, Any]) -> str:
    parts = ctx.services.maybe(keys.task_parts)
    assert parts is not None
    try:
        task = parts.board.get(int(args["task_id"]))
    except NotFound as exc:
        raise ToolFailed("There's no task with that number.") from exc
    back, done = await parts.unsplit(task, ctx.member)
    ctx.tasks.append(back.id)
    steps = "; ".join(back.steps) if back.steps else "none"
    done_words = (
        f" {'; '.join(done)} {'was' if len(done) == 1 else 'were'} done already (the step stays)."
        if done
        else ""
    )
    return (
        f"Task {back.id} is one task again: {back.title}. Steps: {steps}.{done_words}\n"
        "Say it's one task again, in one line."
    )


class TaskPartsModule(Module):
    """F26c: a task's steps split into tasks of their own."""

    name = "task_parts"
    title = "Task parts"
    group = TASKS
    summary = "Splits a task's steps into tasks of their own, to share or spread out."
    requires = ("tasks",)
    migrations = Path(__file__).parent / "task_parts_schema"
    ownership = own.tables(  # MG1
        {
            "task_parts": own.member_via("tasks", "task_id"),
        }
    )
    tool_groups = (groups.SCHEDULES,)

    def install(self, ctx: ModuleContext) -> None:
        ctx.provide(TaskParts(ctx.get(TaskBoard))).install()
        ctx.tool(split_task)
        ctx.tool(unsplit_task)
