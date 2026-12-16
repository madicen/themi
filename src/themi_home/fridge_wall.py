"""FX3: the fridge door left open, on the wall (AR7: brought by the fridge's module)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.modules.wall import WallPart
from themi_home.fridge_door import FridgeDoor
from themi_home.wall_alerts import RANK_FRIDGE, Button, WallAlert, countdown, short_time

KEY = "fridge-door-"


def wall_part(door: FridgeDoor) -> WallPart:
    """Whether the wall's awake or asleep. Got it holds the message too."""

    def alerts(view: Any) -> list[WallAlert]:
        now = clock.now()
        opening = door.card(now)
        return [fridge_alert(opening, now, view.tz())] if opening is not None else []

    def answered(key: str, answer: str) -> None:
        if answer == "got_it" and key.startswith(KEY):
            door.got_it(int(key.removeprefix(KEY)))

    return WallPart("fridge-door", alerts=alerts, answered=answered)


def fridge_alert(opening: Any, now: datetime, tz: ZoneInfo) -> WallAlert:
    """FX3: the fridge door left open, counting up from when Themi first saw it open."""
    since = short_time(opening.opened_at.astimezone(tz))
    return WallAlert(
        key=opening.key,
        kind="fridge",
        state="open",
        label="The fridge door is open",
        title="",
        numerals=countdown((now - opening.opened_at).total_seconds()),
        counts="up",
        sub=f"Open since {'at least ' if opening.at_least else ''}{since}",
        detail="",
        ends_at=opening.opened_at,
        rank=RANK_FRIDGE,
        sound="got-it",  # one chirp
        sound_key=opening.key,
        icon="fridge",
        buttons=(Button("got_it", "Got it", main=True),),
    )
