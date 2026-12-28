"""KB7: the baby card's place on the wall, and what its buttons do (AR7: brought by the Baby
module, `themi.modules.wall`)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi import clock
from themi.modules.wall import WallDesk, WallPart
from themi_home.baby_wall import Asked, BabyWall, picked_time


def wall_part(baby_wall: BabyWall) -> WallPart:
    """At the top of Together, on the night screen and on the phone's Together page (F97)."""
    return WallPart(
        "baby",
        order=10,
        template="wall/_baby.html",
        card=lambda asked: baby_wall.cards(asked=asked),
        at_night=True,
        on_phone=True,
        routes=lambda desk: routes(desk, baby_wall),
    )


def routes(desk: WallDesk, baby_wall: BabyWall) -> APIRouter:
    router = APIRouter()

    @router.post("/wall/baby", response_class=HTMLResponse)
    async def baby_tap(request: Request) -> Response:
        """KB7: a button on the baby card logs it now (as whoever's signed in on a phone; on
        a frame at night, as the parent on shift). Answers with the columns, or at night with
        the night screen (`part=night`), on the phone's Together page with the card (`part=baby`).
        F91: `ask` (a kind) shows its question first, `back` puts the buttons back, `undo`
        takes the last log back. KB11: `open` keeps the card open and `at` is the time picked;
        `pick` only moves it."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        child, ask = form.get("child", ""), form.get("ask", "")
        try:
            at = picked_time(form.get("at", ""), clock.now())
        except ValueError:  # a page left open: back to now
            at = None
        if not ask and not form.get("back") and not form.get("pick"):
            baby_wall.tap(form, desk.member(request))
            at = None  # after one log it's now again
        part = form.get("part", "")
        part = part if part in ("night", "baby") else "columns"
        asked = Asked(
            int(child) if child.isdigit() else 0,
            ask,
            open=bool(form.get("open")) and part != "night",
            at=at,
        )
        return desk.draw(request, part, baby=asked)

    return router
