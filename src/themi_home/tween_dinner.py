"""KT7 (Children: Tween Plan): her dinner night.

Once a week (the School module's "Her recipe night"), she plans the family's dinner. At the
wall she picks the dish from the family cookbook ("for my dinner night I'll make the
alfredo sauce"), and Themi says what it needs that the house doesn't have (read without a
model call: the cookbook's lines, the pantry, the list).

- With her `safeway_list` grant, those go onto the grocery list, through the trust tiers
  like anyone's (`grocery_list_add`, her words as the request), and so to the Safeway
  helper when they shop.
- Without it, nothing is added: she hears what to ask a grown-up for, and her parents see
  the pick and what it needs on her day (`child_today`).

That evening the cook screen carries her name: "Allie's dinner night" (KS8's recipe night,
for the dish she picked).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from themi import clock
from themi.accounts import Child
from themi.core import keys
from themi.localtime import to_utc_iso
from themi_home.school import SchoolJobs

GRANT = "safeway_list"
PICK = (
    re.compile(
        r"^(?:for )?my dinner night,? (?:i'?ll|i will|i want to|i'?m going to|let'?s) "
        r"(?:make|cook|have) (?:the )?(.+)$"
    ),
    re.compile(
        r"^(?:i(?:'ll| will| want to|'m going to)? )?(?:make|cook|pick) (?:the )?(.+?) "
        r"(?:for|on) (?:my )?dinner night$"
    ),
    re.compile(r"^my dinner night(?: is|:) (?:the )?(.+)$"),
)


@dataclass(frozen=True)
class Pick:
    child_id: int
    recipe_id: int
    recipe: str
    night_on: date
    needs: tuple[str, ...]
    added: bool


def _and(names: list[str] | tuple[str, ...]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class DinnerNight:
    """KT7 (on `SchoolJobs.dinner`)."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.services = jobs.services
        self.db = jobs.db

    def next_night(self) -> date | None:
        """Her night this week (today, when it's today), or None when none is set."""
        if self.jobs.recipe_night is None:
            return None
        day = self.jobs.recipe_night.night()
        if day is None:
            return None
        today = self.jobs.today()
        return today + timedelta(days=(day - today.weekday()) % 7)

    def pick(self, child_id: int, night_on: date | None = None) -> Pick | None:
        """Her pick for that night, or her next one."""
        night_on = night_on or self.jobs.today()
        row = self.db.one(
            "SELECT * FROM child_dinner_picks WHERE child_id = ? AND night_on >= ? "
            "ORDER BY night_on LIMIT 1",
            (child_id, night_on.isoformat()),
        )
        if row is None:
            return None
        recipes = self.services.maybe(keys.recipes)
        recipe = recipes.get(row["recipe_id"]) if recipes is not None else None
        return Pick(
            row["child_id"], row["recipe_id"], recipe.name if recipe else "a recipe",
            date.fromisoformat(row["night_on"]), tuple(json.loads(row["needs"])),
            bool(row["added"]),
        )  # fmt: skip

    def picked(self, child_id: int, recipe_id: int, on: date) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM child_dinner_picks WHERE child_id = ? AND recipe_id = ? "
                "AND night_on = ?",
                (child_id, recipe_id, on.isoformat()),
            )
        )

    def intent(self, child: Child, plain: str) -> str | None:
        found = next((m for pattern in PICK if (m := pattern.match(plain))), None)
        if found is None:
            return None
        night = self.next_night()
        if night is None:
            return "Your dinner night needs a day first: ask a grown-up to pick one."
        recipes = self.services.maybe(keys.recipes)
        if recipes is None:
            return "There's no family cookbook here yet."
        from themi_home.recipes import clear_match

        said = " ".join(found.group(1).split())
        matches = recipes.find(said, charts=False, near=True)
        recipe = clear_match(matches) or (matches[0].recipe if len(matches) == 1 else None)
        if recipe is None:
            if matches and not matches[0].close:
                options = " or ".join(dict.fromkeys(m.recipe.name for m in matches[:3]))
                return f"Which one: {options}?"
            return f"I can't find {said} in the family cookbook."
        shop = self.services.maybe(keys.recipe_groceries)
        needs = shop.needs(recipe) if shop is not None else []
        may_add = bool(needs) and self.jobs.children.has_grant(child.id, GRANT)
        self.db.execute(
            "INSERT INTO child_dinner_picks (child_id, recipe_id, night_on, needs, added, "
            "picked_at) VALUES (?, ?, ?, ?, 0, ?) ON CONFLICT (child_id, night_on) DO UPDATE "
            "SET recipe_id = excluded.recipe_id, needs = excluded.needs, added = 0, "
            "picked_at = excluded.picked_at",
            (child.id, recipe.id, night.isoformat(), json.dumps(needs), to_utc_iso(clock.now())),
        )
        when = "tonight" if night == self.jobs.today() else f"{night:%A}"
        said_back = f"{recipe.name} for your dinner night, {when}."
        if not needs:
            return f"{said_back} We have what it needs."
        if not may_add:
            return f"{said_back} It needs {_and(needs)}: ask a grown-up to add them to the list."
        if self.jobs.talk is not None:
            self.jobs.talk.after.append(lambda: self._add(child, night, needs))
        return f"{said_back} Putting {_and(needs)} on the grocery list."

    async def _add(self, child: Child, night: date, needs: list[str]) -> None:
        """Through the trust tiers, as her: she said it, so it's her request."""
        from themi_home.groceries import CATEGORY, EXECUTOR, list_summary

        member = self.jobs.store.get_member(child.id)
        outcome: Any = await self.services.autonomy.stage(
            CATEGORY, member, list_summary(needs), {"items": needs}, EXECUTOR, requested=True
        )
        if outcome.action.status == "done":
            self.db.execute(
                "UPDATE child_dinner_picks SET added = 1 WHERE child_id = ? AND night_on = ?",
                (child.id, night.isoformat()),
            )

    def for_parents(self, child: Child) -> str:
        """Her day's line (`child_today`): her next pick, and what it still needs."""
        found = self.pick(child.id)
        if found is None:
            return ""
        when = "tonight" if found.night_on == self.jobs.today() else f"{found.night_on:%A}"
        line = f"{child.spoken('Her dinner night')} ({when}): {found.recipe}"
        if found.needs and not found.added:
            line += f"; it needs {_and(found.needs)}, not on the list"
        return line
