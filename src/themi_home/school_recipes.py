"""KS8 (Children: School Age Plan): her recipe night.

Once a week (the day on the module page, "Her recipe night"), the dish one of her parents
cooks that evening is cooked with her: the cook screen says "Allie's recipe night", and the
steps tagged as hers (KL7) carry her name. When it's finished, the recipe is kept as hers:
the recipe page says "Allie's recipe", and when it goes into the family cookbook (RC5) its
entry says so too ("Allie's recipe."). Nothing counts her nights or her steps.
"""

from __future__ import annotations

from datetime import time
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Child, NotFound
from themi.localtime import to_utc_iso
from themi_home.school import SchoolJobs, SchoolSettings

if TYPE_CHECKING:
    from themi_home.cooking import Session

EVENING = time(15)  # a dish started from 3 pm on her night is hers
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class RecipeNight:
    """KS8 (on `SchoolJobs.recipe_night`)."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.services = jobs.services
        self.db = jobs.db

    def night(self) -> int | None:
        said = self.jobs.store.household(SchoolSettings).recipe_night.strip().casefold()
        return DAYS.index(said) if said in DAYS else None

    def with_her(self, session: Session) -> list[Child]:
        """The School age children this session is cooked with: her night, from 3 pm, and
        one of her parents is cooking."""
        day = self.night()
        if day is None or session.started_at is None:
            return []
        started = session.started_at.astimezone(self.jobs.zone())
        if started.weekday() != day:
            return []
        return [
            c
            for c in self.jobs.school_age()
            if any(g.id == session.member_id for g in self.jobs.children.guardians(c.id))
            and (started.time() >= EVENING or self.her_dinner(c, session))
        ]

    def her_dinner(self, child: Child, session: Session) -> bool:
        """KT7: the dish she picked for tonight (her dinner night), at any hour."""
        dinner = self.jobs.dinner
        if dinner is None or session.started_at is None:
            return False
        on = session.started_at.astimezone(self.jobs.zone()).date()
        return dinner.picked(child.id, session.recipe_id, on)

    def dinner_night(self, session: Session) -> bool:
        """KT7: the cook screen says "dinner night": it's the dish one of them picked."""
        return any(self.her_dinner(c, session) for c in self.with_her(session))

    def names(self, session: Session) -> str:
        return " and ".join(c.called for c in self.with_her(session))

    def on_end(self, session: Session, outcome: str) -> None:
        """Cooking's end listener: a finished dish on her night is her recipe."""
        if outcome != "finished":
            return
        for child in self.with_her(session):
            self.db.execute(
                "INSERT OR IGNORE INTO child_recipes (recipe_id, child_id, made_at) "
                "VALUES (?, ?, ?)",
                (session.recipe_id, child.id, to_utc_iso(clock.now())),
            )

    def whose(self, recipe_id: int) -> str:
        """ "Allie", whose recipe it is, or ""."""
        names = []
        for row in self.db.query(
            "SELECT child_id FROM child_recipes WHERE recipe_id = ? ORDER BY made_at",
            (recipe_id,),
        ):
            try:
                names.append(self.jobs.children.get(row["child_id"]).called)
            except NotFound:  # someone no longer here
                continue
        return " and ".join(names)

    def mark(self, recipe: Any) -> str:
        """CookbookSave's `marks` hook: the line her recipe's cookbook entry gains."""
        whose = self.whose(recipe.id)
        return f"{whose}'s recipe." if whose else ""
