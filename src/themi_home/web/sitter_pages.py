"""KB9: the sitter card's page, by its link. No sign-in: the link is the key, and it stops
opening at its end. Read-only, apart from the log buttons when a parent allowed them."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from themi.core import keys
from themi.web.kit import Kit


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def ended(request: Request) -> Response:
        return kit.page(request, "sitter.html", status=410, card=None, token="")

    @router.get("/sitter/{token}", response_class=HTMLResponse)
    def sitter(request: Request, token: str, feed: str = "") -> Response:
        links = kit.app.services.maybe(keys.sitter_links)
        link = links.live(token) if links is not None else None
        if links is None or link is None:
            return ended(request)
        response = kit.page(request, "sitter.html", card=links.card(link), token=token, feed=feed)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Robots-Tag"] = "noindex"
        return response

    @router.post("/sitter/{token}/log")
    async def sitter_log(request: Request, token: str) -> Response:
        links = kit.app.services.maybe(keys.sitter_links)
        if links is None or links.live(token) is None:
            return ended(request)
        form = await request.form()
        if undo := str(form.get("undo", "")):  # F91
            links.undo(token, undo)
        else:
            links.log(token, str(form.get("kind", "")), str(form.get("amount", "")))
        return RedirectResponse(f"/sitter/{token}", status_code=303)

    return router
