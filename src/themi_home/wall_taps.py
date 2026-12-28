"""WL4: ticking things off on the wall, and the changes made in its views."""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Member
from themi.autonomy import ExecutionContext
from themi.standard.lists import THINGS_TO_BUY
from themi_home import keys

if TYPE_CHECKING:
    from themi.core.services import Services

TAP = "wall_tap"  # WL4: the category and executor of a tick on the wall
WHERE = "on the wall"  # as praise says it ("Ticked off on the wall: ...")


class WallTaps:
    """A tap's change, run by the trust tiers (`wall_tap`, automatic: the person's own
    decision), as the person it was for. Payload: the item's key, who, and ticked or not."""

    def __init__(self, services: Services) -> None:
        self.services = services

    async def execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        by = self.services.store.get_member(int(payload["by"]))
        if "op" in payload:  # WL5b: a change made in a List view
            return await self._change(payload, by)
        key, done = str(payload["key"]), bool(payload["done"])
        kind, _, rest = key.partition("-")
        if kind == "task":
            board = self.services.get(keys.taskboard)
            if done:
                task = board.get(int(rest))
                due = task.due_on
                if (
                    task.check_in
                    and task.repeats
                    and due is not None
                    and due > board.doer_today(task)
                ):  # F114a (Michael, 2026-12-27): only today's is ticked, never a later round
                    return f"{task.title} isn't due today."
                return await board.complete(task.id, by, ticked_on=WHERE)
            task = await board.reopen(int(rest))
            return f"{task.title} is open again."
        if kind == "late":  # F65m: a last-chance chore, for the round that ended that day
            task_id, _, day = rest.partition("-")
            if not done:
                return "That round is done."
            board = self.services.get(keys.taskboard)
            return await board.complete(
                int(task_id), by, ticked_on=WHERE, for_day=date.fromisoformat(day)
            )
        if kind == "step":
            routines = self.services.get(keys.routines)
            item_id, _, day = rest.partition("-")
            item = routines.item(int(item_id))
            if item is None:
                return "That step isn't in the routine any more."
            if done:
                routines.tick(item, date.fromisoformat(day))
                return f"Ticked {item.title}."
            routines.untick(item, date.fromisoformat(day))
            return f"Unticked {item.title}."
        raise ValueError(f"not something on the wall: {key}")

    async def _change(self, payload: dict[str, Any], by: Member) -> str:
        """Tomorrow, Next week, Give to, Make it a family to-do, Change the words, Add, and
        (on the grocery list) Bought."""
        op, text = str(payload["op"]), str(payload.get("text", "")).strip()
        if op.startswith("list_"):
            return self._list_change(op, payload, by, text)
        if op == "bought":
            groceries = self.services.get(keys.groceries)
            groceries.finish(text, "bought")
            return f"{text} is off the grocery list."
        board = self.services.get(keys.taskboard)
        if op == "add":
            owner = payload.get("owner")
            doer = self.services.store.get_member(int(owner)) if owner else by
            task = await board.create(by, text, "errand", 1, assignee=doer)
            if not owner:  # the family list
                await board.reassign(task.id, None, shared=True)
            return f"Added {task.title}."
        task_id = int(payload["task"])
        today = clock.now().astimezone(self._tz()).date()
        if op == "tomorrow":
            return await board.reschedule(task_id, today + timedelta(days=1))
        if op == "nextweek":
            return await board.reschedule(task_id, today + timedelta(days=7))
        if op == "give":
            to = self.services.store.get_member(int(payload["to"]))
            task = await board.reassign(task_id, to)
            return f"{task.title} is {to.name}'s now."
        if op == "family":
            task = await board.reassign(task_id, None, shared=True)
            return f"{task.title} is on the family list now."
        if op == "words":
            task = await board.update(task_id, by, title=text)
            return f"It reads {task.title} now."
        if op == "edit":  # F65k (idea #276): its words and its day, from its page
            return await self._edit(board, task_id, by, payload, text)
        if op == "cancel":  # F64i: dropped on Delete (the record's kept)
            return await board.cancel(task_id, by)
        if op == "restore":  # F64i: its Undo
            task = await board.restore(task_id)
            return f"{task.title} is back."
        if op == "unmove":  # F103e: a task moved to a later routine, its line's Undo
            return await self.services.get(keys.wall_routines).move_back(task_id)
        if op == "skip":  # F64i: a chore dropped on Delete, "just this time"
            return await board.skip_round(task_id, by)
        if op == "unskip":  # its Undo: the round back on the day it was
            return await board.reschedule(task_id, date.fromisoformat(str(payload["due"])))
        raise ValueError(f"not a change the wall makes: {op}")

    async def _edit(
        self, board: Any, task_id: int, by: Member, payload: dict[str, Any], text: str
    ) -> str:
        """F65k: a new title (when it differs), and a new day ("none": no date) and time
        ("none": no time); "" leaves either as it is."""
        from themi.standard.tasks import KEEP

        task = board.get(task_id)
        if text and text != task.title:
            task = await board.update(task_id, by, title=text)
        due, at = str(payload.get("due") or ""), str(payload.get("time") or "")
        if due or at:
            due_on = task.due_on if not due else None if due == "none" else date.fromisoformat(due)
            due_time: Any = KEEP if not at else None if at == "none" else time.fromisoformat(at)
            await board.reschedule(task_id, due_on, due_time=due_time)
        return f"Saved: {task.title}."

    def _list_change(self, op: str, payload: dict[str, Any], by: Member, text: str) -> str:
        """F59e: a household list's tick, put back or add, from its List view."""
        lists = self.services.get(keys.lists)
        nl = lists.get(int(payload["list"]), by)
        if nl is None:
            return "That list isn't there any more."
        if op == "list_add":
            added = lists.add(nl, [text], by)
            buying = self.services.maybe(keys.buying)
            if added and buying is not None and nl.purpose == THINGS_TO_BUY:
                buying.remember(text, kind="other")  # F80d: as buying's own add keeps it
            return f"Added {text} to {nl.name}." if added else f"{text} is on {nl.name} already."
        item = next((i for i in nl.items if i.id == int(payload["item"])), None)
        if item is None:
            return "That one isn't on the list any more."
        if op == "list_rename":  # F64g: Things to cook's Rename
            lists.rename_item(item, text)
            return f"It reads {text} now."
        if op == "list_remove":  # F64g: off the list, not made
            lists.remove(item)
            return f"Took {item.name} off {nl.name}."
        lists.tick(item, op == "list_tick", by)
        if op == "list_tick":
            return f"Ticked {item.name} off {nl.name}."
        return f"{item.name} is back on {nl.name}."

    def _tz(self) -> ZoneInfo:
        family = self.services.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")
