"""MG2: the Account migration page (admins): show a pairing code, pair with another Themi
by its address and code, and the paired list with Remove. And the address the other Themi
pairs through (`POST /migration/pair`, JSON, the code its only key)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from themi.core import keys
from themi.migration.pairing import PATH, PairingError
from themi.web.kit import Kit

PAGE = "/migration"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def pairing() -> Any:
        return kit.app.services.maybe(keys.pairing)

    @router.get(PAGE, response_class=HTMLResponse)
    def page(request: Request, code: str = "") -> Response:
        found = pairing()
        if found is None:
            return Response("Not found", status_code=404)
        session = kit.admin(request)
        return kit.with_flash(
            request, "migration.html", session, peers=found.peers(), url=found.url, code=code
        )

    @router.post(PAGE)
    async def change(request: Request) -> Response:
        found = pairing()
        if found is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request, admin=True)
        action = str(form.get("action", ""))
        try:
            if action == "code":
                code = found.new_code(session.member)
                return kit.redirect(f"{PAGE}?code={code}")
            if action == "pair":
                peer = await found.pair(
                    session.member, str(form.get("url", "")).strip(), str(form.get("code", ""))
                )
                return kit.redirect(PAGE, f"Paired with {peer.name}.")
            if action == "remove":
                found.remove(session.member, int(form.get("id", 0)))
                return kit.redirect(PAGE, "Removed.")
        except (PairingError, PermissionError, ValueError) as exc:
            return kit.redirect(PAGE, str(exc))
        return kit.redirect(PAGE)

    @router.post(PATH)
    async def accept(request: Request) -> Response:
        found = pairing()
        if found is None:
            return JSONResponse({"error": "Pairing isn't on here."}, status_code=404)
        try:
            offer = await request.json()
            if not isinstance(offer, dict):
                raise ValueError
            return JSONResponse(found.accept(offer))
        except PairingError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except ValueError:
            return JSONResponse({"error": "That isn't a pairing offer."}, status_code=400)

    return router
