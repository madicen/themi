"""AP5: My Themi on the wall: whose, the number while their phone is asked, and the visit."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi_home.wall_desk import Desk
from themi_home.wall_visits import ASK_TTL, COOK_SCREEN, COOKING, CantAsk, WallVisits


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()
    kit = desk.kit
    visits: WallVisits = desk.services.get(WallVisits)

    def sheet(request: Request, **values: object) -> HTMLResponse:
        return desk.sheet(
            request,
            "_view_mine.html",
            **{"close_after": int(ASK_TTL.total_seconds()), "ask": None, "said": "", **values},
        )

    @router.get("/wall/mine", response_class=HTMLResponse)
    def whose(request: Request) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        if desk.frame(request) is None:  # on their own phone they're signed in already
            return Response(headers={"HX-Redirect": "/"})
        if not visits.settings().my_themi:
            return HTMLResponse("", status_code=404)
        view = desk.view()
        people = view.people()
        return sheet(
            request,
            people=[(m.id, m.name, view.tone_of(m)) for m in people],
            cooks=[(m.id, m.name, view.tone_of(m)) for m in people if visits.is_cooking(m)],
        )

    @router.post("/wall/mine", response_class=HTMLResponse)
    async def ask(request: Request) -> Response:
        form = await desk.posted(request)
        device = desk.frame(request)
        if form is None or device is None:
            return desk.gone()
        member = next(
            (m for m in desk.view().people() if str(m.id) == form.get("member", "")), None
        )
        if member is None or not visits.settings().my_themi:
            return HTMLResponse("", status_code=404)
        opens = COOKING if form.get("opens") == COOKING else ""
        if opens and not visits.is_cooking(member):
            return sheet(request, said=f"{member.name} isn't cooking just now.")
        try:
            asked = await visits.ask(device, member, opens)
        except CantAsk as why:
            return sheet(request, said=str(why))
        return sheet(request, ask=asked, whose=member.name)

    @router.get("/wall/mine/{ask_id:int}", response_class=HTMLResponse)
    async def waiting(request: Request, ask_id: int) -> Response:
        """The sheet's poll while it waits: nothing new, the visit, or that it won't open."""
        device = desk.frame(request)
        if device is None:
            return desk.gone()
        found = visits.waiting(device, ask_id)
        if found is not None and found.state == "asked":
            return Response(status_code=204)
        token = None
        if found is not None and found.state == "yes":
            token = await visits.open(device, found)
        if token is None:
            return sheet(request, said="That wasn't opened.")
        assert found is not None
        to = COOK_SCREEN if found.opens == COOKING else "/"
        response = Response(headers={"HX-Redirect": to, "Cache-Control": "no-store"})
        kit.visit(response, token)
        return response

    return router
