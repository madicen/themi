"""KB7: the baby card's place on the wall, and what its buttons do (AR7: brought by the Baby
module, `themi.modules.wall`)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.modules.wall import WallDesk, WallPart
from themi_home.baby_wall import BabyWall


def wall_part(baby_wall: BabyWall) -> WallPart:
    """At the top of Together, on the night screen and on the phone's Together page (F97)."""
    return WallPart(
        "baby",
        order=10,
        template="wall/_baby.html",
        card=lambda asked: baby_wall.cards(asking=asked or (0, "")),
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
        takes the last log back."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        child = form.get("child", "")
        asking = (int(child) if child.isdigit() else 0, form.get("ask", ""))
        if not asking[1] and not form.get("back"):
            baby_wall.tap(form, desk.member(request))
        part = form.get("part", "")
        return desk.draw(request, part if part in ("night", "baby") else "columns", baby=asking)

    return router
