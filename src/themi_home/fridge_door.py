"""FX3: the fridge door left open.

The wall speaks first and a message follows only if the door stays open (the Fridge Device
Plan's "Door left open"):

- Open 3 minutes: a card on the wall ("The fridge door is open", counting up, one chirp,
  Got it), shown awake or asleep.
- Open 10 minutes and nobody tapped Got it: one `fridge_door` message to each member with
  fridge alerts on. Still open 30 minutes after Got it: that message once more.
- Shut: the card goes, and "The fridge door is shut now." follows only where a message went.

Times count from the first time Themi saw it open. Seen by a poll (every 5 minutes without
pushes), the words say "at least". The fridge's own `DOOR_IS_OPEN` push counts as open at
once. Each opening is kept 30 days.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from themi import clock
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi_home.fridge_device import Change, FridgeDevice, FridgePreferences

log = logging.getLogger(__name__)

KIND = "fridge_door"
CARD_AFTER = timedelta(minutes=3)
TELL_AFTER = timedelta(minutes=10)
AGAIN_AFTER = timedelta(minutes=30)  # after Got it
KEEP = timedelta(days=30)
CHECK_EVERY = timedelta(minutes=1)
SHUT_TEXT = "The fridge door is shut now."


@dataclass(frozen=True)
class Opening:
    id: int
    opened_at: datetime
    how: str  # push or poll: "at least" when a poll first saw it
    got_it_at: datetime | None

    @property
    def key(self) -> str:
        return f"fridge-door-{self.id}"

    @property
    def at_least(self) -> bool:
        return self.how == "poll"


def _when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _opening(row: dict[str, object]) -> Opening:
    return Opening(
        int(row["id"]),  # type: ignore[call-overload]
        datetime.fromisoformat(str(row["opened_at"])),
        str(row["how"]),
        _when(row["got_it_at"]),  # type: ignore[arg-type]
    )


def minutes_words(minutes: int) -> str:
    return f"{minutes} minute{'s' if minutes != 1 else ''}"


class FridgeDoor:
    def __init__(self, services: Services, fridge: FridgeDevice) -> None:
        self.services = services
        self.db = services.store.db
        self.fridge = fridge

    def install(self) -> None:
        self.fridge.listeners.append(self.saw)

    # ----- what the wall shows ----------------------------------------------------------

    def open_now(self) -> Opening | None:
        """The opening still open, if the door is."""
        device = self.fridge.device()
        if device is None:
            return None
        row = self.db.one(
            "SELECT * FROM fridge_door_openings WHERE device_id = ? AND closed_at IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (device.id,),
        )
        return _opening(row) if row else None

    def card(self, now: datetime) -> Opening | None:
        """The opening the wall shows: open 3 minutes or more, and not Got it."""
        opening = self.open_now()
        if opening is None or opening.got_it_at is not None:
            return None
        return opening if now - opening.opened_at >= CARD_AFTER else None

    def got_it(self, opening_id: int) -> None:
        self.db.execute(
            "UPDATE fridge_door_openings SET got_it_at = COALESCE(got_it_at, ?) WHERE id = ?",
            (to_utc_iso(clock.now()), opening_id),
        )

    # ----- the fridge said ---------------------------------------------------------------

    async def saw(self, change: Change) -> None:
        door = change.said.get("door")
        if door is None:
            return
        opening = self.open_now()
        if door == "OPEN" and opening is None:
            self.db.execute(
                "INSERT INTO fridge_door_openings (device_id, opened_at, how) VALUES (?, ?, ?)",
                (change.device.id, to_utc_iso(change.at), change.how),
            )
        elif door != "OPEN" and opening is not None:
            await self.shut(opening, change.at)

    async def shut(self, opening: Opening, at: datetime) -> None:
        row = self.db.one("SELECT told FROM fridge_door_openings WHERE id = ?", (opening.id,))
        self.db.execute(
            "UPDATE fridge_door_openings SET closed_at = ? WHERE id = ?",
            (to_utc_iso(at), opening.id),
        )
        told = set(json.loads(row["told"])) if row else set()
        for member in self.services.store.list_members():
            if member.id in told:
                await self.services.outbox.send(
                    member,
                    SHUT_TEXT,
                    priority=Priority.URGENT,
                    kind=KIND,
                    dedupe_key=f"fridge-door-{opening.id}-shut",
                )

    # ----- the job ----------------------------------------------------------------------

    async def check(self) -> None:
        """Every minute: the 10-minute message, and once more 30 minutes after Got it."""
        now = clock.now()
        self.db.execute(
            "DELETE FROM fridge_door_openings WHERE closed_at IS NOT NULL AND closed_at < ?",
            (to_utc_iso(now - KEEP),),
        )
        opening = self.open_now()
        if opening is None:
            return
        row = self.db.one("SELECT * FROM fridge_door_openings WHERE id = ?", (opening.id,))
        assert row is not None
        open_for = int((now - opening.opened_at).total_seconds() // 60)
        least = "at least " if opening.at_least else ""
        if (
            row["told_at"] is None
            and opening.got_it_at is None
            and now - opening.opened_at >= TELL_AFTER
        ):
            text = f"The fridge door has been open {least}{minutes_words(open_for)}."
            await self.tell(opening, text, "told_at")
        elif (
            row["again_at"] is None
            and opening.got_it_at is not None
            and now - opening.got_it_at >= AGAIN_AFTER
        ):
            text = f"The fridge door is still open: {least}{minutes_words(open_for)} now."
            await self.tell(opening, text, "again_at")

    async def tell(self, opening: Opening, text: str, column: str) -> None:
        told: list[int] = []
        for member in self.services.store.list_members():
            if not self.services.store.preferences(member.id, FridgePreferences).fridge_alerts:
                continue
            await self.services.outbox.send(
                member,
                text,
                priority=Priority.URGENT,  # food doesn't wait for a good window
                kind=KIND,
                dedupe_key=f"fridge-door-{opening.id}-{column}",
            )
            told.append(member.id)
        row = self.db.one("SELECT told FROM fridge_door_openings WHERE id = ?", (opening.id,))
        before = set(json.loads(row["told"])) if row else set()
        self.db.execute(
            f"UPDATE fridge_door_openings SET {column} = ?, told = ? WHERE id = ?",
            (to_utc_iso(clock.now()), json.dumps(sorted(before | set(told))), opening.id),
        )
