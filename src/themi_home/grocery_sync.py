"""Keeping the grocery list the same in another app, both ways (G1, GK2; one engine since IN19).

An app shows Themi's grocery list as a list of its own. Each sync first brings in what changed
there since the last one:

- an item Themi doesn't know: needed; one that's on the list already is linked to it, or taken
  off there when the list has it twice;
- checked off: bought; deleted: removed; a checked-off one unchecked: needed again.

Then Themi's list goes out: needed and not there, added; bought, checked off; removed, deleted.

**Themi's list wins**: a change there counts only while Themi hasn't changed that item since. Each
item there is linked to the row it stands for, so nothing is echoed back, whatever the app calls
it. In an app that can lose a write (`drops_writes`: Keep), one of Themi's isn't `confirmed` until a
read shows it: until then a difference is a lost write, made again, and never someone's change.

What differs is each app's `Book`: where its links are kept, how a row is changed, and whether it
can bring a checked-off item back. `Settling` decides, and never talks to an app itself.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from themi import clock
from themi.accounts import InvalidValue, Member
from themi.core.wording import item_name
from themi.storage.db import Database
from themi_home.groceries import GroceryList

log = logging.getLogger(__name__)

MAX_BACKOFF = timedelta(hours=1)
# shown: stands for a row while it's needed; done: checked off; skipped: no name Themi can keep
State = Literal["shown", "done", "skipped"]


@dataclass(frozen=True)
class There:
    """An item on the app's list."""

    id: str
    text: str
    checked: bool = False
    checked_at: datetime | None = None


@dataclass(frozen=True)
class Link:
    """What Themi knows of an item there."""

    id: str
    text: str
    row: int | None  # the `grocery_list` row it stands for
    state: State
    confirmed: bool = False


@dataclass
class Changes:
    """What a sync sends to the app."""

    add: list[tuple[int, str]] = field(default_factory=list[tuple[int, str]])  # (row, text)
    bring_back: list[tuple[int, There]] = field(default_factory=list[tuple[int, There]])
    check: list[Link] = field(default_factory=list[Link])
    delete: list[Link] = field(default_factory=list[Link])  # with no row: a second copy

    def __bool__(self) -> bool:
        return bool(self.add or self.bring_back or self.check or self.delete)


def name_of(text: str) -> str | None:
    """How Themi stores the item's name, or None if it can't (all emoji, say)."""
    try:
        return item_name(text)
    except InvalidValue:
        return None


def backoff(attempts: int) -> timedelta:
    # F83g: the power is limited first; weeks of failures were too many minutes for a timedelta
    return min(timedelta(minutes=2 ** min(max(attempts - 1, 0), 10)), MAX_BACKOFF)


class Waits:
    """Which lists aren't asked again yet, after failing: a minute, then longer, up to an hour."""

    def __init__(self) -> None:
        self.failures: dict[int, int] = {}
        self._until: dict[int, datetime] = {}

    def waiting(self, key: int) -> bool:
        until = self._until.get(key)
        return until is not None and clock.now() < until

    def failed(self, key: int) -> None:
        self.failures[key] = self.failures.get(key, 0) + 1
        self._until[key] = clock.now() + backoff(self.failures[key])

    def worked(self, key: int) -> None:
        self.failures.pop(key, None)
        self._until.pop(key, None)


class Book(ABC):
    """One app's list, as Themi keeps it."""

    brings_back = False  # a checked-off item can be unchecked, rather than added again
    one_copy = True  # a second copy of an item is taken off there
    drops_writes = False  # what it said it wrote may not be there

    @abstractmethod
    def links(self) -> dict[str, Link]: ...

    @abstractmethod
    def save(self, link: Link) -> None: ...

    @abstractmethod
    def forget(self, item_id: str) -> None: ...

    @abstractmethod
    def add(self, name: str, item: There) -> int:
        """Needed, since it's there; how many that put on the list."""

    @abstractmethod
    def bought(self, name: str, row: int) -> None: ...

    @abstractmethod
    def removed(self, name: str, link: Link) -> None: ...

    def finished_here(self, name: str) -> int | None:
        """A row Themi is done with that may be there under an id it never learnt."""
        return None

    def history(self, item: There) -> None:
        """A checked-off item that Themi never knew: usually nobody's business."""
        return None

    def may_send(self, row: int) -> bool:
        return True


