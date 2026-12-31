"""The robot vacuum's chores (V1): when it needs a person, someone hears about it.

From the robot's events (`themi_home.machines`, whichever brand it is):

- A problem starting (stuck, a jam, the dock's water empty or full, a dustbin out, not back
  on its dock, any other fault) makes one effort-1 hands-on task, for whoever has the most
  room right now, off the wall's lists like the laundry's (it comes and goes with the
  robot). Starting while that person's in quiet hours, it's for either of you instead
  (F23d: at 4:47 am the pick is a guess): on both lists, each asked as their quiet hours
  end, and whoever does it closes it. Its nudge waits 5 minutes (half an hour for "not
  back on its dock": it may still be sent home), so a problem sorted at once never sends
  one; then it asks, naming the room when the map says, and the chore goes on the wall's
  to-do list (F23d, the `vacuum.wall` job), so one sorted at once never shows there.
  Done / Later; Later asks again in an hour.
- The robot showing the problem's gone closes the task: done if the nudge had gone out
  (someone most likely saw to it), quietly taken off the list if not.
- Once a stuck, jammed or binned robot is sorted and it's sitting off its dock, or someone
  says a chore's done while the robot still shows its alert (a dock's water alert stays
  until it's cleared), Themi offers to clear the alert and send it home: a side effect, so
  it's staged in `vacuum_home`, a card until a rule makes it automatic. F58d (bug #250):
  a person saying the chore's done (a tap on [Fixed it] or [Done], a tick on the wall, a
  word in chat) while the robot sits on its dock showing the alert clears it straight away,
  their saying so being the yes, with a line in chat; the card stays for sending it home.
  A Roborock alert stays until it's cleared, so without this the chore never ticked off.
- A part nearly worn out makes a "Replace the vacuum's filter" task ("Clean" for one that's
  only rinsed), once until the part's counter is reset. Not time-bound: the usual daily limit
  applies. Several found by one read are a task each, said in one message (F115). Checking
  one off resets that part's counter on the robot (`vacuum_part`), the same way a fixed
  problem's alert is cleared, and a line says so. One to replace can go on Things to Buy.
- The robot showing a problem's gone (a worn part's too) checks off today's wall routine
  items about it, as the dishwasher does (F25a): "Refill vacuum water" when the dock's water
  alert clears, whether or not the item started out as one of these tasks (F23e). Each goes
  through `vacuum_done`, to whoever's item it is: a card until a rule makes it automatic.
  So does an open task about it that isn't the robot's own (one a person made after the
  robot's went into a routine for the day): marked done through `vacuum_done` the same way.

Asked how the vacuum is (`appliance_status`), each open chore is said with whose it is
and whether they've been asked (F23d).

People see words, never codes. A problem marked done isn't raised again until the robot
stops showing it.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any

from themi import clock
from themi.accounts import Device, Member
from themi.autonomy import ExecutionContext
from themi.channels.events import InboundEvent
from themi.channels.outbox import Button, Priority
from themi.core.services import Services
from themi.energy.matching import Assignment
from themi.localtime import in_quiet_hours, member_day_start, to_local, to_utc_iso
from themi.modules.mirrors import MirrorError
from themi.standard.tasks import Task, TaskBoard, TaskChange, clock_words
from themi_google.events import words_in_common
from themi_home import keys
from themi_home.machine_readings import (
    AWAY_WORD,
    BIN,
    FAULT,
    JAMMED,
    NOT_DOCKED,
    PART,
    PAUSED_WORD,
    STUCK,
    WATER_EMPTY,
    WATER_FULL,
    CantRead,
)
from themi_home.machines import Machines, ProblemEvent

log = logging.getLogger(__name__)

KIND = "vacuum"  # the outbox kind: "/pause vacuum" holds these
CATEGORY, EXECUTOR = "vacuum_home", "devices.vacuum_home"
DONE_CATEGORY, DONE_EXECUTOR = "vacuum_done", "devices.vacuum_done"
PART_CATEGORY, PART_EXECUTOR = "vacuum_part", "devices.vacuum_part"
BUY_KIND = "vacuum_part_buy"  # the button's
TITLES = {
    STUCK: "Free the stuck vacuum",
    JAMMED: "Unjam the vacuum",
    WATER_EMPTY: "Refill the vacuum's clean water",
    WATER_FULL: "Empty the vacuum's dirty water",
    BIN: "Check the vacuum's dustbin",
    NOT_DOCKED: "Put the vacuum back on its dock",
    FAULT: "Check the vacuum",
}
TEXTS = {
    STUCK: "The vacuum's stuck{where} ({detail}). Free it and pop it back on the dock?",
    JAMMED: (
        "The vacuum needs a hand{where}: {detail}. Tap Fixed it once it's clear, and Themi "
        "clears the alert."
    ),
    WATER_EMPTY: "The vacuum's dock is out of clean water. Refill the tank?",
    WATER_FULL: "The vacuum's dock needs emptying ({detail}). Empty the tank?",
    BIN: "The vacuum needs a hand: {detail}. Sort it when you can?",
    NOT_DOCKED: "The vacuum didn't make it back to its dock{where} ({detail}). Carry it back?",
    FAULT: "The vacuum needs a look: {detail}. Check it when you can?",
}
# F115: `{part}` is "the vacuum's filter" or "the vacuum dock's cleaning brush" (`_part`).
SENSORS, WATER_FILTER = "sensors", "dock's water filter"
RINSED = (WATER_FILTER,)  # the maker says to clean it, not replace it
PART_TITLE, PART_TEXT = "Replace {part}", "{part} is nearly worn out. Replace it when you can?"
RINSE_TITLE, RINSE_TEXT = "Clean {part}", "{part} is due a clean. Rinse it when you can?"
SENSORS_TITLE, SENSORS_TEXT = (
    "Wipe {part}",
    "{part} are due a wipe. Clean them when you can?",
)
RESETS = " Tap Done once that's done, and Themi resets its counter."
PARTS_TEXT = (
    "Some of the vacuum's parts are due, so each has its own task:\n{tasks}\n"
    "No rush. Check one off when it's done, and Themi resets its counter."
)
RESET_TEXT = "Reset the counter for {part}."
NOT_RESET_TEXT = "{title} is done, but its counter couldn't be reset. Reset it in the {app} app."
BUY_ONE, BUY_THEM = "Add one to buy", "Add to Things to Buy"
# What the maker calls one, where that's what to search for.
SOLD_AS = {"dock's cleaning brush": "dock's high-speed maintenance brush"}
EXPIRED_TEXT = (
    "The Roborock sign-in stopped working, so Themi can't see the vacuum for now. It can "
    "be linked again on the website's Accounts page."
)
DONE, LATER = "Done", "Later"
FIXED = "Fixed it"  # F58d: [Done]'s words for a problem a person fixes (HOME_AFTER's)
WAIT = timedelta(minutes=5)  # a problem's first nudge waits this long
AWAY_WAIT = timedelta(minutes=30)  # "not back on its dock" waits longer: it may be sent home
LATER_FOR = 60  # minutes: Later asks again in an hour
HOME_AFTER = (STUCK, JAMMED, BIN, FAULT)  # sorted, it may be sitting where it stopped
CARD_FOR = timedelta(hours=2)  # an offer to send it home goes stale
# F58d: the problems the robot shows as an alert, which stays until it's cleared.
ALERT_KINDS = (STUCK, JAMMED, WATER_EMPTY, WATER_FULL, BIN, FAULT)
CLEAR_SUMMARY = "Clear the vacuum's alert"
ALERT_CLEARED = "Cleared the vacuum's alert."
ALREADY_FINE = "The vacuum's already fine, so there was nothing to do."
CLEARED_TEXT = "Cleared the vacuum's alert, since {title} is done."
UNREACHED_TEXT = (
    "{title} is done, but the vacuum couldn't be reached, so its alert is still showing. "
    "Clear it in the {app} app."
)
ALERT_STAYS = (
    "The alert stays on the robot until it's cleared; once it's fixed, say so and Themi clears it."
)
# F25a: a routine item is about the robot when it names it and the problem ("Refill vacuum
# water"); "Vacuum upstairs bedroom" is a person's chore. A fault has no words of its own.
NAMES = "vacuum vac robot roborock"
ABOUT = {
    STUCK: "stuck free trapped rescue",
    JAMMED: "jam jammed unjam clog unclog brush tangle tangled",
    WATER_EMPTY: "water tank refill fill",
    WATER_FULL: "water tank empty dirty",
    BIN: "bin dustbin dust bag empty",
    NOT_DOCKED: "dock home back",
}
POSSESSIVE = re.compile(r"['\u2019]s\b")  # straight or curly
SEEN_TO = "replace change swap new clean wipe wash"  # with the part's name, for a worn part
SORTED = {
    STUCK: "The vacuum's free again",
    JAMMED: "The vacuum's jam is cleared",
    WATER_EMPTY: "The vacuum's dock has clean water again",
    WATER_FULL: "The vacuum's dirty-water tank is empty again",
    BIN: "The vacuum's dustbin is sorted",
    NOT_DOCKED: "The vacuum's back on its dock",
}


EFFORT = -0.5  # EM3: a small chore, for the energy model, for whoever did it


class Vacuum:
    def __init__(self, services: Services, board: TaskBoard, machines: Machines) -> None:
        self.services = services
        self.board = board
        self.machines = machines
        self.store = services.store
        self.db = services.store.db

    def install(self) -> None:
        self.services.provide(keys.vacuum, self)
        self.services.autonomy.executors.register(EXECUTOR)(self._execute)
        self.services.autonomy.executors.register(DONE_EXECUTOR)(self._execute_done)
        self.services.autonomy.executors.register(PART_EXECUTOR)(self._execute_part)
        self.services.button_handlers[BUY_KIND] = self.on_buy
        self.machines.on_problem("vacuum", self.on_event)
        self.machines.chores["vacuum"] = self.chores
        self.board.own_nudges.append(self._nudge)
        self.board.change_listeners.append(self._task_changed)
        self.board.done_hooks.append(self._done_by)

    async def _done_by(self, task: Task, by: Member, interactive: bool) -> None:
        """EM3: a person saw to the robot: a small chore's effort, for them only. Not when
        the robot cleared it itself."""
        if task.id in self.board.uncredited:
            return
        if self.db.one("SELECT 1 FROM vacuum_problems WHERE task_id = ?", (task.id,)):
            self.services.energy.record(by, "device_activity", EFFORT, "saw to the robot vacuum")

    # ----- the robot ------------------------------------------------------------------

    async def on_event(self, event: ProblemEvent) -> None:
        problem = f"{PART}:{event.detail}" if event.kind == PART else event.kind
        if event.gone:
            await self._gone(event, problem)
            return
        if self._live(event.device_id, problem):
            return  # still the one already raised (or done, and not yet gone)
        assignment = self._with_batch(event) or self.board.matcher.roomiest("physical", 1, event.at)
        row_id = self.db.execute(
            "INSERT INTO vacuum_problems (device_id, problem, detail, room, status, opened_at) "
            "VALUES (?, ?, ?, ?, 'open', ?)",
            (event.device_id, problem, event.detail, event.room, to_utc_iso(event.at)),
        )
        task = await self.board.create(
            assignment.assignee,
            _title(event.kind, event.detail),
            "physical",
            1,
            nudge=False,
            off_displays=True,  # it comes and goes with the robot; the wall's lists stay calm
            assignment=assignment,
        )
        self.db.execute("UPDATE vacuum_problems SET task_id = ? WHERE id = ?", (task.id, row_id))
        if len(event.batch) > 1:
            if event.detail == event.batch[-1]:
                await self._tell_batch(event, assignment.assignee)
            return
        if in_quiet_hours(assignment.assignee, event.at, self._timezone()):
            await self.board.make_either(task.id)  # each asked as they wake; first one wins
        else:
            await self.board.prompt(task)  # now it's known as the robot's: its own nudge

    # ----- several worn parts at once (F115) --------------------------------------------

    def _batch(self, event: ProblemEvent) -> list[Task]:
        """The open tasks made so far for the parts this read found."""
        rows = self.db.query(
            "SELECT * FROM vacuum_problems WHERE device_id = ? AND opened_at = ? "
            "AND status = 'open' AND problem LIKE ? ORDER BY id",
            (event.device_id, to_utc_iso(event.at), f"{PART}:%"),
        )
        return [task for row in rows if (task := self._task(row)) is not None]

    def _with_batch(self, event: ProblemEvent) -> Assignment | None:
        """Whoever has the read's first part has them all: it's one job, and one message."""
        made = self._batch(event) if len(event.batch) > 1 else []
        if not made or made[0].assignee is None:
            return None
        member = self.store.get_member(made[0].assignee)
        return Assignment(member, member, made[0].assign_reason)

    async def _tell_batch(self, event: ProblemEvent, member: Member) -> None:
        made = self._batch(event)
        await self.services.outbox.send(
            member,
            PARTS_TEXT.format(tasks="\n".join(f"- {task.title}" for task in made)),
            priority=Priority.NORMAL,
            kind=KIND,
            buttons=self._buy_buttons([task.id for task in made], BUY_THEM),
            dedupe_key=f"vacuum-parts-{event.device_id}-{to_utc_iso(event.at)}",
        )

    # ----- one to buy (F115) ------------------------------------------------------------

    def _to_buy(self, task_ids: list[int]) -> list[str]:
        """What to buy for these tasks: only the parts that are replaced."""
        names = []
        for task_id in task_ids:
            row = self.db.one("SELECT * FROM vacuum_problems WHERE task_id = ?", (task_id,))
            kind, _, part = str(row["problem"]).partition(":") if row else ("", "", "")
            device = self._device(int(row["device_id"])) if row else None
            if kind != PART or part == SENSORS or part in RINSED or device is None:
                continue
            sold = SOLD_AS.get(part, part).replace("dock's", "dock")
            maker = self.machines.service(device.provider)
            names.append(f"Vacuum {sold} ({maker} {device.name})")
        return names

    def _buy_buttons(self, task_ids: list[int], label: str) -> list[Button]:
        if self.services.maybe(keys.buying) is None or not self._to_buy(task_ids):
            return []
        return [Button(label, BUY_KIND, {"tasks": task_ids})]

    async def on_buy(self, event: InboundEvent) -> None:
        from themi_home.buying import ADD_CATEGORY, ADD_EXECUTOR

        assert event.button is not None
        names = self._to_buy([int(i) for i in event.button.payload["tasks"]])
        if not names or self.services.maybe(keys.buying) is None:
            text = "There's nothing to buy for the vacuum now."
        else:
            outcome = await self.services.autonomy.stage(
                ADD_CATEGORY,
                event.member,
                f"Add {', '.join(names)} to Things to Buy",
                {"items": [{"name": name, "store": None} for name in names]},
                ADD_EXECUTOR,
                interactive=True,
                requested=True,
            )
            text = outcome.message
        await self.services.outbox.send(event.member, text, priority=Priority.REPLY)

    # ----- a part seen to: its counter (F115) -------------------------------------------

    async def _reset_part(self, device_id: int, member: Member, task: Task, part: str) -> None:
        """Its task's checked off: the counter goes back to nothing, their saying so being the
        yes. When it can't, a line says where to do it."""
        device = self._device(device_id)
        if device is None or not self.machines.vacuum(device).resets_parts:
            return
        outcome = await self.services.autonomy.stage(
            PART_CATEGORY,
            member,
            RESET_TEXT.format(part=_part(part)).rstrip("."),
            {"device": device.id, "part": part},
            PART_EXECUTOR,
            requested=True,
            expires=clock.now() + CARD_FOR,
        )
        if outcome.action.status != "done":
            return  # a card after all (the category asks): it says what it's for
        app = self.machines.service(device.provider)
        done = outcome.message == RESET_TEXT.format(part=_part(part))
        await self.services.outbox.send(
            member,
            outcome.message if done else NOT_RESET_TEXT.format(title=task.title, app=app),
            priority=Priority.NORMAL,
            kind=KIND,
            dedupe_key=f"vacuum-reset-{task.id}",
        )

    async def _execute_part(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        device, part = self._device(int(payload["device"])), str(payload["part"])
        if device is None:
            return "The vacuum isn't linked any more, so nothing was reset."
        try:
            await self.machines.vacuum(device).reset_part(device, part)
        except CantRead as exc:
            log.warning("Couldn't reset the vacuum's %s counter: %s", part, exc)
            return f"The counter for {_part(part)} couldn't be reset."
        return RESET_TEXT.format(part=_part(part))

    async def _gone(self, event: ProblemEvent, problem: str) -> None:
        now = to_utc_iso(event.at)
        for row in self._live(event.device_id, problem):
            self.db.execute("UPDATE vacuum_problems SET gone_at = ? WHERE id = ?", (now, row["id"]))
            if row["status"] != "open":
                continue
            self.db.execute(
                "UPDATE vacuum_problems SET status = 'cleared', closed_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            task = self._task(row)
            if task is None or task.assignee is None:
                continue
            member = self.store.get_member(task.assignee)
            if self.board.asked_at(task) is not None:  # EM3: the robot cleared it: nobody's effort
                await self.board.complete(task.id, member, credited=False)
            else:
                await self.board.cancel(task.id, member)
            if event.kind in HOME_AFTER:
                await self._offer_home(event.device_id, member)
        await self._check_off(event)
        await self._check_off_tasks(event)

    # ----- the wall's routine items about it (F25a) -------------------------------------

    async def _check_off(self, event: ProblemEvent) -> None:
        """Gone: today's unticked routine items about it are checked off (a card each, to
        whoever's item it is, until a rule makes it automatic), task or no task."""
        wall = self.services.maybe(keys.wall_routines)
        device = self._device(event.device_id)
        if wall is None or device is None:
            return
        try:
            items = await wall.open_items()
        except MirrorError as exc:
            log.warning("The wall's routines couldn't be read for the vacuum: %s", exc)
            return
        for record, member in items:
            if not about(event.kind, event.detail, record.title, device.name):
                continue
            owner = member or self._admin()
            await self.services.autonomy.stage(  # on its owner's day (F37a)
                DONE_CATEGORY,
                owner,
                f"{_sorted(event.kind, event.detail)}: check off {record.title} on the wall",
                {"routine": record.routine_id, "day": record.day.isoformat()},
                DONE_EXECUTOR,
                expires=member_day_start(owner, record.day + timedelta(days=1), self._timezone()),
            )

    async def _check_off_tasks(self, event: ProblemEvent) -> None:
        """Gone: open tasks about it that aren't the robot's own (one a person made: "Refill
        the vacuum's clean water", after the robot's went into a routine for the day) are
        marked done too, a card each to whoever's it is, until a rule makes it automatic."""
        device = self._device(event.device_id)
        if device is None:
            return
        until = to_local(event.at, self._timezone()).replace(
            hour=0, minute=0, second=0, microsecond=0
        ) + timedelta(days=1)
        for row in self.db.query(
            "SELECT id, title, assignee FROM tasks WHERE status IN ('open', 'snoozed') "
            "AND id NOT IN (SELECT task_id FROM vacuum_problems WHERE task_id IS NOT NULL) "
            f"AND {self.board.shown()} "  # F26c: a split task's parts, not it
            "ORDER BY id"
        ):
            if not about(event.kind, event.detail, row["title"], device.name):
                continue
            member = self.store.get_member(row["assignee"]) if row["assignee"] else None
            await self.services.autonomy.stage(
                DONE_CATEGORY,
                member or self._admin(),
                f"{_sorted(event.kind, event.detail)}: mark {row['title']} done",
                {"task": row["id"]},
                DONE_EXECUTOR,
                expires=until,
            )

    async def _execute_done(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        if "task" in payload:
            task = self.board.get(int(payload["task"]))
            if task.status not in ("open", "snoozed"):
                return f"{task.title} was already settled, so nothing changed."
            by = self.store.get_member(task.assignee) if task.assignee else self._admin()
            await self.board.complete(task.id, by)
            return f"Marked {task.title} done."
        wall = self.services.maybe(keys.wall_routines)
        if wall is None:
            return "The wall's routines aren't connected any more, so nothing was ticked."
        await wall.tick(int(payload["routine"]), date.fromisoformat(str(payload["day"])))
        return "Ticked it on the wall."

    # ----- clearing its alert, sending it home -----------------------------------------------

    async def _offer_home(self, device_id: int, member: Member) -> None:
        """When it still shows an alert, or sits off its dock: a card to clear it and send
        it home."""
        device = self._device(device_id)
        if device is None:
            return
        alert = any(kind != NOT_DOCKED for kind in self.machines.problems(device))
        away = self.machines.word(device) in (AWAY_WORD, PAUSED_WORD)
        if alert and not self._clears(device_id):  # IN17b
            alert, away = False, True  # it stopped where it is, and going home is all it's told
        if alert and away:
            summary = "Clear the vacuum's alert and send it back to its dock"
        elif alert:
            summary = "Clear the vacuum's alert"
        elif away:
            summary = "Send the vacuum back to its dock"
        else:
            return
        await self.services.autonomy.stage(
            CATEGORY,
            member,
            summary,
            {"device": device.id},
            EXECUTOR,
            expires=clock.now() + CARD_FOR,
        )

    async def _execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        device = self._device(int(payload["device"]))
        if device is None:
            return "The vacuum isn't linked any more, so nothing was sent."
        alert_only = bool(payload.get("alert_only"))  # F58d: a person said it's fixed
        try:
            robot = self.machines.vacuum(device)
            reading = await robot.read(device)
            done = []
            if reading.alert:
                await robot.resolve(device, reading.alert)
                done.append("cleared the vacuum's alert")
            if alert_only:
                return ALERT_CLEARED if done else ALREADY_FINE
            if not reading.settled:
                await robot.send_home(device)
                done.append("sent it back to its dock")
        except CantRead as exc:
            log.warning("Couldn't send the vacuum home: %s", exc)
            return "The vacuum couldn't be reached, so nothing was sent."
        if not done:
            return ALREADY_FINE
        said = " and ".join(done)
        return said[0].upper() + said[1:] + "."

    async def _clear_on_done(self, device_id: int, member: Member, task: Task) -> None:
        """F58d (bug #250): a chore said done while the robot may still show its alert.
        Sitting on its dock (or cleaning, or heading back), the alert's cleared now, their
        saying so being the yes, and a line says so. Anywhere else it's the card to clear
        it and send it home, as before: moving it is a bigger thing than clearing an alert."""
        device = self._device(device_id)
        if device is None:
            return
        app = self.machines.service(device.provider)
        try:
            reading = await self.machines.vacuum(device).read(device)
        except CantRead as exc:
            log.warning("Couldn't read the vacuum to clear its alert: %s", exc)
            await self._say_cleared(member, task, UNREACHED_TEXT, app)
            return
        if not reading.settled:
            await self._offer_home(device_id, member)
            return
        if not reading.alert:
            return
        outcome = await self.services.autonomy.stage(
            CATEGORY,
            member,
            CLEAR_SUMMARY,
            {"device": device.id, "alert_only": True},
            EXECUTOR,
            requested=True,
            expires=clock.now() + CARD_FOR,
        )
        if outcome.action.status != "done":
            return  # a card after all (the category asks): it says what it's for
        if outcome.message == ALERT_CLEARED:
            await self._say_cleared(member, task, CLEARED_TEXT)
        elif "couldn't be reached" in outcome.message:
            await self._say_cleared(member, task, UNREACHED_TEXT, app)

    async def _say_cleared(self, member: Member, task: Task, text: str, app: str = "") -> None:
        await self.services.outbox.send(
            member,
            text.format(title=task.title, app=app),
            priority=Priority.NORMAL,
            kind=KIND,
            dedupe_key=f"vacuum-cleared-{task.id}",
        )

    # ----- the nudge ------------------------------------------------------------------

    async def _nudge(
        self, task: Task, member: Member, not_before: datetime | None, deadline: datetime | None
    ) -> bool:
        row = self.db.one("SELECT * FROM vacuum_problems WHERE task_id = ?", (task.id,))
        if row is None:
            return False
        if row["status"] != "open":
            return True  # already handled; nothing to ask
        now = clock.now()
        kind, _, part = str(row["problem"]).partition(":")
        if kind == PART:
            text = _part_words(part, SENSORS_TEXT, RINSE_TEXT, PART_TEXT)
            text = text[0].upper() + text[1:] + RESETS
        else:
            text = TEXTS[kind].format(where=_where(row["room"]), detail=row["detail"])
            # Time-bound: due when it may go, so the daily limit doesn't hold it to morning.
            # Quiet hours, busy times and a pause still do.
            opened = datetime.fromisoformat(row["opened_at"])
            wait = AWAY_WAIT if kind == NOT_DOCKED else WAIT
            not_before = max(now, opened + wait, not_before or now)
            deadline = not_before
        self.board.withdraw_for(task, member)  # one nudge per problem waiting for them
        await self.board.send_nudge(
            task,
            member,
            text,
            kind=KIND,
            buttons=[
                Button(
                    FIXED if kind in HOME_AFTER else DONE,
                    "task",
                    {"task": task.id, "action": "done"},
                ),
                Button(LATER, "task", {"task": task.id, "action": "later", "minutes": LATER_FOR}),
                *self._buy_buttons([task.id], BUY_ONE),
            ],
            not_before=not_before,
            deadline=deadline,
        )
        return True

    async def _task_changed(self, task: Task, change: TaskChange, interactive: bool) -> None:
        """Done or taken off the list by a person (a tap, a word in chat): the problem's
        handled as far as Themi's concerned. If the robot still shows it, or sits off its
        dock, Themi offers to clear the alert and send it home."""
        if change not in ("done", "cancelled"):
            return
        row = self.db.one(
            "SELECT * FROM vacuum_problems WHERE task_id = ? AND status = 'open'", (task.id,)
        )
        if row is None:
            return
        self.db.execute(
            "UPDATE vacuum_problems SET status = 'done', closed_at = ? WHERE id = ?",
            (to_utc_iso(clock.now()), row["id"]),
        )
        kind, _, part = str(row["problem"]).partition(":")
        if self.machines.settled(int(row["device_id"]), kind, part):  # IN16c
            self.db.execute(
                "UPDATE vacuum_problems SET gone_at = closed_at WHERE id = ?", (row["id"],)
            )
        if change == "done" and task.assignee:
            member = self.store.get_member(task.assignee)
            if kind == PART:
                await self._reset_part(int(row["device_id"]), member, task, part)  # F115
            elif row["problem"] in ALERT_KINDS:
                await self._clear_on_done(int(row["device_id"]), member, task)  # F58d
            else:
                await self._offer_home(int(row["device_id"]), member)

    async def expired(self, why: str) -> None:
        for member in self.store.list_members():
            if member.is_admin:
                await self.services.outbox.send(
                    member,
                    EXPIRED_TEXT,
                    priority=Priority.NORMAL,
                    kind=KIND,
                    dedupe_key=f"roborock-expired-{clock.now().date().isoformat()}",
                )

    async def onto_wall(self) -> int:
        """Scheduler job: a problem still open once its nudge may go puts its chore on the
        wall's to-do list. Returns how many went on."""
        now = clock.now()
        put = 0
        for row in self.db.query(
            "SELECT p.*, t.off_displays FROM vacuum_problems p JOIN tasks t ON t.id = p.task_id "
            "WHERE p.status = 'open' AND t.off_displays = 1 AND t.status IN ('open', 'snoozed')"
        ):
            wait = AWAY_WAIT if row["problem"] == NOT_DOCKED else WAIT
            if datetime.fromisoformat(row["opened_at"]) + wait <= now:
                await self.board.put_on_displays(int(row["task_id"]))
                put += 1
        return put

    # ----- asked about ------------------------------------------------------------------

    def chores(self, device_id: int) -> list[str]:
        """Each open chore for the robot: whose it is, and whether they've been asked."""
        lines = []
        for row in self.db.query(
            "SELECT * FROM vacuum_problems WHERE device_id = ? AND status = 'open' "
            "AND task_id IS NOT NULL ORDER BY id",
            (device_id,),
        ):
            task = self._task(row)
            if task is None:
                continue
            if task.either:
                whose = self.board.together(task).any_of_you
            elif task.assignee is not None:
                whose = f"{self.store.get_member(task.assignee).name}'s"
            else:
                whose = "nobody's yet"
            asked = self.board.asked_at(task)
            when = (
                f"asked at {clock_words(to_local(asked, self._timezone()))}"
                if asked
                else "not asked yet"
            )
            lines.append(f"Open chore: {task.title}, {whose}, {when}.")
            stays = row["problem"] in ALERT_KINDS and self._clears(device_id)
            if stays and ALERT_STAYS not in lines:
                lines.append(ALERT_STAYS)  # F58d: why it hasn't ticked itself off
        return lines

    # ----- small things -------------------------------------------------------------------

    def _timezone(self) -> str:
        family = self.store.get_family()
        return family.timezone if family else "UTC"

    def _live(self, device_id: int, problem: str) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM vacuum_problems WHERE device_id = ? AND problem = ? "
            "AND gone_at IS NULL ORDER BY id",
            (device_id, problem),
        )

    def _task(self, row: dict[str, Any]) -> Task | None:
        if row["task_id"] is None:
            return None
        task = self.board.get(row["task_id"])
        return task if task.status in ("open", "snoozed") else None

    def _clears(self, device_id: int) -> bool:
        """Themi can clear its alerts (not through every service)."""
        device = self._device(device_id)
        return device is not None and self.machines.vacuum(device).clears_alerts

    def _device(self, device_id: int) -> Device | None:
        return next((d for d in self.machines.devices("vacuum") if d.id == device_id), None)

    def _admin(self) -> Member:
        return next(m for m in self.store.list_members() if m.is_admin)


def about(kind: str, detail: str, title: str, robot: str = "") -> bool:
    """F25a: a routine item's title names the robot and this problem ("Refill vacuum
    water"; "Replace the vac filter" for a worn filter)."""
    title = POSSESSIVE.sub("", title)  # "the vac's dustbin": "vac's" isn't "vac" otherwise
    if not words_in_common(f"{NAMES} {robot}", title):
        return False
    if kind == PART:
        part = detail.split()[-1]  # "main brush", "dock's water filter": the thing itself
        return bool(words_in_common(part, title) and words_in_common(SEEN_TO, title))
    return kind in ABOUT and bool(words_in_common(ABOUT[kind], title))


def _sorted(kind: str, detail: str) -> str:
    if kind == PART:
        text = _part_words(
            detail, "{part} were cleaned", "{part} was cleaned", "{part} was replaced"
        )
        return text[0].upper() + text[1:]
    return SORTED[kind]


def _title(kind: str, detail: str) -> str:
    if kind == PART:
        return _part_words(detail, SENSORS_TITLE, RINSE_TITLE, PART_TITLE)
    return TITLES[kind]


def _part(part: str) -> str:
    """ "the vacuum's filter"; "the vacuum dock's cleaning brush"."""
    return f"the vacuum {part}" if part.startswith("dock's ") else f"the vacuum's {part}"


def _part_words(part: str, sensors: str, rinsed: str, replaced: str) -> str:
    text = sensors if part == SENSORS else rinsed if part in RINSED else replaced
    return text.format(part=_part(part))


def _where(room: str | None) -> str:
    """ " in the kitchen", from the Roborock app's room name ("Kitchen"; "Erin's room")."""
    if not room:
        return ""
    if "'" in room:
        return f" in {room}"
    return f" in the {room.lower()}"
