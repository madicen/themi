"""Burnout mode's medicines (BO1, the burnout mode audit).

A medicine is never handed to the partner and never held: it's asked about at its usual time,
in fewer words, with [Taken] [Not sure]. It has a kind of its own ("medicine"), so the burnout
pause doesn't hold it while a break, quiet hours and the rest do; the usual task nudge, its one
at a time gate and its reactions stay as they are.

When nobody answers it's asked once more (`AGAIN_AFTER`), then the partner is told
(`TELL_AFTER`; Michael, 2026-12-20), with the safe way in the words: it may already be taken.
"Not sure" is an answer. One set aside from shared displays isn't named to the partner. A
medicine on both lists isn't asked about here: the partner has its nudge already.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member, NotFound
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import COMPANY, MessageKind
from themi.channels.outbox import Priority
from themi.localtime import to_utc_iso
from themi.standard.burnout_plan import BurnoutPreferences
from themi.standard.tasks import NOT_SURE_TEXT, Task

if TYPE_CHECKING:
    from themi.standard.burnout import Burnout

log = logging.getLogger(__name__)

KIND = "medicine"
TOLD_KIND = "medicine_unanswered"
KINDS = (
    MessageKind(KIND, "capacity", held_by=("tasks", *COMPANY, "trip"), private=True),
    MessageKind(TOLD_KIND, "neither", private=True),
)
AGAIN_AFTER = timedelta(hours=1)  # Michael: first guesses, both
TELL_AFTER = timedelta(hours=2)
AFTER_STARTING = timedelta(minutes=30)  # the first reply comes alone
ASK_TEXT = "Whenever it's handy: {title}."
TOLD_TEXT = (
    "Not ticked off yet: {title} ({name}'s). It may already be taken, so it's worth checking "
    "with {name} before another one."
)
PRIVATE_TOLD_TEXT = (
    "One of {name}'s medicines hasn't been ticked off yet. It may already be taken, so it's "
    "worth checking with {name} before another one."
)
CHECKING_TEXT = "Thank you. It stays open until someone ticks it off."


class Doses:
    def __init__(self, burnout: Burnout) -> None:
        self.burnout = burnout
        self.services = burnout.services
        self.board = burnout.board
        self.db = burnout.db

    def install(self) -> None:
        self.board.own_nudges.append(self.ask)
        self.services.outbox.refreshers[TOLD_KIND] = self._still_open

    # ----- asking ---------------------------------------------------------------------

    def theirs(self, task: Task) -> bool:
        """Whether it's a medicine of one person's own."""
        return task.medicine and not task.shared

    async def ask(
        self, task: Task, member: Member, not_before: datetime | None, deadline: datetime | None
    ) -> bool:
        """The board's `own_nudges`: a resting person's medicine, in burnout mode's words."""
        row = self.burnout.current(member)
        if row is None or not self.theirs(task):
            return False
        self.board.withdraw_for(task, member)
        await self._send(task, member, not_before, deadline)
        self.db.execute(
            "INSERT OR REPLACE INTO burnout_doses (burnout_id, task_id, due_on, first_outbox) "
            "VALUES (?, ?, ?, (SELECT prompt_outbox_id FROM tasks WHERE id = ?))",
            (row["id"], task.id, _round(task), task.id),
        )
        return True

    async def start(self, member: Member) -> None:
        """Burnout mode has just started: the nudges its pause now holds are asked again."""
        now, today = clock.now(), self.board.today()
        for task in self.board.open_for(member):
            stays = self.theirs(task) or self.burnout.plan.stays(task, member)  # BO6a
            if task.status != "open" or not stays:
                continue
            if task.due_on is not None and task.due_on > today:
                await self.board.prompt(task)
            elif task.due_on is not None or self.services.outbox.waiting(f"task-{task.id}-"):
                at = self.board.time_of(task) if task.due_on == today else None
                when = now
                if at is not None:
                    local = now.astimezone(self.board.tz())
                    when = local.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
                await self.board.prompt(
                    task, not_before=max(when, now + AFTER_STARTING), after_deadline=True
                )

    async def _send(
        self, task: Task, member: Member, not_before: datetime | None, deadline: datetime | None
    ) -> None:
        await self.board.send_nudge(
            task,
            member,
            ASK_TEXT.format(title=task.title),
            kind=KIND,
            buttons=[_button("Taken", "taken", task), _button("Not sure", "not_sure", task)],
            not_before=not_before,
            deadline=deadline,
        )

    # ----- nobody answering -------------------------------------------------------------

    async def follow_up(self) -> int:
        """The job: once more after `AGAIN_AFTER`, the partner after `TELL_AFTER`."""
        now, went = clock.now(), 0
        for row in self.db.query(
            "SELECT d.*, b.member_id FROM burnout_doses d JOIN burnout b ON b.id = d.burnout_id "
            "WHERE d.answered_at IS NULL AND d.told_at IS NULL AND b.ended_at IS NULL"
        ):
            task = self._open(row["task_id"], row["due_on"])
            if task is None or task.assignee != row["member_id"]:
                self._answered(row["task_id"])
                continue
            first = self.services.outbox.sent_at(row["first_outbox"])
            if task.status != "open" or first is None:
                continue  # put off (it's asked again when that ends), or still to go
            member = self.services.store.get_member(row["member_id"])
            if now >= first + AGAIN_AFTER and row["again_outbox"] is None:
                await self._send(task, member, None, now)
                self._note(
                    row,
                    "again_outbox = (SELECT prompt_outbox_id FROM tasks WHERE id = ?)",
                    task.id,
                )
                went += 1
            if now >= first + TELL_AFTER:
                self._note(row, "told_at = ?", to_utc_iso(now))
                went += await self._tell(task, member)
        return went

    async def _tell(self, task: Task, member: Member) -> int:
        partner = self.burnout.hears_medicine(member)
        told = self.services.store.preferences(member.id, BurnoutPreferences).medicine_told
        if partner is None or told == "nobody":
            return 0  # nobody else, or resting too; or they'd rather it wasn't said (BO6a)
        text = PRIVATE_TOLD_TEXT if task.off_displays else TOLD_TEXT
        await self.services.outbox.send(
            partner,
            text.format(title=task.title, name=member.name),
            priority=Priority.NORMAL,
            kind=TOLD_KIND,
            buttons=[
                _button("It's taken", "its_taken", task),
                _button("I'll check", "check", task),
            ],
            deadline=clock.now(),  # the daily limit doesn't hold it
            dedupe_key=f"medicine-told-{task.id}-{_round(task)}",
        )
        log.info("Told member %s that medicine task %s is unanswered", partner.id, task.id)
        return 1

    def _open(self, task_id: int, round_: str) -> Task | None:
        """The task while this round of it is still open."""
        try:
            task = self.board.get(task_id)
        except NotFound:
            return None
        return task if task.status in ("open", "snoozed") and _round(task) == round_ else None

    def _still_open(self, member: Member, row: dict[str, Any]) -> str | None:
        """The partner's message, held a while: nothing to say once it's ticked off."""
        payload = json.loads(row["buttons"])[0]["payload"]
        open_ = self._open(int(payload["task"]), str(payload["round"])) is not None
        return str(row["text"]) if open_ else None

    def _note(self, row: dict[str, Any], change: str, value: Any) -> None:
        self.db.execute(
            f"UPDATE burnout_doses SET {change} "
            "WHERE burnout_id = ? AND task_id = ? AND due_on = ?",
            (value, row["burnout_id"], row["task_id"], row["due_on"]),
        )

    def _answered(self, task_id: int) -> None:
        self.db.execute(
            "UPDATE burnout_doses SET answered_at = ? WHERE task_id = ? AND answered_at IS NULL",
            (to_utc_iso(clock.now()), task_id),
        )

    # ----- the buttons --------------------------------------------------------------------

    async def on_tap(self, event: InboundEvent) -> str | None:
        """What a tap on one of these says; None when it isn't one of them."""
        assert event.button is not None
        action = event.button.payload.get("do")
        if action not in ("taken", "not_sure", "its_taken", "check"):
            return None
        task_id = int(event.button.payload["task"])
        if action == "check":
            return CHECKING_TEXT
        self._answered(task_id)
        if action == "not_sure":
            return NOT_SURE_TEXT  # Rx1: it stays open, and nothing is advised
        if action == "taken":
            return await self.board.complete(
                task_id, event.member, interactive=True, tapped=event.button.message_id
            )
        owner = self.board.get(task_id).assignee  # it's theirs that's done, not the partner's
        by = self.services.store.get_member(owner) if owner is not None else event.member
        return await self.board.complete(
            task_id, by, credited=False, tapped=event.button.message_id
        )


def _round(task: Task) -> str:
    return task.due_on.isoformat() if task.due_on is not None else ""


def _button(label: str, action: str, task: Task) -> Button:
    return Button(label, "burnout", {"do": action, "task": task.id, "round": _round(task)})
