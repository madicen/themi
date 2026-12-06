"""F69a (Michael, 2026-11-30: "If there's more than three available, what happens?"): which
lists the wall's strip shows, which are pinned first, and their order.

Only Groceries and the household's lists are ever offered: never a personal list (the wall is
a screen guests can see). A list with a purpose only when it's in WALL_PURPOSES: F80d (bug
#323) put Things to Buy there, the household's own as Groceries is.

Nothing chosen is the wall as it was: Groceries pinned, then the household lists oldest first,
all shown. A list made after a choice is shown, after the others, until someone turns it
off. A deleted list's row is dropped at the next change.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING

from themi import clock
from themi.accounts import Member
from themi.core import keys
from themi.localtime import to_utc_iso
from themi.standard.lists import THINGS_TO_BUY

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.standard.lists import NamedList

GROCERIES = "groceries"
WALL_PURPOSES = (THINGS_TO_BUY,)  # F80d: the purpose lists the wall may show


def on_the_wall(nl: NamedList) -> bool:
    """A list the wall can offer: the household's, with no purpose or one in WALL_PURPOSES."""
    return not nl.personal and (nl.purpose is None or nl.purpose in WALL_PURPOSES)


def key_of(nl: NamedList) -> str:
    return f"list:{nl.id}"


@dataclass(frozen=True)
class CardRow:
    """F69b: one item on a list's card: ticked ones stay a while, struck through."""

    id: int
    name: str
    done: bool = False
    tappable: bool = True  # a bought grocery can't be put back from the card


@dataclass(frozen=True)
class OfferedList:
    """A list the wall can show, as the family chose it."""

    key: str  # "groceries" or "list:<id>"
    name: str
    open_items: tuple[str, ...]
    shown: bool = True
    pinned: bool = False
    named: NamedList | None = None  # None for Groceries

    @property
    def count(self) -> int:
        return len(self.open_items)


class WallLists:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.db = services.store.db

    # ----- reading ---------------------------------------------------------------------

    def offered(self, people: Sequence[Member]) -> list[OfferedList]:
        """Every list the wall can show, in the family's order (unchosen ones in the
        default order, after the chosen)."""
        found: list[OfferedList] = []
        groceries = self.services.maybe(keys.groceries)
        if groceries is not None:
            names = tuple(g.name[:1].upper() + g.name[1:] for g in groceries.needed())
            found.append(OfferedList(GROCERIES, "Groceries", names, pinned=True))
        lists = self.services.maybe(keys.lists)
        if lists is not None and people:
            found += [
                OfferedList(key_of(nl), nl.name, tuple(i.name for i in nl.open_items), named=nl)
                for nl in lists.visible(people[0])
                if on_the_wall(nl)
            ]
        rows = {r["key"]: r for r in self.db.query("SELECT * FROM wall_strip_lists")}
        chosen = [
            replace(o, shown=bool(rows[o.key]["shown"]), pinned=bool(rows[o.key]["pinned"]))
            for o in found
            if o.key in rows
        ]
        chosen.sort(key=lambda o: int(rows[o.key]["position"]))
        later = [o for o in found if o.key not in rows]
        # F80d: Things to Buy, new to a wall whose lists were chosen before it could be
        # offered, goes after Groceries rather than last (until the next change saves it)
        buying = [o for o in later if o.named is not None and o.named.purpose == THINGS_TO_BUY]
        if rows and buying:
            at = next((i + 1 for i, o in enumerate(chosen) if o.key == GROCERIES), 0)
            chosen[at:at] = buying
            later = [o for o in later if o not in buying]
        return chosen + later

    def shown(self, people: Sequence[Member], *, skip_empty: bool) -> list[OfferedList]:
        """What the strip shows: the pinned ones first, then the rest, each in the family's
        order. With `skip_empty`, a household list with nothing open is left out until
        something goes on it; Groceries always shows ("Nothing needed")."""
        kept = [
            o
            for o in self.offered(people)
            if o.shown and (o.count or not skip_empty or o.key == GROCERIES)
        ]
        return [o for o in kept if o.pinned] + [o for o in kept if not o.pinned]

    def card_rows(self, o: OfferedList, since: datetime) -> list[CardRow]:
        """F69b: what's open on the list, with what was ticked off since `since` (still on
        the card, struck through), in the list's order."""
        if o.named is None:
            groceries = self.services.maybe(keys.groceries)
            if groceries is None:
                return []
            rows = [CardRow(g.id, _capital(g.name)) for g in groceries.needed()]
            rows += [
                CardRow(int(r["id"]), _capital(str(r["name"])), done=True, tappable=False)
                for r in self.db.query(
                    "SELECT id, name FROM grocery_list WHERE status = 'bought' AND done_at >= ?",
                    (to_utc_iso(since),),
                )
            ]
        else:
            recent = {
                int(r["id"])
                for r in self.db.query(
                    "SELECT id FROM list_items WHERE list_id = ? AND done = 1 AND done_at >= ?",
                    (o.named.id, to_utc_iso(since)),
                )
            }
            rows = [
                CardRow(i.id, i.name, done=i.done)
                for i in o.named.items
                if not i.done or i.id in recent
            ]
        return sorted(rows, key=lambda r: r.id)

    # ----- changing --------------------------------------------------------------------

    def change(self, people: Sequence[Member], key: str, op: str, by: Member | None) -> bool:
        """`op`: "show" (on or off), "pin" (pinned or not), "up" or "down". Writes the whole
        order, so lists made later go after it and deleted ones' rows go. False when `key`
        isn't offered (or can't move that way)."""
        order = self.offered(people)
        at = next((i for i, o in enumerate(order) if o.key == key), None)
        if at is None:
            return False
        if op == "show":
            order[at] = replace(order[at], shown=not order[at].shown)
        elif op == "pin":
            order[at] = replace(order[at], pinned=not order[at].pinned)
        elif op in ("up", "down"):
            to = at + (-1 if op == "up" else 1)
            if not 0 <= to < len(order):
                return False
            order[at], order[to] = order[to], order[at]
        else:
            return False
        self._save(order, by)
        return True

    def _save(self, order: Sequence[OfferedList], by: Member | None) -> None:
        now = to_utc_iso(clock.now())
        with self.db.transaction():
            self.db.execute("DELETE FROM wall_strip_lists")
            for position, o in enumerate(order):
                self.db.execute(
                    "INSERT INTO wall_strip_lists (key, shown, pinned, position, updated_by, "
                    "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (o.key, int(o.shown), int(o.pinned), position, by.id if by else None, now),
                )

    def reset(self) -> None:
        self.db.execute("DELETE FROM wall_strip_lists")


def _capital(name: str) -> str:
    return name[:1].upper() + name[1:]
