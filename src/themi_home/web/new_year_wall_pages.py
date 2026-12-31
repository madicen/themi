"""NY2: the New Year's Eve banner on the wall, and the ball drop: opened from the banner, or by
itself over the wall (brought by the New Year module, `themi.modules.wall`)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.modules.wall import WallDesk, WallLayer, WallPart
from themi_home.new_year_wall import NewYearWall

PART = "new_year"
BALL = "new_year_ball"
MORNING = "new_year_morning"


def wall_part(on_wall: NewYearWall) -> WallPart:
    """A strip under Themi's note, and on the phone's Today."""
    return WallPart(
        PART,
        order=5,
        template="wall/_new_year.html",
        card=lambda asked: on_wall.cards(),
        under_note=True,
        at_night=True,  # NY6
        hides_clock=on_wall.hides_clock,  # NY5
        left_out=on_wall.new_year.side.private.left_out,  # NY4
        routes=lambda desk: routes(desk, on_wall),
    )


def ball_part(on_wall: NewYearWall) -> WallPart:
    """The ball drop when it opens itself: a layer under the wall's alerts."""

    def layer(now: datetime) -> WallLayer | None:
        shown = on_wall.layer(now)
        return WallLayer(shown, alerts=True) if shown else None

    return WallPart(BALL, template="wall/_view_new_year.html", layer=layer)


def morning_part(on_wall: NewYearWall) -> WallPart:
    """NY6: New Year's morning, a layer under the wall's alerts and the fireworks."""

    def layer(now: datetime) -> WallLayer | None:
        shown = on_wall.morning(now)
        return WallLayer(shown, alerts=True) if shown else None

    return WallPart(MORNING, template="wall/_new_year_morning.html", layer=layer)


def routes(desk: WallDesk, on_wall: NewYearWall) -> APIRouter:
    router = APIRouter()

    @router.get("/wall/view/new-year", response_class=HTMLResponse)
    def ball_drop(request: Request) -> Response:
        """The countdown and the ball, from the banner. It closes itself (new-year.js), and
        never while the ball is coming down."""
        if not desk.looking(request):
            return desk.gone()
        view = on_wall.again() if request.query_params.get("again") else on_wall.view()
        if view is None:
            return HTMLResponse("", status_code=404)
        return desk.sheet(request, "_view_new_year.html", close_after=0, view=view)

    @router.get("/wall/new-year/ball")
    def ball(request: Request) -> Response:
        """The drop as it stands, for one that's open: a grown-up's word moves it."""
        if not desk.looking(request):
            return desk.gone()
        found = on_wall.ball()
        if found is None:
            return Response(status_code=404)
        return Response(found, media_type="application/json", headers={"Cache-Control": "no-store"})

    @router.post("/wall/new-year/close", response_class=HTMLResponse)
    async def close(request: Request) -> Response:
        """NY6: Close on New Year's morning, for every frame."""
        if await desk.posted(request) is None:
            return desk.gone()
        on_wall.new_year.side.close_morning()
        return desk.draw(request, MORNING)

    return router
