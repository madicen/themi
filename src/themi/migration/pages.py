"""MG2: the Account migration page (admins): show a pairing code, pair with another Themi
by its address and code, and the paired list with Remove. And the address the other Themi
pairs through (`POST /migration/pair`, JSON, the code its only key)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from themi.core import keys
from themi.migration.bundle import BundleError
from themi.migration.moves import MoveRefused
from themi.migration.pairing import PATH, NotPaired, PairingError
from themi.web.kit import Kit

PAGE = "/migration"
MOVE = "/migration/move"  # MG3: a member's own move
CHOICES = ("history", "energy")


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
        moves = kit.app.services.maybe(keys.moves)
        return kit.with_flash(
            request, "migration.html", session, peers=found.peers(), url=found.url, code=code,
            staged=moves.staged() if moves is not None else [],
        )  # fmt: skip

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
            moves = kit.app.services.get(keys.moves)
            if action == "receive":  # MG4: a bundle into the staging area
                upload = form.get("bundle")
                data = (
                    await upload.read() if upload is not None and hasattr(upload, "read") else b""
                )
                if not data:
                    return kit.redirect(PAGE, "Choose the bundle file first.")
                staged = moves.receive(session.member, data)
                return kit.redirect(PAGE, f"{staged.member_name}'s bundle checks out. Bring it in?")
            if action == "bring_in":
                _, report = moves.bring_in(session.member, int(form.get("id", 0)))
                rows = sum(report.brought.values())
                return kit.redirect(PAGE, f"Brought in: {rows} things.")
        except (BundleError, MoveRefused, PairingError, PermissionError, ValueError) as exc:
            return kit.redirect(PAGE, str(exc))
        return kit.redirect(PAGE)

    # ----- MG3: her own move: the dry run, then the bundle ------------------------------

    def chosen(form: Any) -> set[str]:
        return {c for c in CHOICES if form.get(c) in ("1", "on")}

    @router.get(MOVE, response_class=HTMLResponse)
    def move_page(request: Request, history: str = "", energy: str = "", to: str = "") -> Response:
        moves = kit.app.services.maybe(keys.moves)
        if moves is None:
            return Response("Not found", status_code=404)
        session = kit.current(request)
        choices = chosen({"history": history, "energy": energy})
        try:
            report = moves.dry_run(session.member, choices)
            refused = ""
        except MoveRefused as exc:
            report, refused = None, str(exc)
        return kit.with_flash(
            request, "migration_move.html", session, report=report, refused=refused,
            peers=moves.pairing.peers(), choices=choices, to=to,
        )  # fmt: skip

    @router.post(MOVE)
    async def make_bundle(request: Request) -> Response:
        moves = kit.app.services.maybe(keys.moves)
        if moves is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        try:
            data = moves.bundle(session.member, int(form.get("to", 0)), chosen(form))
        except (MoveRefused, NotPaired, ValueError) as exc:
            return kit.redirect(MOVE, str(exc))
        name = session.member.name.replace(" ", "-").lower() or "account"
        return Response(
            data,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{name}.themi-bundle"'},
        )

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
