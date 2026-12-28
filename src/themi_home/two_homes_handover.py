"""HH20 (Themi Two Homes Plan, "Handovers"): an hour before a child changes home, the parents
there get a card: the time and place, what goes along (their own list) and the medicines being
taken. The parents at the home the child is coming to get when each was last given and is next
due. Nothing says whether anyone was on time, and nothing asks.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from themi import clock, region
from themi.accounts import Child, Member
from themi.channels.outbox import Priority
from themi.localtime import to_utc_iso
from themi_home.baby import clock_words
from themi_home.baby_doses import ChildMedicines, time_words
from themi_home.two_homes import HANDOVER, NOT_YOURS, TwoHomes
from themi_home.two_homes_days import Handover, WhoseDays
from themi_home.two_homes_wire import plain

BEFORE = timedelta(hours=1)
MOST = 30


class Handovers:
    """HH20 (`TwoHomes.handovers`)."""

    def __init__(self, homes: TwoHomes, days: WhoseDays, medicines: ChildMedicines) -> None:
        self.homes = homes
        self.days = days
        self.medicines = medicines
        self.db = homes.db
        self.cipher = homes.store.cipher

    # ----- what goes along --------------------------------------------------------------

    def along(self, child_id: int) -> list[str]:
        row = self.db.one("SELECT items FROM two_homes_along WHERE child_id = ?", (child_id,))
        return json.loads(self.cipher.decrypt(row["items"]).reveal()) if row else []

    def set_along(self, actor: Member, child_id: int, lines: str) -> None:
        if not self.homes.children.can_act_for(actor.id, child_id):
            raise PermissionError(NOT_YOURS)
        items = [w for line in lines.splitlines() if (w := plain(line))][:MOST]
        self.db.execute(
            "INSERT INTO two_homes_along (child_id, items) VALUES (?, ?) "
            "ON CONFLICT (child_id) DO UPDATE SET items = excluded.items",
            (child_id, self.cipher.encrypt(json.dumps(items))),
        )

    # ----- the card ---------------------------------------------------------------------

    async def send_due(self) -> None:
        """The periodic job. One moved on the day gets a card for its new time."""
        now = clock.now()
        for child in self.homes.children.children():
            change = self.days.next_handover(child.id, now)
            if change is None or change.at - now > BEFORE:
                continue
            here = self.days.here
            if here not in (change.leaves, change.goes_to):
                continue  # between two other homes
            key = (child.id, to_utc_iso(change.at))
            if self.db.one("SELECT 1 FROM two_homes_handovers WHERE child_id = ? AND at = ?", key):
                continue
            self.db.execute("INSERT INTO two_homes_handovers (child_id, at) VALUES (?, ?)", key)
            if change.leaves == here:
                text = self.leaving(child, change)
            elif self.medicines.active(child.id):
                await self.medicines.hear(child.id)
                text = self.coming(child, change)
            else:
                continue
            for guardian in self.homes.children.guardians(child.id):
                await self.homes.services.outbox.send(
                    guardian, text, priority=Priority.NORMAL, kind=HANDOVER, expires=change.at,
                    dedupe_key=f"handover:{child.id}:{to_utc_iso(change.at)}",
                )  # fmt: skip

    def _when(self, change: Handover) -> str:
        at = region.clock(change.at.astimezone(self.days.zone()), minutes=True)
        return f"at {at}{', ' + change.place if change.place else ''}"

    def leaving(self, child: Child, change: Handover) -> str:
        lines = [f"{child.called}'s handover is {self._when(change)}."]
        if items := self.along(child.id):
            lines.append(f"What goes along: {', '.join(items)}.")
        if taking := [m.says() for m in self.medicines.active(child.id)]:
            lines.append(f"Medicines being taken now: {', '.join(taking)}.")
        return "\n".join(lines)

    def coming(self, child: Child, change: Handover) -> str:
        lines = [f"{child.called} comes here {self._when(change)}."]
        lines += [f"- {line}" for line in self.dose_lines(child, clock.now())]
        if caution := self.unheard(child):
            lines.append(caution)
        return "\n".join(lines)

    def unheard(self, child: Child) -> str:
        """That the other home couldn't be asked, when it couldn't."""
        found = self.medicines.active(child.id)
        return self.medicines.caution(child.id, found[0].name) if found else ""

    def dose_lines(self, child: Child, now: datetime) -> list[str]:
        """Each medicine: when it was last given, and when it's next due. Never who gave it."""
        zone, lines = self.days.zone(), []
        for medicine in self.medicines.active(child.id):
            last = self.medicines.last_dose(child.id, medicine.name, now)
            line = f"{medicine.says()}: " + (
                f"last given {clock_words(last.at, now, zone)}" if last else "none in the log"
            )
            local = now.astimezone(zone)
            later = [t for t in medicine.times if t > local.time()]
            if medicine.times:
                day = "" if later else "tomorrow at "
                line += f", next due {day}{time_words((later or medicine.times)[0])}"
            elif last and medicine.interval and last.at + medicine.interval > now:
                line += f", not before {clock_words(last.at + medicine.interval, now, zone)}"
            lines.append(f"{line}.")
        return lines


__all__ = ["Handovers"]
