"""KB9: the sitter card's page, by its link. No sign-in: the link is the key, and it stops
opening at its end. Read-only, apart from the log buttons when a parent allowed them."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from themi.web.kit import Kit
from themi_home import keys
from themi_home.baby import QUESTIONS, slid


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def ended(request: Request) -> Response:
        return kit.page(request, "sitter.html", status=410, card=None, token="")

    @router.get("/sitter/{token}", response_class=HTMLResponse)
    def sitter(request: Request, token: str, ask: str = "") -> Response:
        links = kit.app.services.maybe(keys.sitter_links)
        link = links.live(token) if links is not None else None
        if links is None or link is None:
            return ended(request)
        response = kit.page(
            request,
            "sitter.html",
            card=links.card(link),
            token=token,
            question=QUESTIONS.get(ask, ""),
            ask=ask,
        )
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
            details = {k: str(form[k]) for k in ("amount", "diaper") if form.get(k)}
            if amount := slid(str(form.get("ounces", ""))):  # F95: the slider
                details["amount"] = amount
            links.log(token, str(form.get("kind", "")), details)
        return RedirectResponse(f"/sitter/{token}", status_code=303)

    return router
