"""KS4 (School Age Plan, "Mock: the parents' side"): the quiet slip note.

A chosen job a day late (its round was due yesterday or before and still isn't done): one
parent hears once, in the evening, and decides whether to mention it. It goes to the parent
whose evening is freer by the energy timing, never to her and never on the wall. Its buttons,
"I'll talk to her", "I did it" (the parent did the job: the round closes as theirs) and
"Leave it", close the note the same way, and Themi doesn't follow either up: what happens next
is between the parent and the child. Once for each job: one that keeps slipping waits for the
next choosing.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from themi import clock
from themi.accounts import Child, Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.energy.model import EnergyModel
from themi_home import keys
from themi_home.school import Job, SchoolJobs

KIND = "child.job_slip"
BUTTON = "school_slip"
EVENING = time(19)  # from 7 pm
LATE = time(21, 30)  # and not after half past nine
ANSWERS = {"talk": "I'll talk to her", "did_it": "I did it", "leave": "Leave it"}
CLOSED = "Okay. Nothing more about it."


def _day_words(until: date) -> str:
    return f"{until:%B} {until.day}"


class Slips:
    """KS4: one quiet evening note to one parent for a job a day late."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.services = jobs.services
        self.db = jobs.db

    def late(self, child: Child, today: date) -> list[tuple[Job, Any]]:
        """Her jobs whose round was due yesterday or before and isn't done yet."""
        board = self.jobs.board()
        found = []
        for job in self.jobs.jobs(child.id):
            task = board.get(job.task_id)
            if task.status == "open" and task.due_on is not None and task.due_on < today:
                found.append((job, task))
        return found

    def parent_for(self, child: Child) -> Member | None:
        """The guardian whose evening is freer by the energy timing."""
        guardians = self.jobs.children.guardians(child.id)
        if not guardians:
            return None
        energy = self.services.energy
        if not isinstance(energy, EnergyModel):
            return guardians[0]
        return max(guardians, key=lambda g: energy.capacity(g))

    def text(self, child: Child, job: Job, task: Any, today: date) -> str:
        title = task.title.strip().rstrip(".")
        when = "yesterday or today" if task.due_on == today - timedelta(days=1) else "for a while"
        # It opens with what happened: a line opening with the chore's verb would read as a
        # command (the PDA phrasing would turn it into "Up next: ...").
        return (
            f"Not done {when}: {title}. It's one of {child.called}'s jobs until "
            f"{_day_words(job.until_day)}. Up to you whether to mention it."
        )

    async def send_due(self) -> None:
        """The job: in the evening, one note for each newly late job."""
        now = clock.now().astimezone(self.jobs.zone())
        if not EVENING <= now.time() <= LATE:
            return
        today = now.date()
        for child in self.jobs.school_age():
            if not self.jobs.children.with_us(child.id, now):  # HH19
                continue
            for job, task in self.late(child, today):
                due = datetime.combine(task.due_on, EVENING, self.jobs.zone())
                if not self.jobs.children.with_us(child.id, due):
                    continue  # HH19: due while she was away: nothing to say about it
                if self.db.one("SELECT 1 FROM child_job_slips WHERE job_id = ?", (job.id,)):
                    continue  # once for each job: it waits for the next choosing
                parent = self.parent_for(child)
                if parent is None:
                    continue
                self.db.execute(
                    "INSERT INTO child_job_slips (job_id, child_id, parent_id, sent_at) "
                    "VALUES (?, ?, ?, ?)",
                    (job.id, child.id, parent.id, clock.now().isoformat()),
                )
                ends = datetime.combine(today + timedelta(days=1), time(9), self.jobs.zone())
                await self.services.outbox.send(
                    parent,
                    self.text(child, job, task, today),
                    priority=Priority.NORMAL,  # the evening is when it's for: not held over
                    kind=KIND,
                    buttons=[
                        Button(child.spoken(label), BUTTON, {"job": job.id, "answer": answer})
                        for answer, label in ANSWERS.items()
                    ],
                    expires=ends,
                    dedupe_key=f"school-slip:{job.id}",
                )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload: dict[str, Any] = event.button.payload
        answer = str(payload.get("answer", ""))
        row = self.db.one("SELECT * FROM child_job_slips WHERE job_id = ?", (int(payload["job"]),))
        if row is None or answer not in ANSWERS:
            return
        member, outbox = event.member, self.services.outbox
        if not self.jobs.children.can_act_for(member.id, row["child_id"]):
            await outbox.send(member, "That button isn't yours to use.", priority=Priority.REPLY)
            return
        if row["closed_at"] is not None:
            return  # closed already: nothing more about it
        self.db.execute(
            "UPDATE child_job_slips SET closed_how = ?, closed_at = ? WHERE job_id = ?",
            (answer, clock.now().isoformat(), row["job_id"]),
        )
        if answer == "did_it":
            task_id = self.db.scalar(
                "SELECT task_id FROM child_jobs WHERE id = ?", (row["job_id"],)
            )
            board = self.services.get(keys.taskboard)
            if task_id is not None:
                await board.complete(int(task_id), member)
        await outbox.send(member, CLOSED, priority=Priority.REPLY, kind=KIND)
