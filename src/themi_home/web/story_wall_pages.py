"""SY2: stories on the wall: choosing one and the story itself, opened by a tap and never by
Themi; SY6: the small button for any day (brought by the Stories module, `themi.modules.wall`)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.modules.wall import WallDesk, WallPart
from themi_home.stories import NAME, QUIETLY, Stories, Told
from themi_home.web.story_pages import clip_file


def wall_part(stories: Stories) -> WallPart:
    return WallPart(
        NAME,
        order=40,
        template="wall/_stories.html",
        card=lambda asked: (stories.button(early=False),) if stories.out() else (),
        under_note=True,
        routes=lambda desk: routes(desk, stories),
    )


def routes(desk: WallDesk, stories: Stories) -> APIRouter:
    router = APIRouter()

    def shown(request: Request, told: Told) -> Response:
        quiet = bool(request.query_params.get("quiet"))
        sound = stories.sound(told, wall=True, quiet=quiet)
        return desk.sheet(request, "_view_story.html", story=told, sound=sound)

    def choosing(request: Request) -> Response:
        """Up to four; the only one there is opens at once, unless it was asked for aloud (SY6):
        what reads is always a tap."""
        found = stories.to_choose()
        if not found:
            return HTMLResponse("", status_code=404)
        if len(found) == 1 and not request.query_params.get("asked"):
            return shown(request, found[0])
        quiet = QUIETLY if request.query_params.get("quiet") else ""
        return desk.sheet(request, "_view_stories.html", stories=found, quiet=quiet)

    @router.get("/wall/view/stories", response_class=HTMLResponse)
    def choose(request: Request) -> Response:
        if not desk.looking(request):
            return desk.gone()
        return choosing(request)

    @router.get("/wall/view/story/{key}", response_class=HTMLResponse)
    def story(request: Request, key: str) -> Response:
        """One that's on the wall. One a grown-up has just taken off is gone: the rest are
        there to choose from."""
        if not desk.looking(request):
            return desk.gone()
        told = stories.get(key)
        if told is None or not told.on_wall:
            return choosing(request)
        return shown(request, told)

    @router.get("/wall/story/{key}/clip/{n:int}")
    def clip(request: Request, key: str, n: int) -> Response:
        """SY4"""
        if not desk.looking(request):
            return desk.gone()
        told = stories.get(key)
        if told is None or not told.on_wall:
            return Response(status_code=404)
        return clip_file(stories, told, n)

    return router
