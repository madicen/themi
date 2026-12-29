"""The household calendar's private link (IN10b): its row on Accounts for admins, and the file
itself, which whoever has the link can read."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from themi.accounts import Member
from themi.calendars.out import PATH, CalendarOut
from themi.calendars.service import CalendarError
from themi.web.accounts_page import back
from themi.web.kit import Kit

ROW = "calendar-out"


def values(out: CalendarOut) -> Callable[[Member], dict[str, Any] | None]:
    def shown(_member: Member) -> dict[str, Any] | None:
        link = out.link()
        if link is None and out.calendar.account() is None:
            return None  # no household calendar to share yet
        return {"calendar_out": link}

    return shown


def routes(kit: Kit, out: CalendarOut) -> APIRouter:
    router = APIRouter()

    @router.post("/family/calendar-link")
    async def make(request: Request) -> Response:
        session, _ = await kit.checked(request, admin=True)
        replaced = out.link() is not None
        out.make(session.member)
        said = "The old link has stopped working, and there's a new one." if replaced else (
            "There's a link now. Anyone who has it can read it."
        )  # fmt: skip
        return kit.redirect(back(ROW), said)

    @router.post("/family/calendar-link/titles")
    async def titles(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        chosen = form.get("titles") == "titles"
        out.show(session.member, titles=chosen)
        said = "The link shows titles now." if chosen else 'The link only says "Busy" now.'
        return kit.redirect(back(ROW), said)

    @router.post("/family/calendar-link/stop")
    async def stop(request: Request) -> Response:
        session, _ = await kit.checked(request, admin=True)
        out.stop(session.member)
        return kit.redirect(back(ROW), "The link has stopped working.")

    @router.api_route(PATH + "/{token}.ics", methods=["GET", "HEAD"])
    async def file(token: str) -> Response:
        if not out.opens(token):
            return Response(status_code=404)
        try:
            data = await out.file()
        except CalendarError:  # the app keeps what it had, and asks again
            return Response(status_code=503, headers={"Retry-After": "900"})
        return Response(
            data,
            media_type="text/calendar; charset=utf-8",
            headers={
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
                "X-Robots-Tag": "noindex",
            },
        )

    return router
