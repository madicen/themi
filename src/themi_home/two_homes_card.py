"""HH22 (Themi Two Homes Plan, "Ending the link, or never having one"): a private page for a
parent with no Themi, like the sitter card: the link is the key, with no account, and a guardian
here ends it at any time. The medicines, the last doses, the allergies and the schedule; a dose
given there can be logged on it, and the guard here counts it.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from themi import clock, region
from themi.accounts import Child, Member
from themi.core.unsafe import SafetySettings
from themi.localtime import to_utc_iso
from themi_home.baby import OTHER_HOME, clock_words, what_words
from themi_home.baby_doses import ChildMedicines, Medicine
from themi_home.card_links import looks_like_token, new_token, token_hash
from themi_home.two_homes import NOT_YOURS, Link, TwoHomes
from themi_home.two_homes_days import WhoseDays, day_words
from themi_home.two_homes_doses import DosesElsewhere
from themi_home.two_homes_entries import Schedule
from themi_home.two_homes_handover import Handovers
from themi_home.two_homes_wire import HomesError

DOSES_FOR = timedelta(hours=48)
DAYS_SHOWN = 21


@dataclass(frozen=True)
class OtherCard:
    child: Child
    medicines: tuple[tuple[int, str], ...]  # its number, and how it's given
    due: tuple[str, ...]
    given: tuple[str, ...]
    allergies: str
    days: tuple[tuple[str, str], ...]  # the day, and whose
    events: tuple[str, ...]
    now: str  # for the form's time: "14:05"
    emergency: str


class OtherCards:
    """HH22 (`TwoHomes.cards`)."""

    def __init__(
        self, homes: TwoHomes, days: WhoseDays, schedule: Schedule, handovers: Handovers,
        doses: DosesElsewhere, medicines: ChildMedicines,
    ) -> None:  # fmt: skip
        self.homes = homes
        self.days = days
        self.schedule = schedule
        self.handovers = handovers
        self.doses = doses
        self.medicines = medicines
        self.db = homes.db
        homes.on_linked.append(self._linked)

    # ----- the link ---------------------------------------------------------------------

    def _guardians_only(self, actor: Member, child_id: int) -> None:
        if not self.homes.children.can_act_for(actor.id, child_id):
            raise PermissionError(NOT_YOURS)

    def make(self, actor: Member, child_id: int) -> str:
        """A new page's token, shown once; one made before stops."""
        self._guardians_only(actor, child_id)
        if self.homes.linked(child_id) is not None:
            raise HomesError("The other home has a Themi, and it's linked.")
        self.stop(actor, child_id)
        token = new_token()
        self.db.execute(
            "INSERT INTO two_homes_cards (child_id, token_hash, made_by, made_at) "
            "VALUES (?, ?, ?, ?)",
            (child_id, token_hash(token), actor.id, to_utc_iso(clock.now())),
        )
        return token

    def url(self, token: str) -> str:
        return f"{self.homes.services.site_url.rstrip('/')}/other-home/{token}"

    def on(self, child_id: int) -> bool:
        return bool(
            self.db.one(
                "SELECT 1 FROM two_homes_cards WHERE child_id = ? AND stopped_at IS NULL",
                (child_id,),
            )
        )

    def stop(self, actor: Member, child_id: int) -> None:
        self._guardians_only(actor, child_id)
        self._stop(child_id)

    def _stop(self, child_id: int) -> None:
        self.db.execute(
            "UPDATE two_homes_cards SET stopped_at = ? WHERE child_id = ? AND stopped_at IS NULL",
            (to_utc_iso(clock.now()), child_id),
        )

    async def _linked(self, link: Link) -> None:
        """Their own Themi shows it now."""
        self._stop(link.child_id)

    def live(self, token: str) -> Child | None:
        if not looks_like_token(token):
            return None
        row = self.db.one(
            "SELECT child_id FROM two_homes_cards WHERE token_hash = ? AND stopped_at IS NULL",
            (token_hash(token),),
        )
        return self.homes.children.get(row["child_id"]) if row else None

    # ----- the page ---------------------------------------------------------------------

    def card(self, child: Child) -> OtherCard:
        now, zone, logs = clock.now(), self.days.zone(), self.medicines.logs
        today = now.astimezone(zone).date()
        given = [
            f"{what_words('dose', d.details)}, {clock_words(d.at, now, zone)}, "
            f"{'given with you' if d.elsewhere else 'given at the other home'}"
            for d in reversed(logs.between(child.id, now - DOSES_FOR, now + timedelta(seconds=1)))
            if d.kind == "dose"
        ]
        days = []
        for n in range(DAYS_SHOWN):
            day = today + timedelta(days=n)
            home, change = self.days.owner(child.id, day), self.days.handover_on(child.id, day)
            if home is None:
                continue
            whose = self._called(child.id, home, day)
            if change is not None:
                at = region.clock(change.at.astimezone(zone), minutes=True)
                whose += f", from {at}{', ' + change.place if change.place else ''}"
            days.append((day_words(day), whose))
        until = now + timedelta(days=DAYS_SHOWN)
        events = [
            f"{self.schedule.when(e)}: {e.title}{' (' + e.place + ')' if e.place else ''}"
            for e in self.schedule.own(child.id)
            if e.starts_at < until
        ]
        return OtherCard(
            child,
            tuple((m.id, m.says() + (f" ({m.instructions})" if m.instructions else ""))
                  for m in self.medicines.active(child.id)),
            tuple(self.handovers.dose_lines(child, now)),
            tuple(given),
            ", ".join(self.homes.record.known_allergies(child)),
            tuple(days),
            tuple(events),
            f"{now.astimezone(zone):%H:%M}",
            self.homes.store.household(SafetySettings).emergency_number,
        )  # fmt: skip

    def _called(self, child_id: int, home: str, day: object) -> str:
        """The days as they're called there: this Themi's home is their other one."""
        if home == self.days.here:
            return "at the other home"
        names = self.days.names(child_id, clock.now().date())
        return f"at {names[home]}" if names.get(home) else "with you"

    # ----- a dose given there -----------------------------------------------------------

    def _medicine(self, child: Child, medicine_id: int) -> Medicine:
        found = next((m for m in self.medicines.active(child.id) if m.id == medicine_id), None)
        if found is None:
            raise HomesError("That medicine isn't given any more.")
        return found

    def at(self, said: str) -> datetime:
        """A time typed on the page: today's, or yesterday's when that's still to come."""
        now = clock.now()
        if not said:
            return now
        local = now.astimezone(self.days.zone())
        try:
            typed = time.fromisoformat(said)
        except ValueError as exc:
            raise HomesError("That isn't a time like 14:05.") from exc
        at = datetime.combine(local.date(), typed, self.days.zone())
        return at if at <= now else at - timedelta(days=1)

    def asks(self, child: Child, medicine_id: int, at: datetime) -> tuple[str, str]:
        """(what to ask before it's logged, a key for having been asked), or two ""."""
        medicine = self._medicine(child, medicine_id)
        near = self.medicines.near_dose(child.id, medicine.name, at)
        if near is None:
            return "", ""
        now, zone = clock.now(), self.days.zone()
        words = (
            f"{child.called} had {medicine.name} {clock_words(near.at, now, zone)}, "
            f"{'with you' if near.elsewhere else 'at the other home'}."
        )
        if medicine.every_hours:
            words += f" The saved instructions say every {medicine.every_hours:g} hours."
        return words, hashlib.sha256(f"{near.key}".encode()).hexdigest()[:12]

    async def give(self, child: Child, medicine_id: int, at: datetime, seen: str = "") -> bool:
        """Written down as given there; False when it has to be asked about first."""
        medicine = self._medicine(child, medicine_id)
        _, key = self.asks(child, medicine_id, at)
        if key and key != seen:
            return False
        await self.doses.given_there(child.id, medicine.name, medicine.dose, at)
        return True


__all__ = ["OTHER_HOME", "OtherCard", "OtherCards"]
