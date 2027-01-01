"""KL8 (Little Plan): the calm stories parents kept while they were this stage's. Stories are a
module of their own now (SY1, `themi_home.stories`), which takes these over once; what's left
here hands them on from this stage's table."""

from __future__ import annotations

from dataclasses import dataclass

from themi.core.services import Services


@dataclass(frozen=True)
class Kept:
    child_id: int
    moment: str
    story: str
    kept_by: int | None
    kept_at: str


class CalmStories:
    """KL8 (`keys.calm_stories`)."""

    def __init__(self, services: Services) -> None:
        self.db = services.store.db

    def hand_over(self) -> list[Kept]:
        """The kept ones, oldest first, which are no longer here after."""
        rows = self.db.query("SELECT * FROM little_calm_stories ORDER BY id")
        self.db.execute("DELETE FROM little_calm_stories")
        return [
            Kept(r["child_id"], r["moment"], r["story"], r["kept_by"], r["kept_at"]) for r in rows
        ]
