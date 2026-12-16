"""The kitchen's timers on the wall (WA3; AR7: brought by the modules that run them): the cook
timers, and the oven's own, set on the range (F73b)."""

from __future__ import annotations

from typing import Any

from themi import clock
from themi.modules.wall import WallPart
from themi_home.cooking_screen import FIRED_SHOWN
from themi_home.cooking_timers import CookingTimers
from themi_home.oven import OvenControl

COOK, OVEN = "timer:", "oven-timer:"


def cook_timers(timers: CookingTimers) -> WallPart:
    """Got it clears one as a tap on the cook screen does; Cancel (F84) goes as from there,
    and the oven's with it when it has one."""

    def answered(key: str, answer: str) -> None:
        if answer == "got_it" and key.startswith(COOK):
            timer_id = int(key.removeprefix(COOK))
            owner = timers.owner_of(timer_id)
            if owner is not None:
                timers.clear(owner, timer_id)

    async def cancel(key: str) -> bool:
        if not key.startswith(COOK):
            return False
        timer_id = int(key.removeprefix(COOK))
        owner = timers.owner_of(timer_id)
        if owner is not None and timers.cancel(owner, timer_id):
            await timers.changed()
        return True

    return WallPart(
        "cook-timers",
        order=10,
        timers=lambda view: timers.shown(clock.now(), FIRED_SHOWN),
        answered=answered,
        cancel=cancel,
    )


def oven_timers(oven: OvenControl) -> WallPart:
    """In the together colour: nobody set it through Themi. Cancel clears it on the range."""

    def rows(view: Any) -> list[dict[str, Any]]:
        tone = view.together_tone()
        return [{**r, "tone": tone} for r in oven.wall_timers(clock.now(), FIRED_SHOWN)]

    async def cancel(key: str) -> bool:
        if not key.startswith(OVEN):
            return False
        await oven.cancel_from_wall(int(key.removeprefix(OVEN)))
        return True

    return WallPart("oven-timers", order=20, timers=rows, cancel=cancel)
