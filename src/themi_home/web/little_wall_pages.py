"""What the Little module puts on the wall (AR7, `themi.modules.wall`): a routine with her as
picture tiles (KL3), and her initial on a done Together chore she helped with (KL4)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.modules.wall import WallDesk, WallPart
from themi_home.little_routines import PictureRoutines
from themi_home.little_together import TogetherTiles


def pictures_part(pictures: PictureRoutines) -> WallPart:
    return WallPart(
        "little",
        order=20,
        template="wall/_little.html",
        card=lambda asked: pictures.cards(),
        routes=lambda desk: picture_routes(desk, pictures),
    )


def helped_part(tiles: TogetherTiles) -> WallPart:
    def helped(task_id: int) -> tuple[str, ...] | None:
        if not tiles.little_ones():
            return None
        return tuple(h.initial for h in tiles.helpers(task_id))

    return WallPart("helped", helped=helped, routes=lambda desk: helped_routes(desk, tiles))


def picture_routes(desk: WallDesk, pictures: PictureRoutines) -> APIRouter:
    router = APIRouter()

    @router.post("/wall/little", response_class=HTMLResponse)
    async def little_tap(request: Request) -> Response:
        """KL3: a touch on a picture tile dims it (ticks the step) or lights it again.
        Answers with the columns; no sound, no message, nothing at the end."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        if form.get("item", "").isdigit():
            pictures.tap(int(form["item"]))
        return desk.draw(request, "columns")

    @router.get("/wall/little/picture/{item_id:int}")
    def little_picture(request: Request, item_id: int) -> Response:
        """KL3: a step's photo, for the wall, only while its tile is showing."""
        if not desk.looking(request):
            return desk.gone()
        found = pictures.picture(item_id)
        if found is None or not pictures.tile_showing(item_id):
            return Response(status_code=404)
        mime, data = found
        return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})

    return router


def helped_routes(desk: WallDesk, tiles: TogetherTiles) -> APIRouter:
    router = APIRouter()

    @router.post("/wall/helped", response_class=HTMLResponse)
    async def helped(request: Request) -> Response:
        """KL4: a long press on a done Together chore: her picture on it for the day, or off
        again. Answers with the columns."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        key = form.get("key", "")
        if key.startswith("task-") and key[5:].isdigit():
            tiles.press(int(key[5:]))
        return desk.draw(request, "columns")

    return router
