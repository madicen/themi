"""SN6: how the family does Christmas for each child, for her guardians (from her card on
Children)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import PermissionDenied
from themi.web.kit import Kit
from themi_home.santa_children import CHOICES, PAGE, SantaChildren


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def santa() -> SantaChildren:
        return kit.app.services.get(SantaChildren)

    @router.get(PAGE, response_class=HTMLResponse)
    def page(request: Request, child: int = 0) -> Response:
        session = kit.current(request)
        theirs = santa().children.children_of(session.member.id)
        first = [c for c in theirs if c.id == child]
        kids = [*first, *(c for c in theirs if c.id != child)]
        return kit.with_flash(
            request, "santa_children.html", session, choices=CHOICES, page=PAGE,
            kids=[(c, santa().choice(c.id)) for c in kids],
        )  # fmt: skip

    @router.post(PAGE)
    async def choose(request: Request) -> Response:
        session, form = await kit.checked(request)
        try:
            child = int(str(form.get("child", "0")) or 0)
            payload = {"child": child, "to": str(form.get("choice", ""))}
            if payload["to"] not in CHOICES:
                raise ValueError("Pick one of the three.")
            said = await santa().on_button(session.member, payload)
        except (PermissionDenied, ValueError) as exc:
            return kit.redirect(PAGE, str(exc))
        return kit.redirect(f"{PAGE}?child={child}", said)

    return router
