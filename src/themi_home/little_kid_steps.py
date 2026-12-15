"""KL7 (Little Plan): her steps on the cook screen.

A parent tags a recipe step `kid` on the recipe page (stir, pour, wash the vegetables). On
/session such a step shows big, with her name: "Allie: pour the rice in". Nothing counts her
steps, and nothing is kept about whether she did one.

A tag is kept by the step's own words, so the cookbook's sync keeps it while the step reads
the same, and a reworded step loses it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from themi.accounts import Member
from themi.core import keys
from themi.core.services import Services
from themi_home.little import STAGE

STAGES = (STAGE, "school")  # KS8: her steps go on at School age

if TYPE_CHECKING:
    from themi_home.recipes import Recipe


def _key(text: str) -> str:
    return " ".join(text.split()).casefold()


class KidSteps:
    """KL7 (`keys.kid_steps`)."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.db = services.store.db

    def _kids(self) -> list[Any]:
        """Little ones, and (KS8) School age children, whose steps a recipe can have."""
        children = self.services.get(keys.children)
        return [c for stage in STAGES for c in children.in_stage_now(stage)]

    def names(self) -> str:
        """Who the cook screen names: "Allie", or "Allie and Ben"."""
        return " and ".join(c.called for c in self._kids())

    def may_tag(self, member: Member) -> bool:
        children = self.services.get(keys.children)
        return any(children.can_act_for(member.id, c.id) for c in self._kids())

    def tagged(self, recipe: Recipe) -> set[int]:
        """The recipe's steps (0-based) tagged as hers."""
        kept = {
            r["step_text"]
            for r in self.db.query(
                "SELECT step_text FROM little_kid_steps WHERE recipe_id = ?", (recipe.id,)
            )
        }
        return {n for n, step in enumerate(recipe.steps) if _key(step.text) in kept}

    def toggle(self, member: Member, recipe: Recipe, step: int) -> bool:
        """Tag the step as hers, or take the tag off. Returns whether it's hers now."""
        if not self.may_tag(member):
            raise PermissionError("Only her parents mark steps as hers.")
        if not 0 <= step < len(recipe.steps):
            raise ValueError("That step isn't in the recipe.")
        text = _key(recipe.steps[step].text)
        if step in self.tagged(recipe):
            self.db.execute(
                "DELETE FROM little_kid_steps WHERE recipe_id = ? AND step_text = ?",
                (recipe.id, text),
            )
            return False
        self.db.execute(
            "INSERT INTO little_kid_steps (recipe_id, step_text, tagged_by) VALUES (?, ?, ?)",
            (recipe.id, text, member.id),
        )
        return True

    def for_step(self, recipe: Recipe, step: int, names: str = "") -> str:
        """Her name for a tagged step on the cook screen, or "" (untagged, or no little one).
        KS8: `names` is who it's cooked with on her recipe night, when it is."""
        if step not in self.tagged(recipe):
            return ""
        return names or self.names()
