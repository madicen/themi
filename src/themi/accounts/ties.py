"""HH3: how the adults of a household are tied, as they said it themselves. Nothing here is
guessed from how many there are.

- **Partners**: a tie between two adults, any number each. One asks, the other says yes, and
  either can end it.
- **People to tell**: each person's own list, in their order, of who Themi may tell and what
  about: a medicine nobody ticked off, tasks to take on in burnout mode, wanting company.
  Only its owner sees or changes it. With nobody on it, nobody is told.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, get_args

from themi import clock
from themi.localtime import to_utc_iso

if TYPE_CHECKING:
    from themi.accounts.models import Member
    from themi.accounts.store import AccountStore
    from themi.storage import Database

Hears = Literal["medicine", "tasks", "company"]
HEARS: tuple[Hears, ...] = get_args(Hears)


@dataclass(frozen=True)
class Told:
    person: Member
    hears: frozenset[str]


class Ties:
    """`store.ties`."""

    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.db = store.db

    def others(self, member: Member) -> list[Member]:
        """The other adults here."""
        return [m for m in self.store.list_members() if m.id != member.id and not m.is_child]

    def _other(self, member: Member, person_id: int) -> Member:
        from themi.accounts.store import InvalidValue

        found = next((m for m in self.others(member) if m.id == person_id), None)
        if member.is_child or found is None:
            raise InvalidValue("choose another grown-up who's here")
        return found

    # ----- partners -------------------------------------------------------------------------

    def partners(self, member: Member) -> list[Member]:
        """Everyone they and the other have both said is their partner."""
        return self._tied(member, "agreed_at IS NOT NULL")

    def asked_by(self, member: Member) -> list[Member]:
        """Who has asked them, and waits for their yes."""
        return self._tied(member, "agreed_at IS NULL AND asked_by != :me")

    def waiting_on(self, member: Member) -> list[Member]:
        """Whom they've asked, with no answer yet."""
        return self._tied(member, "agreed_at IS NULL AND asked_by = :me")

    def _tied(self, member: Member, where: str) -> list[Member]:
        rows = self.db.query(
            "SELECT low_id + high_id - :me AS other FROM partner_ties "
            f"WHERE :me IN (low_id, high_id) AND {where}",
            {"me": member.id},
        )
        ids = {r["other"] for r in rows}
        return [m for m in self.others(member) if m.id in ids]

    def ask(self, member: Member, person_id: int) -> bool:
        """They say this person is their partner. True once both have."""
        other = self._other(member, person_id)
        if other in self.asked_by(member) or other in self.partners(member):
            self.db.execute(
                "UPDATE partner_ties SET agreed_at = COALESCE(agreed_at, ?) "
                "WHERE low_id = ? AND high_id = ?",
                (to_utc_iso(clock.now()), *_pair(member.id, other.id)),
            )
            return True
        self.db.execute(
            "INSERT OR IGNORE INTO partner_ties (low_id, high_id, asked_by, asked_at) "
            "VALUES (?, ?, ?, ?)",
            (*_pair(member.id, other.id), member.id, to_utc_iso(clock.now())),
        )
        return False

    def end(self, member: Member, person_id: int) -> bool:
        """Either ends it, turns the ask down or takes it back. False: there was nothing."""
        pair = _pair(member.id, person_id)
        there = self.db.one("SELECT 1 FROM partner_ties WHERE low_id = ? AND high_id = ?", pair)
        self.db.execute("DELETE FROM partner_ties WHERE low_id = ? AND high_id = ?", pair)
        return there is not None

    # ----- people to tell -------------------------------------------------------------------

    def told(self, member: Member) -> list[Told]:
        """Their own list, in their order."""
        here = {m.id: m for m in self.others(member)}
        rows = self.db.query(
            "SELECT * FROM people_to_tell WHERE member_id = ? ORDER BY place, person_id",
            (member.id,),
        )
        return [
            Told(here[r["person_id"]], frozenset(h for h in HEARS if r[h]))
            for r in rows
            if r["person_id"] in here
        ]

    def who_hears(self, member: Member, about: Hears) -> list[Member]:
        """Whom Themi may tell about this, first choice first, of those it can write to."""
        return [t.person for t in self.told(member) if about in t.hears and t.person.reachable]

    def tell(self, member: Member, person_id: int, hears: Collection[str]) -> None:
        """What this person may hear; nothing takes them off the list. New ones go last."""
        other = self._other(member, person_id)
        flags = [int(h in hears) for h in HEARS]
        if not any(flags):
            self.db.execute(
                "DELETE FROM people_to_tell WHERE member_id = ? AND person_id = ?",
                (member.id, other.id),
            )
            return
        self.db.execute(
            "INSERT INTO people_to_tell (member_id, person_id, place, medicine, tasks, company) "
            "VALUES (?, ?, (SELECT COALESCE(MAX(place), 0) + 1 FROM people_to_tell "
            "WHERE member_id = ?), ?, ?, ?) ON CONFLICT (member_id, person_id) DO UPDATE SET "
            "medicine = excluded.medicine, tasks = excluded.tasks, company = excluded.company",
            (member.id, other.id, member.id, *flags),
        )

    def first(self, member: Member, person_id: int) -> None:
        """This one is asked before the others."""
        self.db.execute(
            "UPDATE people_to_tell SET place = (SELECT MIN(place) - 1 FROM people_to_tell "
            "WHERE member_id = ?) WHERE member_id = ? AND person_id = ?",
            (member.id, member.id, person_id),
        )

    # ----- who sees their calendars (HH4) -----------------------------------------------------

    def viewers(self, member: Member) -> list[Member]:
        """The people they picked, for when their calendars are for "people I pick"."""
        rows = self.db.query(
            "SELECT person_id FROM calendar_viewers WHERE member_id = ?", (member.id,)
        )
        ids = {r["person_id"] for r in rows}
        return [m for m in self.others(member) if m.id in ids]

    def pick_viewers(self, member: Member, people: Collection[int]) -> None:
        chosen = [self._other(member, p).id for p in people]
        with self.db.transaction():
            self.db.execute("DELETE FROM calendar_viewers WHERE member_id = ?", (member.id,))
            for person_id in chosen:
                self.db.execute(
                    "INSERT OR IGNORE INTO calendar_viewers (member_id, person_id) VALUES (?, ?)",
                    (member.id, person_id),
                )

    # ----- what an update changed -------------------------------------------------------------

    def take_notices(self) -> list[tuple[Member, str]]:
        """What's still to be said once to each, taken off the list."""
        rows = self.db.query("SELECT member_id, notice FROM change_notices ORDER BY member_id")
        here = {m.id: m for m in self.store.list_members() if m.reachable}
        found = [(here[r["member_id"]], str(r["notice"])) for r in rows if r["member_id"] in here]
        for member, notice in found:
            self.db.execute(
                "DELETE FROM change_notices WHERE member_id = ? AND notice = ?",
                (member.id, notice),
            )
        return found


def _pair(a: int, b: int) -> tuple[int, int]:
    return min(a, b), max(a, b)


def partners_of(db: Database, member_id: int) -> list[int]:
    """The ids of their partners, for code that has only the database."""
    rows = db.query(
        "SELECT low_id + high_id - :me AS other FROM partner_ties "
        "WHERE :me IN (low_id, high_id) AND agreed_at IS NOT NULL ORDER BY other",
        {"me": member_id},
    )
    return [int(r["other"]) for r in rows]
