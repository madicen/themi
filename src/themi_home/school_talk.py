"""KS3 (School Age Plan, "What needs doing?"): her side of the wall mic.

A School age child with her column on the wall (the `wall_column` grant) can talk at the wall
too, but not to the agent: she has no chat at this stage. What she says is answered here,
within her grants, by plain matching. No model reads it (a said line is only transcribed),
and it's never logged, never evidence about anyone, and gone at the day's end. The only thing
kept is a chore she picks.

"What needs doing?" names two or three family chores due now that the help library has a way
for at her age. She picks one or none. One she picks is hers for that day only: in her column,
off the list of whoever had it, and never a chosen job. Themi never asks how she feels, never
reads her mood, and says nothing more if she picks none.

KS5 and KS9 add what else she may ask (`HerTalk.intents`).
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from themi import clock
from themi.accounts import Child
from themi.standard.tasks import Task
from themi_home.privacy_scope import EVERYONE, FAMILY, scope_sql
from themi_home.school import SchoolJobs

ASK = re.compile(
    r"what needs doing|what (?:can|could|should) i do|anything (?:to do|i can do|i can help)|"
    r"can i help|what'?s to do|any jobs"
)
NONE = re.compile(r"^(?:none|no|nope|nothing|no thanks|not now|not today|none of them)\b")
ORDINALS = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "last": -1}
SMALL = {"the", "a", "an", "i", "ll", "do", "will", "can", "please", "one", "it", "out", "up"}
SHOWN = 3
JUST_SAID = timedelta(minutes=2)  # KT1: a Tween's private exchange stays on the sheet this long
# Her set-aside picks, for the board: off whoever's list while they're hers today
PICKED = "SELECT task_id FROM child_day_picks"

# (child, what she said) -> an answer, or None when it isn't for this one
Intent = Callable[[Child, str], str | None]


@dataclass(frozen=True)
class Line:
    mine: bool
    text: str
    at: datetime | None = None


def _words(text: str) -> set[str]:
    return set("".join(c if c.isalnum() else " " for c in text.casefold()).split()) - SMALL


class HerTalk:
    """KS3: what a School age child says at the wall, answered within her grants."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.db = jobs.db
        self.intents: list[Intent] = [self._need, self._pick]
        self._offers: dict[int, tuple[date, list[int]]] = {}
        self._lines: dict[int, tuple[date, list[Line]]] = {}
        self.said_as = ""
        # SY6: a view of the wall's an answer opens, once, in place of the sheet
        self.opens = ""
        # KT7: what an answer starts that has to be awaited (through the trust tiers), run
        # by `settle` straight after it
        self.after: list[Callable[[], Awaitable[None]]] = []

    async def settle(self) -> None:
        while self.after:
            await self.after.pop(0)()

    def opened(self) -> str:
        """SY6: what the answer just given opens, "" for nothing."""
        found, self.opens = self.opens, ""
        return found

    def talkers(self) -> list[Child]:
        """The children who may talk at the wall: School age, with her column there."""
        return self.jobs.wall_children()

    def lines(self, child_id: int) -> list[Line]:
        """Today's exchange, for the sheet only: held in memory, never stored. KT1: a Tween
        whose chat isn't the family's sees only what she just said, for a couple of minutes,
        so whoever taps her name later doesn't read it."""
        day, found = self._lines.get(child_id, (None, []))
        if day != self.jobs.today():
            return []
        if self.jobs.scope_for(child_id, "chat") != FAMILY:
            since = clock.now() - JUST_SAID
            return [line for line in found if line.at is not None and line.at >= since]
        return list(found)

    def answer(self, child: Child, said: str) -> str:
        text = " ".join(said.split()).strip()
        if not text:
            return ""
        plain = text.casefold().rstrip("?.! ")
        self.opens = ""
        self.said_as = text  # her own casing, for an intent that keeps a name ("Priya's")
        reply = next(
            (r for intent in self.intents if (r := intent(child, plain)) is not None),
            "You can ask me what needs doing.",
        )
        today = self.jobs.today()
        day, found = self._lines.get(child.id, (today, []))
        found = found if day == today else []
        now = clock.now()
        pair = [Line(True, text, now), Line(False, reply, now)]
        self._lines[child.id] = (today, [*found, *pair][-10:])
        return reply

    # ----- what needs doing ------------------------------------------------------------

    def ready_now(self, child: Child) -> list[Task]:
        """Two or three family chores due now that the help library has a way for at her
        age, the most overdue first."""
        library = self.jobs.library()
        if library is None:
            return []
        today = self.jobs.today()
        months = child.age_months(today)
        board = self.jobs.board()
        seen: dict[int, Task] = {}
        for member in self.jobs.store.list_members():
            for task in board.open_for(member):
                if (
                    task.status == "open"
                    and not task.medicine
                    and not task.off_displays
                    and task.due_on is not None
                    and task.due_on <= today
                    and library.for_chore(task.title, months)
                ):
                    seen.setdefault(task.id, task)
        ordered = sorted(seen.values(), key=lambda t: (t.due_on or today, t.id))
        return ordered[:SHOWN]

    def _need(self, child: Child, plain: str) -> str | None:
        if not ASK.search(plain):
            return None
        ready = self.ready_now(child)
        self._offers[child.id] = (self.jobs.today(), [t.id for t in ready])
        if not ready:
            return "Nothing needs doing right now."
        names = [t.title.strip().rstrip(".") for t in ready]
        if len(names) == 1:
            return f"One thing is ready now: {names[0]}. You can do it, or not."
        listed = ", ".join(names[:-1]) + f" and {names[-1]}"
        count = "Two" if len(names) == 2 else "Three"
        return f"{count} things are ready now: {listed}. Any of them, or none."

    def _pick(self, child: Child, plain: str) -> str | None:
        day, offered = self._offers.get(child.id, (None, []))
        if day != self.jobs.today() or not offered:
            return None
        if NONE.search(plain):
            self._offers.pop(child.id, None)
            return "Okay."
        board = self.jobs.board()
        tasks = [board.get(t) for t in offered]
        chosen = None
        for word, at in ORDINALS.items():
            if re.search(rf"\b{word}\b", plain) and -len(tasks) <= at < len(tasks):
                chosen = tasks[at]
        if chosen is None:
            said = _words(plain)
            scored = [(len(said & _words(t.title)), t) for t in tasks]
            best = max(scored, key=lambda s: s[0], default=(0, None))
            chosen = best[1] if best[0] else None
        if chosen is None:
            return None
        self._offers.pop(child.id, None)
        self.db.execute(
            "INSERT OR IGNORE INTO child_day_picks (child_id, task_id, day, picked_at, "
            "privacy_scope) VALUES (?, ?, ?, ?, ?)",
            (child.id, chosen.id, self.jobs.today().isoformat(), clock.now().isoformat(),
             self.jobs.scope_for(child.id, "jobs")),
        )  # fmt: skip
        return f"{chosen.title.strip().rstrip('.')} is in your column for today."

    def picks(self, child_id: int, audience: str = EVERYONE) -> list[int]:
        """Hers for today that `audience` may see (KT1: the wall is the family's)."""
        rows = self.db.query(
            "SELECT task_id FROM child_day_picks WHERE child_id = ? AND day = ? AND "
            f"{scope_sql(audience)} ORDER BY picked_at",
            (child_id, self.jobs.today().isoformat()),
        )
        return [r["task_id"] for r in rows]

    def tidy(self) -> None:
        """Yesterday's picks end: back on the lists of whoever had them."""
        self.db.execute(
            "DELETE FROM child_day_picks WHERE day < ?", (self.jobs.today().isoformat(),)
        )
