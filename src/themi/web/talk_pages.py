"""Talks (CV7): what each person has thought through with Themi. Only their own."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from themi.core import keys
from themi.web.kit import Kit


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    @router.get("/talks", response_class=HTMLResponse)
    def talks_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        talks = app.services.maybe(keys.talks)
        found = talks.of(session.member) if talks is not None else []
        return kit.with_flash(request, "talks.html", session, talks=found)

    return router
