"""KL4 (Little Plan): Together tiles. A parent's long press on a done Together chore adds her
picture to it for the day ("she helped"); another long press takes it off. At the day's end
it's dropped: no history, no count, nothing about her kept past the day.

Her picture is her initial in a circle, as the baby card draws her (KB7): never a photo.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Child
from themi.core.services import Services
from themi_home import keys
from themi_home.little import STAGE


@dataclass(frozen=True)
class Helper:
    child_id: int
    initial: str
    name: str


class TogetherTiles:
    """KL4 (`keys.together_tiles`)."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db

    def today(self) -> date:
        family = self.store.get_family()
        return clock.now().astimezone(ZoneInfo(family.timezone if family else "UTC")).date()

    def little_ones(self) -> list[Child]:
        return self.services.get(keys.children).in_stage_now(STAGE)

    def _drop_old(self, today: date) -> None:
        """Yesterday's are gone: nothing about her is kept past the day."""
        self.db.execute("DELETE FROM little_helped WHERE day < ?", (today.isoformat(),))

    def helpers(self, task_id: int) -> tuple[Helper, ...]:
        today = self.today()
        self._drop_old(today)
        rows = self.db.query(
            "SELECT child_id FROM little_helped WHERE task_id = ? AND day = ? ORDER BY child_id",
            (task_id, today.isoformat()),
        )
        on = {r["child_id"] for r in rows}
        return tuple(
            Helper(c.id, c.called[:1].upper(), c.called) for c in self.little_ones() if c.id in on
        )

    def press(self, task_id: int, child_id: int | None = None) -> bool:
        """A long press on a done Together chore: her picture on, or off again. With two
        little ones, `child_id` says whose (the first, unsaid)."""
        little = self.little_ones()
        if not little:
            return False
        child = next((c for c in little if c.id == child_id), little[0])
        today = self.today()
        self._drop_old(today)
        params = (child.id, task_id, today.isoformat())
        if self.db.one(
            "SELECT 1 FROM little_helped WHERE child_id = ? AND task_id = ? AND day = ?", params
        ):
            self.db.execute(
                "DELETE FROM little_helped WHERE child_id = ? AND task_id = ? AND day = ?", params
            )
        else:
            self.db.execute(
                "INSERT INTO little_helped (child_id, task_id, day) VALUES (?, ?, ?)", params
            )
        return True
