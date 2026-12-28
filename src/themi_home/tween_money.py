"""KT8 (Children: Tween Plan): savings goals.

Off to start: the Tween module's **The family gives an allowance**. With it on, she keeps a
jar at the wall, with a goal she sets ("I'm saving for a skateboard, $60"), and says what she
puts in or takes out ("I put in $5", "I spent $3"). Themi only keeps her count: no bank, no
payments, and nothing from her jobs. A job never earns money here and nothing counts her
jobs (the help library's rule: no rewards or points for them).

The jar keeps her privacy choice for it (with her parents, to start with): her parents see
it on her day (`child_today`); on the wall's column only when she makes it the family's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from themi import clock, region
from themi.accounts import Child
from themi.localtime import to_utc_iso
from themi.storage.db import Database
from themi_home.privacy_scope import EVERYONE, said_scope, scope_sql
from themi_home.school import SchoolJobs

AMOUNT = r"[$€£¥₩₹]?(\d{1,7}(?:\.\d{2})?)(?: dollars| bucks| pounds| quid| euros| yen)?"
GOAL = (
    re.compile(rf"^i'?m saving (?:up )?for (?:a |an |the )?(.+?),? {AMOUNT}$"),
    re.compile(rf"^my (?:savings )?goal(?: is)?:? (?:a |an |the )?(.+?),? {AMOUNT}$"),
)
PUT_IN = re.compile(
    rf"^(?:i )?(?:put|add(?:ed)?|saved?) (?:in )?{AMOUNT}(?: in| to| into)?(?: my jar)?$"
)
TAKE_OUT = re.compile(
    rf"^(?:i )?(?:took|take|spent|spend) (?:out )?{AMOUNT}(?: out)?(?: of my jar)?$"
)
ASK = re.compile(r"how'?s my (?:savings )?jar|how much (?:have i|did i|i'?ve) saved?|my jar$")
MOST = 1_000_000  # cents: a jar's count stays sensible


def cents(said: str) -> int:
    return round(float(said) * 100)


def money(amount: int) -> str:
    return region.money(amount, whole=amount % 100 == 0)


@dataclass(frozen=True)
class Jar:
    child_id: int
    goal: str
    goal_cents: int
    saved_cents: int
    scope: str

    @property
    def words(self) -> str:
        if not self.goal:
            return f"{money(self.saved_cents)} saved."
        if self.saved_cents >= self.goal_cents:
            return f"You've got it: {money(self.saved_cents)} for {self.goal}."
        left = self.goal_cents - self.saved_cents
        return (
            f"Saving for {self.goal}: {money(self.saved_cents)} of {money(self.goal_cents)}. "
            f"{money(left)} to go."
        )


def any_saved(db: Database) -> bool:
    return bool(db.scalar("SELECT 1 FROM child_money LIMIT 1"))


class SavingsJar:
    """KT8 (on `SchoolJobs.money`)."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.db = jobs.db

    def on(self) -> bool:
        from themi_home.tween import TweenSettings

        return self.jobs.store.household(TweenSettings).allowance

    def jar(self, child_id: int, audience: str = EVERYONE) -> Jar | None:
        if not self.on():
            return None
        row = self.db.one(
            f"SELECT * FROM child_money WHERE child_id = ? AND {scope_sql(audience)}",
            (child_id,),
        )
        if row is None:
            return None
        return Jar(row["child_id"], row["goal"], row["goal_cents"], row["saved_cents"],
                   row["privacy_scope"])  # fmt: skip

    def _save(self, child: Child, scope: str | None, **columns: object) -> None:
        sets = ", ".join(f"{name} = excluded.{name}" for name in columns)
        names = ", ".join(columns)
        marks = ", ".join("?" for _ in columns)
        self.db.execute(
            f"INSERT INTO child_money (child_id, privacy_scope, updated_at, {names}) "
            f"VALUES (?, ?, ?, {marks}) ON CONFLICT (child_id) DO UPDATE SET {sets}, "
            "updated_at = excluded.updated_at"
            + (", privacy_scope = excluded.privacy_scope" if scope else ""),
            (child.id, scope or self.jobs.scope_for(child.id, "money"),
             to_utc_iso(clock.now()), *columns.values()),
        )  # fmt: skip

    def intent(self, child: Child, plain: str) -> str | None:
        if not self.on():
            return None  # no allowance: no jar, and nothing to say about one
        text, scope = said_scope(plain)
        mine = self.jar(child.id, "her")
        saved = mine.saved_cents if mine else 0
        if found := next((m for p in GOAL if (m := p.match(text))), None):
            goal, amount = " ".join(found.group(1).split())[:60], cents(found.group(2))
            if not 0 < amount <= MOST:
                return "That's more than a jar holds here."
            article = "an" if goal[:1] in "aeiou" else "a"
            self._save(child, scope, goal=f"{article} {goal}", goal_cents=amount)
            return self.jar(child.id, "her").words  # type: ignore[union-attr]
        if found := PUT_IN.match(text):
            self._save(child, scope, saved_cents=min(saved + cents(found.group(1)), MOST))
            return self.jar(child.id, "her").words  # type: ignore[union-attr]
        if found := TAKE_OUT.match(text):
            taken = cents(found.group(1))
            if taken > saved:
                return f"Your jar has {money(saved)}."
            self._save(child, scope, saved_cents=saved - taken)
            return self.jar(child.id, "her").words  # type: ignore[union-attr]
        if ASK.search(text):
            if mine is None:
                return (
                    "Your jar's empty. Tell me what you're saving for: 'I'm saving for a "
                    "book, $12'."
                )
            return mine.words
        return None

    def for_parents(self, child: Child, audience: str) -> str:
        found = self.jar(child.id, audience)
        if found is None or not found.goal:
            return ""
        return f"Saving for {found.goal}: {money(found.saved_cents)} of {money(found.goal_cents)}"
