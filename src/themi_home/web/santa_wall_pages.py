"""SN2: Santa's card on the wall, and the tracker it opens; SN4: his line on the night screen, and
Christmas morning over the wall (AR7: brought by the Santa module,
`themi.modules.wall`)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.modules.wall import WallDesk, WallLayer, WallPart
from themi_home.santa_wall import SantaWall

MORNING = "santa_morning"
OPEN_FOR = 600  # seconds without a touch: long enough to sit and watch him


def wall_part(santa_wall: SantaWall) -> WallPart:
    """Among the modules' cards, and on the phone's Together page."""
    return WallPart(
        "santa",
        order=5,
        template="wall/_santa.html",
        card=lambda asked: santa_wall.cards(),
        at_night=True,  # SN4
        on_phone=True,
        left_out=santa_wall.santa.side.left_out,  # SN3
        routes=lambda desk: routes(desk, santa_wall),
    )


def morning_part(santa_wall: SantaWall) -> WallPart:
    """SN4: Christmas morning, a layer under the wall's alerts and the tracker."""

    def layer(now: datetime) -> WallLayer | None:
        shown = santa_wall.morning(now)
        return WallLayer(shown, alerts=True) if shown else None

    return WallPart(MORNING, template="wall/_santa_morning.html", layer=layer)


def routes(desk: WallDesk, santa_wall: SantaWall) -> APIRouter:
    router = APIRouter()

    @router.get("/wall/view/santa", response_class=HTMLResponse)
    def tracker(request: Request) -> Response:
        """The big globe, with a slider over the whole night."""
        if not desk.looking(request):
            return desk.gone()
        view = santa_wall.tracker()
        if view is None:
            return HTMLResponse("", status_code=404)
        return desk.sheet(request, "_view_santa.html", close_after=OPEN_FOR, view=view)

    @router.get("/wall/santa/way")
    def way(request: Request) -> Response:
        """His night as it stands, for a tracker that's open: a grown-up's word moves him."""
        if not desk.looking(request):
            return desk.gone()
        found = santa_wall.way()
        if found is None:
            return Response(status_code=404)
        return Response(found, media_type="application/json", headers={"Cache-Control": "no-store"})

    @router.post("/wall/santa/close", response_class=HTMLResponse)
    async def close(request: Request) -> Response:
        """SN4: Close on Christmas morning."""
        if await desk.posted(request) is None:
            return desk.gone()
        santa_wall.santa.side.close_morning()
        return desk.draw(request, MORNING)

    return router
