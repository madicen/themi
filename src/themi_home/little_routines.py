"""KL3 (Little Plan): picture routines. A parent marks a routine of theirs as done "with her"
(the morning, bedtime, out the door); while its window is on, the wall shows its steps as
big picture tiles she can touch. A touch dims a tile, and ticks the step: a parent's
routine and hers are the same routine, so ticking it either way is one tick.

The pictures are photos the parents take of her doing each step, added on the Little
module's page, kept encrypted and never sent to a model. Until they add some, a plain
drawing stands in. There's no end-of-routine celebration: when the last tile dims, the card
just goes and the wall carries on with the day. The wall never speaks to her or calls a
step out.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Child, Member
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi.standard.routines import Item, Routine, Routines
from themi_home import keys
from themi_home.children import Children
from themi_home.little import STAGE
from themi_home.milestones_story import MAX_PHOTO, photo_mime


@dataclass(frozen=True)
class Tile:
    item_id: int
    title: str
    done: bool
    picture: str  # the picture's URL on the wall, or "" for the plain drawing


@dataclass(frozen=True)
class PictureCard:
    child_id: int
    name: str  # "Allie's bedtime"
    day: date
    tiles: tuple[Tile, ...]


@dataclass(frozen=True)
class RoutineRow:
    """A parent's routine on the module page: whether it's with her, and its steps."""

    routine: Routine
    child_id: int | None
    steps: tuple[tuple[Item, bool], ...]  # each step and whether it has a picture


class PictureRoutines:
    """KL3 (`keys.little_routines`)."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db

    @property
    def routines(self) -> Routines | None:
        return self.services.maybe(keys.routines)

    def _children(self) -> Children:
        return self.services.get(keys.children)

    def little_ones(self) -> list[Child]:
        return self._children().in_stage_now(STAGE)

    # ----- with her ----------------------------------------------------------------------

    def with_her(self, routine_id: int) -> int | None:
        row = self.db.one(
            "SELECT child_id FROM little_routines WHERE routine_id = ?", (routine_id,)
        )
        return row["child_id"] if row else None

    def waits(self, routine_id: int, at: datetime) -> bool:
        """HH19: a routine done with her, while she's at her other home (`Routines.waits`)."""
        child_id = self.with_her(routine_id)
        return child_id is not None and not self._children().with_us(child_id, at)

    def routines_with(self, child_id: int) -> list[Routine]:
        """KS2: the routines a parent does with her, for her column on the wall."""
        routines = self.routines
        if routines is None:
            return []
        rows = self.db.query(
            "SELECT routine_id FROM little_routines WHERE child_id = ? ORDER BY routine_id",
            (child_id,),
        )
        return [routines.get(row["routine_id"]) for row in rows]  # removed: cascades

    def _own_routine(self, actor: Member, routine_id: int) -> Routine:
        routines = self.routines
        if routines is None:
            raise ValueError("Routines aren't on.")
        routine = routines.get(routine_id)
        if routine.member_id != actor.id:
            raise PermissionError("only the routine's own person marks it")
        return routine

    def mark(self, actor: Member, routine_id: int, child_id: int | None) -> None:
        """Mark one of their routines as done with her (a child of theirs), or not (None)."""
        self._own_routine(actor, routine_id)
        if child_id is None:
            self.db.execute("DELETE FROM little_routines WHERE routine_id = ?", (routine_id,))
            return
        if not self._children().can_act_for(actor.id, child_id):
            raise PermissionError("only a parent does a routine with a child")
        self.db.execute(
            "INSERT INTO little_routines (routine_id, child_id, marked_by, marked_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (routine_id) DO UPDATE SET "
            "child_id = excluded.child_id, marked_by = excluded.marked_by, "
            "marked_at = excluded.marked_at",
            (routine_id, child_id, actor.id, to_utc_iso(clock.now())),
        )

    def rows(self, member: Member) -> list[RoutineRow]:
        routines = self.routines
        if routines is None:
            return []
        found = []
        for routine in routines.of(member):
            steps = tuple((i, self.has_picture(i.id)) for i in routines.items(routine))
            found.append(RoutineRow(routine, self.with_her(routine.id), steps))
        return found

    # ----- pictures ---------------------------------------------------------------------

    def _own_step(self, actor: Member, item_id: int) -> Item:
        routines = self.routines
        item = routines.item(item_id) if routines is not None else None
        if item is None:
            raise ValueError("That step isn't in the routine any more.")
        self._own_routine(actor, item.routine_id)
        return item

    def add_picture(self, actor: Member, item_id: int, data: bytes) -> None:
        self._own_step(actor, item_id)
        if len(data) > MAX_PHOTO:
            raise ValueError("That photo is too big: 8 MB at most.")
        mime = photo_mime(data)
        if mime is None:
            raise ValueError("A photo needs to be a JPEG or a PNG.")
        sealed = self.store.cipher.encrypt(base64.b64encode(data).decode())
        self.db.execute(
            "INSERT INTO little_step_pictures (item_id, mime, data, added_by, added_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT (item_id) DO UPDATE SET mime = excluded.mime, "
            "data = excluded.data, added_by = excluded.added_by, added_at = excluded.added_at",
            (item_id, mime, sealed, actor.id, to_utc_iso(clock.now())),
        )

    def remove_picture(self, actor: Member, item_id: int) -> None:
        self._own_step(actor, item_id)
        self.db.execute("DELETE FROM little_step_pictures WHERE item_id = ?", (item_id,))

    def has_picture(self, item_id: int) -> bool:
        return bool(self.db.one("SELECT 1 FROM little_step_pictures WHERE item_id = ?", (item_id,)))

    def picture(self, item_id: int) -> tuple[str, bytes] | None:
        row = self.db.one(
            "SELECT mime, data FROM little_step_pictures WHERE item_id = ?", (item_id,)
        )
        if row is None:
            return None
        return row["mime"], base64.b64decode(self.store.cipher.decrypt(row["data"]).reveal())

    # ----- the wall --------------------------------------------------------------------

    def cards(self, now: datetime | None = None) -> tuple[PictureCard, ...]:
        """The routines with her whose window is on now, with a step still to do. Once every
        tile is dimmed the card goes: no celebration, the day moves on."""
        routines = self.routines
        if routines is None:
            return ()
        now = now or clock.now()
        cards = []
        for child in self.little_ones():
            if not self._children().with_us(child.id, now):  # HH19
                continue
            for row in self.db.query(
                "SELECT routine_id FROM little_routines WHERE child_id = ? ORDER BY routine_id",
                (child.id,),
            ):
                card = self._card(routines, child, row["routine_id"], now)
                if card is not None:
                    cards.append(card)
        return tuple(cards)

    def _card(
        self, routines: Routines, child: Child, routine_id: int, now: datetime
    ) -> PictureCard | None:
        routine = routines.get(routine_id)
        owner = self.store.get_member(routine.member_id)
        day = routines.today(owner)
        family = self.store.get_family()
        local = now.astimezone(ZoneInfo(family.timezone if family else "UTC"))
        starts = local.replace(
            hour=routine.starts.hour, minute=routine.starts.minute, second=0, microsecond=0
        )
        if not starts <= local < routines.ends_at(routine, owner, local):
            return None
        tiles = tuple(
            Tile(
                item.id,
                item.title,
                routines.ticked(item, day),
                f"/wall/little/picture/{item.id}" if self.has_picture(item.id) else "",
            )
            for item in routines.today_items(routine, day)
        )
        if not tiles or all(t.done for t in tiles):
            return None
        return PictureCard(child.id, f"{child.called}'s {routine.name.casefold()}", day, tiles)

    def tile_showing(self, item_id: int) -> bool:
        return any(t.item_id == item_id for c in self.cards() for t in c.tiles)

    def tap(self, item_id: int) -> bool:
        """A touch on a tile: dims it (ticks the step), or lights it again. Only a tile
        that's showing now."""
        routines = self.routines
        if routines is None:
            return False
        card = next((c for c in self.cards() if any(t.item_id == item_id for t in c.tiles)), None)
        item = routines.item(item_id)
        if card is None or item is None:
            return False
        tile = next(t for t in card.tiles if t.item_id == item_id)
        if tile.done:
            routines.untick(item, card.day)
        else:
            routines.tick(item, card.day)
        return True
