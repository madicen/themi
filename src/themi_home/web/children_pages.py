"""KM3: turning a child's stage on, and giving or taking back what she may do on her own,
from the /children page (KM2's, in the core)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from themi.accounts import AccountsError
from themi.core import keys
from themi.web.kit import Kit


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    @router.post("/children/{child_id:int}/stage")
    async def turn_on_stage(request: Request, child_id: int) -> Response:
        session, form = await kit.checked(request)
        children = kit.app.services.get(keys.children)
        try:
            on = children.turn_on(session.member, child_id, str(form.get("stage", "")))
        except AccountsError as exc:
            return kit.redirect("/children", str(exc))
        child = children.get(child_id)
        return kit.redirect("/children", f"{on.stage.title} is on for {child.called}.")

    @router.post("/children/{child_id:int}/grants")
    async def change_grant(request: Request, child_id: int) -> Response:
        session, form = await kit.checked(request)
        children = kit.app.services.get(keys.children)
        name = str(form.get("grant", ""))
        try:
            if form.get("action") == "take_back":
                children.take_back(session.member, child_id, name)
                return kit.redirect("/children", "Taken back.")
            grant = children.give(session.member, child_id, name)
        except AccountsError as exc:
            return kit.redirect("/children", str(exc))
        return kit.redirect(
            "/children", f"Given: {children.get(child_id).spoken(grant.words.lower())}."
        )

    return router