class PersonsBook(Book):
    """One that's a person's own: what comes from it is asked for by them."""

    def __init__(
        self, groceries: GroceryList, member: Member, pantry_has: Callable[[str], object] | None
    ) -> None:
        self.groceries = groceries
        self.db = groceries.db
        self.member = member
        self._pantry_has = pantry_has  # checked off there: the pantry has it again

    def add(self, name: str, item: There) -> int:
        return len(self.groceries.add([name], by=self.member))

    def bought(self, name: str, row: int) -> None:
        self.groceries.finish(name, "bought")
        if self._pantry_has is not None:
            self._pantry_has(name)

    def removed(self, name: str, link: Link) -> None:
        self.groceries.finish(name, "removed")


class Settling:
    """One sync of one list: `pull`, then `push`, then `sent` once the app has the changes."""

    def __init__(self, db: Database, book: Book, items: Iterable[There]) -> None:
        self.db = db
        self.book = book
        self.items = list(items)
        self.links = book.links()
        self.changes = Changes()

    # ----- what changed there -----------------------------------------------------------

    def pull(self) -> int:
        """Returns how many items it put on the grocery list."""
        gone = dict(self.links)
        added = 0
        for item in self.items:
            link = gone.pop(item.id, None)
            if link is None or (link.state == "skipped" and link.text != item.text):
                if item.checked:
                    self.book.history(item)
                else:
                    added += self._new(item)
            elif link.state == "shown":
                self._shown(item, link)
            elif link.state == "done" and not item.checked:
                if link.confirmed:  # someone unchecked it: needed again
                    added += self._new(item)
                else:  # Themi's check-off didn't stick: again
                    self.changes.check.append(link)
            elif link.state == "done":
                self._confirm(link)
        for link in gone.values():
            needed = self._needed(link.row)
            if link.state == "shown" and link.confirmed and needed is not None:
                self.book.removed(needed["name"], link)  # deleted there
            self._forget(link.id)  # an unconfirmed add is made again by `push`
        return added

    def _new(self, item: There) -> int:
        """An unchecked item Themi doesn't know: needed, unless it's a second copy."""
        name = name_of(item.text)
        if name is None:
            log.info("%r has no name Themi can keep; left there", item.text[:60])
            self._save(Link(item.id, item.text, None, "skipped", True))
            return 0
        if (done := self.book.finished_here(name)) is not None:
            self._save(Link(item.id, item.text, done, "shown", True))
            return 0
        needed = self._needed_by_name(name)
        if needed is not None and self._is_shown(needed["id"]):
            if self.book.one_copy:
                self._forget(item.id)
                self.changes.delete.append(Link(item.id, item.text, None, "shown"))
            else:
                self._save(Link(item.id, item.text, None, "shown", True))
            return 0
        added = self.book.add(name, item) if needed is None else 0
        needed = needed or self._needed_by_name(name)
        assert needed is not None  # just added, or already needed
        self._save(Link(item.id, item.text, needed["id"], "shown", True))
        return added

    def _shown(self, item: There, link: Link) -> None:
        if not item.checked:
            self._confirm(link)
            return
        needed = self._needed(link.row)
        if needed is not None:  # Themi still needs it: bought there
            self.book.bought(needed["name"], needed["id"])
        self._save(Link(item.id, item.text, link.row, "done", True))

    # ----- Themi's list, out ------------------------------------------------------------

    def push(self) -> Changes:
        leaving = {link.id for link in self.changes.delete}
        open_there = [x for x in self.links.values() if x.state == "shown" and x.id not in leaving]
        shown = {x.row: x for x in open_there if x.row is not None}
        spare = {name_of(x.text): x for x in open_there if x.row is None}
        checked = {
            name_of(i.text): i for i in reversed(self.items)
            if i.checked and self.book.brings_back
        }  # fmt: skip
        for row in self.db.query(
            "SELECT id, name FROM grocery_list WHERE status = 'needed' ORDER BY id"
        ):
            if shown.pop(row["id"], None) is not None:
                continue
            if (link := spare.pop(row["name"], None)) is not None:
                self._save(replace(link, row=row["id"]))
            elif not self.book.may_send(row["id"]):
                continue
            elif (item := checked.get(row["name"])) is not None:
                self.changes.bring_back.append((row["id"], item))
            else:
                self.changes.add.append((row["id"], row["name"]))
        for row_id, link in shown.items():  # Themi's done with these
            if not self.book.may_send(row_id):
                continue
            status = self.db.one("SELECT status FROM grocery_list WHERE id = ?", (row_id,))
            bought = status is not None and status["status"] == "bought"
            (self.changes.check if bought else self.changes.delete).append(link)
        return self.changes

    def sent(self, ids: Mapping[int, str], failed: Collection[int] = ()) -> None:
        """The app has the changes, but for the rows in `failed`. `ids`: each added row's item
        there, for an app that says."""
        sure = not self.book.drops_writes
        for row, text in self.changes.add:
            if row in ids:
                self._save(Link(ids[row], text, row, "shown", sure))
        for row, item in self.changes.bring_back:
            if row not in failed:
                self._save(Link(item.id, item.text, row, "shown", sure))
        for link in self.changes.check:
            if link.row not in failed:
                self._save(replace(link, state="done", confirmed=sure))
        for link in self.changes.delete:
            if link.row is None or link.row not in failed:
                self._forget(link.id)

    # ----- bookkeeping ------------------------------------------------------------------

    def _save(self, link: Link) -> None:
        self.links[link.id] = link
        self.book.save(link)

    def _confirm(self, link: Link) -> None:
        if not link.confirmed:
            self._save(replace(link, confirmed=True))

    def _forget(self, item_id: str) -> None:
        self.links.pop(item_id, None)
        self.book.forget(item_id)

    def _is_shown(self, row: int) -> bool:
        return any(x.row == row and x.state == "shown" for x in self.links.values())

    def _needed(self, row: int | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return self.db.one(
            "SELECT id, name FROM grocery_list WHERE id = ? AND status = 'needed'", (row,)
        )

    def _needed_by_name(self, name: str) -> dict[str, Any] | None:
        return self.db.one(
            "SELECT id, name FROM grocery_list WHERE name = ? AND status = 'needed' "
            "ORDER BY id LIMIT 1",
            (name,),
        )


async def one_by_one(
    changes: Changes,
    *,
    add: Callable[[str], Awaitable[str | None]],
    check: Callable[[str, bool], Awaitable[None]],
    remove: Callable[[str], Awaitable[None]],
    fails: type[Exception],
) -> tuple[dict[int, str], dict[int, str]]:
    """For an app that takes one change at a time: one that fails doesn't hold up the rest.
    Returns the added rows' ids there, and what went wrong with a row."""
    ids: dict[int, str] = {}
    failed: dict[int, str] = {}

    async def tried(row: int | None, call: Awaitable[Any]) -> Any:
        try:
            return await call
        except fails as exc:
            log.warning("A grocery item waits: %s", exc)
            if row is not None:
                failed[row] = str(exc)
        return None

    for row, text in changes.add:
        if (item_id := await tried(row, add(text))) is not None:
            ids[row] = item_id
    for row, item in changes.bring_back:
        await tried(row, check(item.id, False))
    for link in changes.check:
        await tried(link.row, check(link.id, True))
    for link in changes.delete:
        await tried(link.row, remove(link.id))
    return ids, failed
