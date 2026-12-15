"""KT6 (Children: Tween Plan): projects and focus.

A school project split into steps, with the dates she picks, by voice at the wall:

- "new project: volcano model, due April 10"
- "add a step to volcano model: build the cone by Friday"
- "what's next for volcano model?"
- "build the cone is done"

Steps never remind her: a reminder is hers to ask for (KS5, "remind me to build the cone at
4"). A project keeps her privacy choice for projects (the family's, to start with): the
family's show their next step in her column on the wall.

Focus: on the wall's focus sheet she starts a body double session as her (the same feature
the adults use), on one of her steps or her own words. It runs on the wall; nothing reaches
a chat she doesn't have, and her sessions aren't read for energy (`body_double.py`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from themi import clock
from themi.accounts import Child
from themi.localtime import to_utc_iso
from themi_home.privacy_scope import EVERYONE, said_scope, scope_sql
from themi_home.school import SchoolJobs

NEW = re.compile(r"^(?:new|start a|i have a|make a) project:? (.+?),? due (.+)$")
STEP = re.compile(r"^add a step to (?:my )?(.+?)(?: project)?: (.+?) by (.+)$")
NEXT = re.compile(r"^what'?s? (?:is )?next (?:for|on) (?:my )?(.+?)(?: project)?$")
DONE = re.compile(r"^(?:i (?:did|finished) )?(.+?)(?: is)? (?:done|finished)$")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = (
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december",
)  # fmt: skip


def day_from(said: str, today: date) -> date | None:
    """Her day: "today", "tomorrow", a weekday (the next one), "April 10", "4/10"."""
    said = said.strip().casefold().removeprefix("on ").removeprefix("next ").strip(" .")
    if said == "today":
        return today
    if said == "tomorrow":
        return today + timedelta(days=1)
    if said in WEEKDAYS:
        ahead = (WEEKDAYS.index(said) - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead)
    found = re.match(r"^([a-z]+) (\d{1,2})(?:st|nd|rd|th)?$", said)
    if found:
        month = next((n for n, m in enumerate(MONTHS, 1) if m.startswith(found.group(1)[:3])), 0)
        if month:
            return _next(today, month, int(found.group(2)))
    found = re.match(r"^(\d{1,2})/(\d{1,2})$", said)
    if found:
        return _next(today, int(found.group(1)), int(found.group(2)))
    return None


def _next(today: date, month: int, day: int) -> date | None:
    for year in (today.year, today.year + 1):
        try:
            at = date(year, month, day)
        except ValueError:
            return None
        if at >= today:
            return at
    return None


def _when(day: date) -> str:
    return f"{day:%a %b} {day.day}"


@dataclass(frozen=True)
class Step:
    id: int
    text: str
    due_on: date
    done: bool


@dataclass(frozen=True)
class Project:
    id: int
    child_id: int
    title: str
    due_on: date
    scope: str
    steps: tuple[Step, ...]

    @property
    def next_step(self) -> Step | None:
        return next((s for s in self.steps if not s.done), None)


class HerProjects:
    """KT6 (on `SchoolJobs.projects`)."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.db = jobs.db

    def projects(self, child_id: int, audience: str = EVERYONE) -> list[Project]:
        found = []
        for row in self.db.query(
            f"SELECT * FROM child_projects WHERE child_id = ? AND done_at IS NULL AND "
            f"{scope_sql(audience)} ORDER BY due_on, id",
            (child_id,),
        ):
            steps = tuple(
                Step(r["id"], r["text"], date.fromisoformat(r["due_on"]), r["done_at"] is not None)
                for r in self.db.query(
                    "SELECT * FROM child_project_steps WHERE project_id = ? ORDER BY due_on, id",
                    (row["id"],),
                )
            )
            due = date.fromisoformat(row["due_on"])
            found.append(
                Project(row["id"], row["child_id"], row["title"], due, row["privacy_scope"], steps)
            )
        return found

    def step(self, step_id: int, child_id: int) -> Step | None:
        row = self.db.one(
            "SELECT s.* FROM child_project_steps s JOIN child_projects p ON p.id = s.project_id "
            "WHERE s.id = ? AND p.child_id = ?",
            (step_id, child_id),
        )
        if row is None:
            return None
        return Step(row["id"], row["text"], date.fromisoformat(row["due_on"]),
                    row["done_at"] is not None)  # fmt: skip

    def _find(self, child_id: int, title: str) -> dict | None:  # type: ignore[type-arg]
        return self.db.one(
            "SELECT * FROM child_projects WHERE child_id = ? AND title = ? COLLATE NOCASE "
            "AND done_at IS NULL",
            (child_id, " ".join(title.split())),
        )

    # ----- her words -----------------------------------------------------------------------

    def intent(self, child: Child, plain: str) -> str | None:
        text, scope = said_scope(plain)
        today = self.jobs.today()
        if found := NEW.match(text):
            title, when = " ".join(found.group(1).split())[:60], day_from(found.group(2), today)
            if when is None:
                return "When is it due? Say it like 'due Friday' or 'due April 10'."
            if self._find(child.id, title) is not None:
                return f"You have a {title} project already."
            self.db.execute(
                "INSERT INTO child_projects (child_id, title, due_on, privacy_scope, made_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (child.id, title, when.isoformat(),
                 scope or self.jobs.scope_for(child.id, "projects"), to_utc_iso(clock.now())),
            )  # fmt: skip
            return (
                f"Okay: {title}, due {_when(when)}. What are its steps? Say 'add a step to "
                f"{title}: what to do by when'."
            )
        if found := STEP.match(text):
            row = self._find(child.id, found.group(1))
            if row is None:
                return f"You don't have a {found.group(1)} project."
            when = day_from(found.group(3), today)
            if when is None:
                return "By when? Say it like 'by Friday' or 'by April 5'."
            words = " ".join(found.group(2).split())[:80]
            self.db.execute(
                "INSERT INTO child_project_steps (project_id, text, due_on) VALUES (?, ?, ?)",
                (row["id"], words, when.isoformat()),
            )
            late = " That's after the project is due." if when.isoformat() > row["due_on"] else ""
            return f"Added: {words}, by {_when(when)}.{late}"
        if found := NEXT.match(text):
            row = self._find(child.id, found.group(1))
            if row is None:
                return None
            project = next(p for p in self.projects(child.id, "her") if p.id == row["id"])
            step = project.next_step
            if step is None:
                return f"Nothing left on {project.title}. Due {_when(project.due_on)}."
            return f"Next for {project.title}: {step.text}, by {_when(step.due_on)}."
        if found := DONE.match(text):
            words = " ".join(found.group(1).split())
            done = self.db.update(
                "UPDATE child_project_steps SET done_at = ? WHERE done_at IS NULL AND text = ? "
                "COLLATE NOCASE AND project_id IN (SELECT id FROM child_projects WHERE "
                "child_id = ?)",
                (to_utc_iso(clock.now()), words, child.id),
            )
            return f"Done: {words}." if done else None
        return None
