"""VA9: the away screen over the whole wall, and the pet-sitter's ticks on it (AR7: brought
by the Trips module, `themi.modules.wall`)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.modules.wall import WallDesk, WallLayer, WallPart
from themi_home.trip_wall import TripWall


def wall_part(trip_wall: TripWall) -> WallPart:
    def layer(now: datetime) -> WallLayer | None:
        away = trip_wall.screen(now)
        return None if away is None else WallLayer(away, alerts=away.coming_home)

    return WallPart(
        "away",
        template="wall/_away.html",
        layer=layer,
        routes=lambda desk: routes(desk, trip_wall),
    )


def routes(desk: WallDesk, trip_wall: TripWall) -> APIRouter:
    router = APIRouter()

    @router.post("/wall/sitter", response_class=HTMLResponse)
    async def sitter_tap(request: Request) -> Response:
        """VA9: the pet-sitter ticks (or unticks) an item on the away screen; nothing else
        can be changed from it. Answers with the away screen."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        trip_wall.tap(form.get("item", ""))
        return desk.draw(request, "away")

    return router
