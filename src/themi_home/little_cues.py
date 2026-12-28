"""KL2 (Little Plan): bring-her-in cues. When a parent's chore comes up that a small child
can join, Themi says so in one line, with a way she could help at her age:

    Fold the laundry at 4. She could match the socks.

At most two a day for each child, one per chore, to the parent whose chore it is, near its
time, and only while their energy timing says a slower chore is fine (held when their
capacity reads low: bringing a toddler in makes a chore slower). "Thanks" and "Not this one";
a cue nobody answers just goes away, with no follow-up. "Not this one" three times in a row
for one chore stops cues for it until a parent turns them back on (the help page).

Outbox kind `child.cue`, to the parent, never to her. Nothing about her is kept: which chore
was cued and the answer, for the wave-off rule.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock, region
from themi.accounts import Child, Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.energy.model import EnergyModel, band_for
from themi.localtime import to_utc_iso
from themi.standard.tasks import Task, TaskBoard
from themi_home import keys
from themi_home.little import STAGE, HelpEntry, HelpLibrary, LittleSettings

KIND = "child.cue"
BUTTON = "little_cue"
A_DAY = 2  # cues a child a day, at most
STOP_AFTER = 3  # "Not this one" in a row for one chore
AHEAD = timedelta(minutes=60)  # a timed chore's cue comes in the hour before it
UNTIMED_FROM = time(9)  # a chore with no time: from 9, when the outbox finds a good moment
LAST = time(19)  # nothing after 7 in the evening


def at_words(at: time) -> str:
    return f"at {region.clock(at, half=False)}"


@dataclass(frozen=True)
class Stopped:
    child: Child
    task_id: int
    title: str


class Cues:
    """KL2 (`keys.little_cues`)."""

    def __init__(self, services: Services, library: HelpLibrary) -> None:
        self.services = services
        self.library = library
        self.store = services.store
        self.db = services.store.db

    def zone(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def board(self) -> TaskBoard | None:
        return self.services.maybe(keys.taskboard)

    # ----- the rule for one chore --------------------------------------------------------

    def _answers(self, child_id: int, task_id: int) -> list[str]:
        """Her answers for this chore since a parent last turned its cues back on, newest
        first (unanswered cues don't count either way)."""
        restart = self.db.one(
            "SELECT MAX(restarted_at) AS at FROM little_cue_restarts "
            "WHERE child_id = ? AND task_id = ?",
            (child_id, task_id),
        )
        since = restart["at"] if restart and restart["at"] else ""
        rows = self.db.query(
            "SELECT answer FROM little_cues WHERE child_id = ? AND task_id = ? "
            "AND answer IS NOT NULL AND answered_at > ? ORDER BY answered_at DESC LIMIT ?",
            (child_id, task_id, since, STOP_AFTER),
        )
        return [r["answer"] for r in rows]

    def stopped(self, child_id: int, task_id: int) -> bool:
        answers = self._answers(child_id, task_id)
        return len(answers) == STOP_AFTER and all(a == "not_this" for a in answers)

    def stopped_list(self) -> list[Stopped]:
        children = self.services.get(keys.children)
        found: list[Stopped] = []
        for child in children.in_stage_now(STAGE):
            rows = self.db.query(
                "SELECT task_id, MAX(task_title) AS title FROM little_cues WHERE child_id = ? "
                "GROUP BY task_id ORDER BY title",
                (child.id,),
            )
            found += [
                Stopped(child, r["task_id"], r["title"])
                for r in rows
                if self.stopped(child.id, r["task_id"])
            ]
        return found

    def turn_back_on(self, member: Member, child_id: int, task_id: int) -> None:
        children = self.services.get(keys.children)
        if not children.can_act_for(member.id, child_id):
            raise PermissionError("only a parent can turn those back on")
        self.db.execute(
            "INSERT INTO little_cue_restarts (child_id, task_id, restarted_by, restarted_at) "
            "VALUES (?, ?, ?, ?)",
            (child_id, task_id, member.id, to_utc_iso(clock.now())),
        )

    # ----- sending -----------------------------------------------------------------------

    def _sent_today(self, child_id: int, day: date) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM little_cues WHERE child_id = ? AND day = ?",
            (child_id, day.isoformat()),
        )

    def _owner(self, task: Task, guardians: list[Member]) -> Member | None:
        """The parent whose chore it is; a chore for either of them, the one with more room."""
        by_id = {g.id: g for g in guardians}
        if task.assignee in by_id and not (task.shared or task.either):
            return by_id[task.assignee]
        guardians = [g for g in guardians if not task.for_some or g.id in task.people]
        energy = self.services.energy
        if not guardians:
            return None
        if not isinstance(energy, EnergyModel):
            return guardians[0]
        return max(guardians, key=lambda g: energy.capacity(g))

    def _room(self, member: Member) -> bool:
        """Their energy timing says a slower chore is fine now: held when capacity is low."""
        energy = self.services.energy
        return not isinstance(energy, EnergyModel) or band_for(energy.capacity(member)) != "low"

    def due_now(self, child: Child, now: datetime) -> list[tuple[Task, Member, HelpEntry]]:
        """The chores she could be brought into now, each with whose it is and the way."""
        board = self.board()
        if board is None:
            return []
        zone = self.zone()
        local = now.astimezone(zone)
        today, hour = local.date(), local.time()
        if hour >= LAST:
            return []
        months = child.age_months(today)
        children = self.services.get(keys.children)
        guardians = children.guardians(child.id)
        seen: set[int] = set()
        found: list[tuple[Task, Member, HelpEntry]] = []
        for guardian in guardians:
            for task in board.open_for(guardian):
                if task.id in seen or task.due_on != today or task.medicine:
                    continue
                seen.add(task.id)
                at = board.time_of(task, today)
                if at is None:
                    if hour < UNTIMED_FROM:
                        continue
                else:
                    starts = datetime.combine(today, at, zone)
                    if not starts - AHEAD <= local <= starts:
                        continue
                ways = self.library.for_chore(task.title, months)
                owner = self._owner(task, guardians)
                if ways and owner is not None:
                    found.append((task, owner, ways[0]))
        return found

    def text(self, child: Child, task: Task, way: HelpEntry, at: time | None) -> str:
        title = task.title.strip().rstrip(".")
        title = title[:1].upper() + title[1:]
        when = at_words(at) if at is not None else "today"
        line = child.spoken(way.line, either=True)  # F87
        others = self.services.get(keys.children).in_stage_now(STAGE)
        subject = child.spoken("She ")
        if len(others) > 1 and line.startswith(subject):
            line = f"{child.called} {line.removeprefix(subject)}"
        return f"{title} {when}. {line}"

    async def send_due(self) -> None:
        if not self.store.household(LittleSettings).cues:
            return
        now = clock.now()
        today = now.astimezone(self.zone()).date()
        children = self.services.get(keys.children)
        board = self.board()
        for child in children.in_stage_now(STAGE):
            if not children.with_us(child.id, now):  # HH19
                continue
            sent = self._sent_today(child.id, today)
            if len(sent) >= A_DAY:
                continue
            cued = {r["task_id"] for r in sent}
            left = A_DAY - len(sent)
            for task, owner, way in self.due_now(child, now):
                if left == 0:
                    break
                if task.id in cued or self.stopped(child.id, task.id) or not self._room(owner):
                    continue
                at = board.time_of(task, today) if board else None
                cue_id = self.db.execute(
                    "INSERT INTO little_cues (child_id, member_id, task_id, task_title, help_id, "
                    "day, sent_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (child.id, owner.id, task.id, task.title, way.id, today.isoformat(),
                     to_utc_iso(now)),
                )  # fmt: skip
                ends = (
                    datetime.combine(today, at, self.zone()) + timedelta(minutes=30)
                    if at is not None
                    else datetime.combine(today, LAST, self.zone())
                )
                await self.services.outbox.send(
                    owner,
                    self.text(child, task, way, at),
                    priority=Priority.LOW,
                    kind=KIND,
                    buttons=[
                        Button("Thanks", BUTTON, {"cue": cue_id, "answer": "thanks"}),
                        Button("Not this one", BUTTON, {"cue": cue_id, "answer": "not_this"}),
                    ],
                    expires=ends,  # nobody answered: it just goes away
                    dedupe_key=f"little-cue:{cue_id}",
                )
                cued.add(task.id)
                left -= 1

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload: dict[str, Any] = event.button.payload
        row = self.db.one("SELECT * FROM little_cues WHERE id = ?", (int(payload["cue"]),))
        if row is None or payload.get("answer") not in ("thanks", "not_this"):
            return
        member, outbox = event.member, self.services.outbox
        children = self.services.get(keys.children)
        if not children.can_act_for(member.id, row["child_id"]):
            await outbox.send(member, "That button isn't yours to use.", priority=Priority.REPLY)
            return
        self.db.execute(
            "UPDATE little_cues SET answer = ?, answered_at = ? WHERE id = ?",
            (payload["answer"], to_utc_iso(clock.now()), row["id"]),
        )
        if payload["answer"] == "thanks":
            return  # nothing to say back: the tap is the answer
        if self.stopped(row["child_id"], row["task_id"]):
            await outbox.send(
                member,
                f"Okay. No more of these for {row['task_title']}. They can come back from "
                + self.store.get_child(row["child_id"]).spoken("Ways she can help")
                + " on the website.",
                priority=Priority.REPLY,
                kind=KIND,
            )
