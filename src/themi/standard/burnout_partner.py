"""Burnout mode's other side (BO5, the burnout mode audit): what the partner is asked.

- One message a day at most, in place of a nudge a task: what can't slide, each with its day,
  and that the rest can stay where it is. At most `PER_DAY` new things in it, the soonest
  first; the others wait for tomorrow, but for one due today. One with a time still gets its
  own nudge then.
- [That's too much] is a real answer: a later day for what can move, a look for the page where an
  extension or a renewal is done (only when tapped; Themi never says one is allowed), or
  tomorrow. It's the partner's own overwhelm, for their energy read.
- Still open the day before it's due, it's said once; past its day, once more.
- On its last workable day, when the partner said no or never answered (or there's nobody), the
  person resting hears of it once, and then no more (Michael, 2026-12-20).
- "Running on empty" is all the partner's told of why (F22d).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Collection, Sequence
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member, NotFound
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import COMPANY, MessageKind
from themi.channels.outbox import Priority
from themi.core import keys
from themi.core.tools import ToolFailed
from themi.localtime import to_utc_iso
from themi.standard.burnout_sort import SERIOUS, named
from themi.standard.tasks import Task

if TYPE_CHECKING:
    from themi.standard.burnout import Burnout

log = logging.getLogger(__name__)

KIND = "burnout_partner"
SLIP_KIND = "burnout_slip"  # the person resting, once, on the last workable day
KINDS = (
    MessageKind(
        KIND, "capacity_half", held_by=("tasks", *COMPANY, "burnout", "trip"), private=True
    ),
    MessageKind(SLIP_KIND, "neither", held_by=("tasks", *COMPANY), private=True),
)
PER_DAY = 2  # new things in a day, at most
DAILY_FROM = time(9)  # the day's message goes from then on
LAST_CALL_AT = time(14)  # on the last workable day, when the person resting may hear of it
LATER_BY = timedelta(days=7)
PAGES = 3  # links from a look for the page
SHORT = 28  # letters of a title on a button

LEAD_TEXT = "{name}'s running on empty just now."
ONE_TEXT = "One of {name}'s things can't slide this week: {thing}."
SOME_TEXT = "{n} of {name}'s things can't slide this week:\n{things}"
ONE_MORE_TEXT = "One more comes tomorrow: {thing}."
MORE_TEXT = "{n} more can wait until tomorrow."
STEPS_TEXT = "In your day for now: {things}."
REST_TEXT = "The rest is on hold and can stay there."
FIRST_REST_TEXT = (
    "The rest is on hold and can stay there, and anything of yours that can wait can wait too."
)
TOMORROW_TEXT = "Still open, and due tomorrow: {things}."
LATE_TEXT = "Past its day and still open: {things}."
YOU_TOO_TEXT = "Burnout mode is there for you too, any time: /burnout."
GOT_TEXT = "Thank you."
MUCH_TEXT = "Fair enough."
STEPS_BACK_TEXT = "Fair enough. The routine things are off your list."
PAGE_WAY_TEXT = "There may be an extension or an online form for {things}, and I can look for it."
MOVE_WAY_TEXT = "{things} could move to {day}."
WAIT_WAY_TEXT = "Or it can wait until tomorrow."
ALL_WAIT_TEXT = "It can wait until tomorrow."
LATER_TEXT = "Okay, tomorrow then."
MOVED_TEXT = 'Moved: "{title}" is for {day} now.'
PAGE_TEXT = "These may help with {title}:\n{links}"
NO_PAGE_TEXT = "I didn't find a page for {title}."
SLIP_TEXT = "\"{title}\" is due {day} and nobody could get to it. It's here if there's a moment."
SLIP_OK_TEXT = "Okay. That's the last I'll say of it."
NUMBERS = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}
PAYS = re.compile(r"\b(?:pay|bill|rent|mortgage|tax(?:es)?|fine)\b", re.IGNORECASE)
PRIVATE = re.compile(r"\S+@\S+|\b[\d-]*\d{3,}[\d-]*\b")  # an account number stays out of a search


def last_workable(due: date) -> date:
    """The last weekday on or before it: an office is shut at the weekend."""
    return due - timedelta(days=max(0, due.weekday() - 4))


class Carrying:
    def __init__(self, burnout: Burnout) -> None:
        self.burnout = burnout
        self.services = burnout.services
        self.board = burnout.board
        self.db = burnout.db

    def install(self) -> None:
        self.board.own_nudges.append(self._quiet)
        self.services.outbox.refreshers[KIND] = self._still_open

    def rows(self, burnout_id: int) -> dict[int, dict[str, Any]]:
        found = self.db.query("SELECT * FROM burnout_carried WHERE burnout_id = ?", (burnout_id,))
        return {int(r["task_id"]): r for r in found}

    def _live(self) -> list[dict[int, dict[str, Any]]]:
        on = self.db.query("SELECT id FROM burnout WHERE ended_at IS NULL")
        return [self.rows(int(r["id"])) for r in on]

    def turned_down(self, burnout_id: int) -> set[int]:
        return {i for i, r in self.rows(burnout_id).items() if r["answer"] == "much"}

    async def _quiet(
        self, task: Task, member: Member, not_before: datetime | None, deadline: datetime | None
    ) -> bool:
        """The board's `own_nudges`: a carried task has no nudge of its own, unless it has a
        time of day."""
        return (
            self.burnout.carried_from(task, member) is not None
            and any(  # a repeating chore's later rounds are nudged as any chore's (BO6a)
                task.id in rows and rows[task.id]["round"] in (None, _round(task))
                for rows in self._live()
            )
            and task.due_time is None
            and task.from_time is None
        )

    # ----- the day's message ------------------------------------------------------------------

    def pick(self, row: dict[str, Any], member: Member) -> tuple[list[Task], list[Task]]:
        """What goes to the partner today, and what waits for tomorrow. Nothing is new twice."""
        today = self.board.today()
        waiting = sorted(
            self.burnout.sorter.to_hand_on(member), key=lambda t: (t.due_on or date.max, t.id)
        )
        said = today.isoformat() in self._said(int(row["id"]))
        room = 0 if said else PER_DAY - len(self._again(int(row["id"])))
        now = [t for i, t in enumerate(waiting) if i < room or t.due_on == today]
        return now, [t for t in waiting if t not in now]

    def _said(self, burnout_id: int) -> set[str]:
        """The days the partner has had their message."""
        rows = self.db.query(
            "SELECT day FROM burnout_partner_days WHERE burnout_id = ?", (burnout_id,)
        )
        return {str(r["day"]) for r in rows}

    def said_today(self, burnout_id: int) -> bool:
        return self.board.today().isoformat() in self._said(burnout_id)

    def note_day(self, burnout_id: int) -> None:
        """The partner has had their message for today."""
        self.db.execute(
            "INSERT OR IGNORE INTO burnout_partner_days (burnout_id, day) VALUES (?, ?)",
            (burnout_id, self.board.today().isoformat()),
        )

    def carried_by(self, row: dict[str, Any], other: Member) -> tuple[list[int], bool]:
        """What they have of it now: the tasks still open, and whether any routine steps."""
        handed = self.db.query(
            "SELECT DISTINCT task_id FROM burnout_handoffs WHERE burnout_id = ? AND to_member = ?",
            (row["id"], other.id),
        )
        tasks = [t.id for t in self._open(h["task_id"] for h in handed) if t.assignee == other.id]
        return tasks, bool(self.burnout.steps.new_for(row, other))

    def take(self, burnout_id: int, task: Task) -> None:
        """Before it's handed on: it's for the day's message, or, when that's been and it's due
        today, for its own nudge."""
        if not self.said_today(burnout_id):
            self.db.execute(
                "INSERT OR IGNORE INTO burnout_carried (burnout_id, task_id) VALUES (?, ?)",
                (burnout_id, task.id),
            )

    def _again(self, burnout_id: int) -> list[Task]:
        """Not said yet: new, or put off until tomorrow."""
        return self._open(i for i, r in self.rows(burnout_id).items() if r["told_on"] is None)

    def _open(self, task_ids: Any) -> list[Task]:
        found = []
        for task_id in task_ids:
            try:
                task = self.board.get(task_id)
            except NotFound:
                continue
            if task.status in ("open", "snoozed"):
                found.append(task)
        return sorted(found, key=lambda t: (t.due_on or date.max, t.id))

    async def say(
        self,
        row: dict[str, Any],
        member: Member,
        other: Member,
        waiting: Sequence[Task],
    ) -> bool:
        """The partner's one message of the day, if there's anything to say."""
        burnout_id, today = int(row["id"]), self.board.today()
        days = self._said(burnout_id)
        first, now = not days, clock.now().astimezone(self.board.tz())
        if today.isoformat() in days or (not first and now.time() < DAILY_FROM):
            return False
        rows = self.rows(burnout_id)
        fresh = self._again(burnout_id)
        told = {t.id for t in fresh}
        rest = [  # one they said no to isn't brought up again
            t
            for t in self._open(rows)
            if t.id not in told
            and (not t.repeats or rows[t.id]["round"] == _round(t))
            and rows[t.id]["answer"] != "much"
            and t.assignee == other.id
        ]
        soon = [
            t
            for t in rest
            if t.due_on == today + timedelta(days=1) and rows[t.id]["chased_on"] is None
        ]
        late = [
            t
            for t in rest
            if t.due_on is not None
            and t.due_on < today
            and rows[t.id]["late_on"] is None
            and rows[t.id]["told_on"] <= t.due_on.isoformat()
        ]
        steps = self.burnout.steps.new_for(row, other) if first else []  # BO6b
        if not (fresh or soon or late or steps):
            return False
        parts = [LEAD_TEXT.format(name=member.name)] if first else []
        if fresh:
            parts.append(_things(fresh, member.name, today))
        if steps:
            parts.append(STEPS_TEXT.format(things="; ".join(steps)))
        if soon:
            parts.append(TOMORROW_TEXT.format(things="; ".join(t.title for t in soon)))
        if late:
            parts.append(LATE_TEXT.format(things="; ".join(named(t, today) for t in late)))
        if len(waiting) == 1:
            parts.append(ONE_MORE_TEXT.format(thing=named(waiting[0], today)))
        elif waiting:
            parts.append(MORE_TEXT.format(n=NUMBERS.get(len(waiting), str(len(waiting)))))
        parts.append(FIRST_REST_TEXT if first else REST_TEXT)
        about = [t.id for t in (*fresh, *soon, *late)]
        await self.services.outbox.send(
            other,
            "\n\n".join(parts),
            priority=Priority.NORMAL,
            kind=KIND,
            buttons=[
                _button(
                    "I've got it" if len(about) + len(steps) == 1 else "I've got them",
                    "got",
                    about,
                    bool(steps),
                ),
                _button("That's too much", "much", about, bool(steps)),
            ],
            deadline=clock.now(),
            dedupe_key=f"burnout-partner-{burnout_id}-{today.isoformat()}",
        )
        self.note_day(burnout_id)
        for column, tasks in (("told_on", fresh), ("chased_on", soon), ("late_on", late)):
            for task in tasks:
                self.set(task.id, column, today.isoformat())
                self.set(task.id, "round", _round(task))
        return True

    def set(self, task_id: int, column: str, value: str | None) -> None:
        self.db.execute(
            f"UPDATE burnout_carried SET {column} = ? WHERE task_id = ? AND burnout_id IN "
            "(SELECT id FROM burnout WHERE ended_at IS NULL)",
            (value, task_id),
        )

    def _still_open(self, member: Member, row: dict[str, Any]) -> str | None:
        """Held a while, with everything in it done since: nothing to say."""
        payload = json.loads(row["buttons"])[0]["payload"]
        return str(row["text"]) if payload.get("steps") or self._open(payload["tasks"]) else None

    # ----- the last workable day -----------------------------------------------------------

    async def last_call(self, row: dict[str, Any], member: Member) -> int:
        """The person resting hears once of what nobody could get to, on the last day an
        office is open for it."""
        now, today = clock.now().astimezone(self.board.tz()), self.board.today()
        if now.time() < LAST_CALL_AT:
            return 0
        rows, said = self.rows(int(row["id"])), 0
        started = datetime.fromisoformat(row["started_at"]).astimezone(now.tzinfo).date()
        for task in self.burnout.sorter.concerns(member):
            kept = rows.get(task.id)
            theirs = task.assignee == member.id and not task.shared
            if (
                task.due_on is None
                or not last_workable(task.due_on) <= today <= task.due_on
                or not self.burnout.sorter.cant_slip(task)
                or not (theirs or kept is not None)
                or (kept is not None and (kept["person_told_at"] or kept["answer"] == "got"))
            ):
                continue
            if kept is None and started == today:
                continue  # it was said as this went on
            if theirs and kept is None:
                self.db.execute(
                    "INSERT INTO burnout_carried (burnout_id, task_id, told_on) VALUES (?, ?, ?)",
                    (row["id"], task.id, today.isoformat()),
                )
            label = "Pay it later" if PAYS.search(task.title) else "Leave it for now"
            day = "today" if task.due_on == today else f"{task.due_on:%A}"
            await self.services.outbox.send(
                member,
                SLIP_TEXT.format(title=task.title, day=day),
                priority=Priority.NORMAL,
                kind=SLIP_KIND,
                buttons=[_button(label, "slip", [task.id])],
                deadline=clock.now(),
                dedupe_key=f"burnout-slip-{row['id']}-{task.id}",
            )
            self.set(task.id, "person_told_at", to_utc_iso(clock.now()))
            said += 1
        return said

    # ----- the buttons --------------------------------------------------------------------------

    async def on_tap(self, event: InboundEvent) -> bool:
        """A tap on one of these messages; False when it's another's."""
        assert event.button is not None
        payload, member = event.button.payload, event.member
        action, message = payload.get("do"), event.button.message_id
        if action not in ("got", "much", "slip", "page", "move", "later"):
            return False
        tasks, today = self._open(payload["tasks"]), self.board.today()
        if action == "slip":
            await self._edit(member, message, SLIP_OK_TEXT)
        elif action == "got":
            for task in tasks:
                self.set(task.id, "answer", "got")
            await self._reply(member, message, GOT_TEXT)
        elif action == "much":
            # As asking for fewer things today is (EM4): theirs, not the person resting's
            self.services.energy.record(member, "day_hint", -1.0, "said the extra was too much")
            for task in tasks:
                self.set(task.id, "answer", "much")
            head = MUCH_TEXT
            if payload.get("steps"):
                await self.burnout.steps.too_much(member)
                head = STEPS_BACK_TEXT
            if payload.get("mode"):  # BO8: asked how it is, after a month
                head = f"{head} {YOU_TOO_TEXT}"
            await self._reply(member, message, *self._ways(tasks, today, head))
        elif action == "later":
            for task in tasks:
                self.set(task.id, "answer", "later")
                self.set(task.id, "told_on", None)
            await self._reply(member, message, LATER_TEXT)
        else:  # a tap spends every button on a message, so it's drawn again with what's left
            (task_id,), left = payload["tasks"], self._open(payload["all"])
            seen, heads = set(payload["seen"]), []
            for task in tasks:
                if action == "page":
                    seen.add(task.id)
                    heads.append(await self._page(member, task))
                    continue
                day = max(task.due_on or today, today) + LATER_BY
                await self.board.reschedule(task.id, day)
                for column, value in (
                    ("answer", "moved"),
                    ("round", day.isoformat()),
                    ("chased_on", None),
                    ("late_on", None),
                ):
                    self.set(task.id, column, value)
                heads.append(MOVED_TEXT.format(title=task.title, day=_words(day)))
                left = [t for t in left if t.id != task_id]
            await self._reply(member, message, *self._ways(left, today, "\n".join(heads), seen))
        return True

    def _ways(
        self, tasks: list[Task], today: date, head: str = MUCH_TEXT, seen: Collection[int] = ()
    ) -> tuple[str, list[Button]]:
        """A way out for each: the page (once: `seen`), a later day, or tomorrow."""
        if not tasks:
            return head, []
        web = self.services.maybe(keys.web_search)
        fixed = [t for t in tasks if SERIOUS.search(t.title) or t.importance == "high"]
        to_look = [t for t in fixed if t.id not in seen]
        words, buttons, every = [], [], [t.id for t in tasks]

        def way(label: str, action: str, task: Task) -> Button:
            payload = {"do": action, "tasks": [task.id], "all": every, "seen": sorted(seen)}
            return Button(f"{label}: {_short(task.title)}", "burnout", payload)

        if to_look and web is not None and web.backend is not None:
            words.append(PAGE_WAY_TEXT.format(things=_and([f'"{t.title}"' for t in to_look])))
            buttons += [way("Look", "page", t) for t in to_look]
        for task in (t for t in tasks if t not in fixed):
            day = max(task.due_on or today, today) + LATER_BY
            words.append(MOVE_WAY_TEXT.format(things=f'"{task.title}"', day=_words(day)))
            buttons.append(way("Move", "move", task))
        words.append(WAIT_WAY_TEXT if words else ALL_WAIT_TEXT)
        between = " " if head.startswith(MUCH_TEXT) else "\n\n"
        text = f"{head}{between}{' '.join(words)}"
        return text, [*buttons, _button("Tomorrow", "later", every)]

    async def _page(self, member: Member, task: Task) -> str:
        """Pages that may have an extension or a renewal; never that one is allowed."""
        web = self.services.maybe(keys.web_search)
        nothing = NO_PAGE_TEXT.format(title=f'"{task.title}"')
        if web is None:
            return nothing
        query = " ".join(PRIVATE.sub(" ", task.title).split())[:200]
        area = web.home_area()
        try:
            found = await web.search_with(
                web.ready_backend(),
                member.id,
                f"{query} extension or online renewal official page{f' {area}' if area else ''}",
                deep=False,
            )
        except ToolFailed as exc:
            log.info("No page looked up for task %s: %s", task.id, exc)
            return nothing
        links = "\n".join(f"• {' '.join(r.title.split())[:80]}\n{r.url}" for r in found[:PAGES])
        return PAGE_TEXT.format(title=f'"{task.title}"', links=links) if links else nothing

    async def _say(self, member: Member, text: str, buttons: Sequence[Button] = ()) -> None:
        await self.services.outbox.send(
            member, text, priority=Priority.REPLY, buttons=list(buttons)
        )

    async def _reply(
        self, member: Member, message: int | None, text: str, buttons: Sequence[Button] = ()
    ) -> None:
        """Their list stays as it was, with the answer under it."""
        if message is None:
            return await self._say(member, text, buttons)
        sent = self.services.outbox.find(member_id=member.id, message_id=message, status="sent")
        was = f"{sent[-1]['text']}\n\n" if sent else ""
        await self.services.outbox.edit(member, message, f"{was}{text}", list(buttons))

    async def _edit(self, member: Member, message: int | None, text: str) -> None:
        if message is not None:
            await self.services.outbox.edit(member, message, text)


def _things(tasks: Sequence[Task], name: str, today: date) -> str:
    if len(tasks) == 1:
        return ONE_TEXT.format(name=name, thing=named(tasks[0], today))
    return SOME_TEXT.format(
        n=NUMBERS.get(len(tasks), str(len(tasks))),
        name=name,
        things="\n".join(f"• {named(t, today)}" for t in tasks),
    )


def _round(task: Task) -> str:
    return task.due_on.isoformat() if task.due_on is not None else ""


def _button(label: str, action: str, tasks: list[int], steps: bool = False) -> Button:
    return Button(
        label, "burnout", {"do": action, "tasks": tasks, **({"steps": True} if steps else {})}
    )


def _and(words: list[str]) -> str:
    return " and ".join((", ".join(words[:-1]), words[-1])) if len(words) > 1 else words[0]


def _short(title: str) -> str:
    return title if len(title) <= SHORT else title[: SHORT - 1].rstrip() + "…"


def _words(day: date) -> str:
    n = day.day
    return (
        f"{day:%A} the {n}{'th' if 10 < n < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    )
