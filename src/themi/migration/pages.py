"""MG2: the Account migration page (admins): show a pairing code, pair with another Themi
by its address and code, and the paired list with Remove. And the address the other Themi
pairs through (`POST /migration/pair`, JSON, the code its only key)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from themi.core import keys
from themi.migration.bundle import BundleError
from themi.migration.cancel import PATH as NOTICE_PATH
from themi.migration.family_link import PATH as LINK_PATH
from themi.migration.family_link import LinkEnded
from themi.migration.moves import MoveRefused
from themi.migration.pairing import PATH, NotPaired, PairingError
from themi.web.kit import Kit

PAGE = "/migration"
MOVE = "/migration/move"  # MG3: a member's own move
CHOICES = ("history", "energy", "link")
FAMILY = "/migration/family"  # MG6: her family link, on the new Themi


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
            links=moves.links.links("out") if moves is not None else [],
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
                _, report, invite = moves.bring_in(session.member, int(form.get("id", 0)))
                rows = sum(report.brought.values())
                said = f"Brought in: {rows} things."
                if invite:  # MG5: her Telegram re-pairs with this Themi's bot
                    said += f" Their code for this Themi's bot: /start {invite}"
                return kit.redirect(PAGE, said)
        except (BundleError, MoveRefused, PairingError, PermissionError, ValueError) as exc:
            return kit.redirect(PAGE, str(exc))
        return kit.redirect(PAGE)

    # ----- MG3: her own move: the dry run, then the bundle ------------------------------

    def chosen(form: Any) -> set[str]:
        return {c for c in CHOICES if form.get(c) in ("1", "on")}

    @router.get(MOVE, response_class=HTMLResponse)
    def move_page(
        request: Request, history: str = "", energy: str = "", link: str = "", to: str = ""
    ) -> Response:
        moves = kit.app.services.maybe(keys.moves)
        if moves is None:
            return Response("Not found", status_code=404)
        session = kit.current(request)
        choices = chosen({"history": history, "energy": energy, "link": link})
        try:
            report = moves.dry_run(session.member, choices)
            refused = ""
        except MoveRefused as exc:
            report, refused = None, str(exc)
        return kit.with_flash(
            request, "migration_move.html", session, report=report, refused=refused,
            peers=moves.pairing.peers(), choices=choices, to=to,
            moves=moves.moves_for(session.member), me=session.member,
            telling=moves.notices.unsent_moves(),
            children=kit.app.store.children_of(session.member.id),
        )  # fmt: skip

    @router.post(MOVE)
    async def make_bundle(request: Request) -> Response:
        moves = kit.app.services.maybe(keys.moves)
        if moves is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        me, action = session.member, str(form.get("action", "start"))
        try:
            if action == "start":  # MG5: her own move, or a guardian's for her child
                who = str(form.get("member", ""))
                member = kit.app.store.get_member(int(who)) if who.isdigit() else me
                move = await moves.start(me, member, int(form.get("to", 0)), chosen(form))
                if move.status == "waiting":
                    return kit.redirect(MOVE, "Started: it waits for a guardian's confirm.")
                return kit.redirect(MOVE, f"Moved. Take the bundle to {move.peer_name}.")
            if action == "confirm":
                move = await moves.confirm(me, int(form.get("move", 0)))
                return kit.redirect(MOVE, "Confirmed.")
            if action == "cancel":
                moves.cancel(me, int(form.get("move", 0)))
                if moves.notices.unsent_moves():  # MG7: tell the new Themi now, or later
                    await moves.notices.send_due()
                return kit.redirect(MOVE, "Cancelled: this is your live account again.")
            if action == "bundle":
                data = moves.bundle_of(me, int(form.get("move", 0)))
                name = me.name.replace(" ", "-").lower() or "account"
                return Response(
                    data,
                    media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{name}.themi-bundle"'},
                )
        except (MoveRefused, NotPaired, ValueError) as exc:
            return kit.redirect(MOVE, str(exc))
        return kit.redirect(MOVE)

    # ----- MG6: the family link -------------------------------------------------------------

    @router.post(LINK_PATH)
    async def link_answer(request: Request) -> Response:
        links = kit.app.services.maybe(keys.family_links)
        if links is None:
            return JSONResponse({"error": "Family links aren't on here."}, status_code=404)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError
            return JSONResponse(links.answer(body))
        except LinkEnded as exc:
            return JSONResponse({"error": str(exc)}, status_code=410)
        except PairingError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except (KeyError, ValueError):
            return JSONResponse({"error": "That isn't a family-link request."}, status_code=400)

    @router.get(FAMILY, response_class=HTMLResponse)
    async def family_page(request: Request) -> Response:
        links = kit.app.services.maybe(keys.family_links)
        if links is None:
            return Response("Not found", status_code=404)
        session = kit.current(request)
        link = links.hers(session.member)
        calendar: list[Any] = []
        contacts: list[Any] = []
        problem = ""
        if link is not None:
            try:
                calendar = (await links.ask(session.member, "calendar"))["calendar"]
                contacts = (await links.ask(session.member, "contacts"))["contacts"]
            except PairingError as exc:
                problem = str(exc)
        return kit.with_flash(
            request, "migration_family.html", session, link=links.hers(session.member),
            calendar=calendar, contacts=contacts, problem=problem,
        )  # fmt: skip

    @router.post(FAMILY)
    async def family_end(request: Request) -> Response:
        links = kit.app.services.maybe(keys.family_links)
        if links is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        try:
            await links.end(session.member, int(form.get("id", 0)))
        except (PermissionError, ValueError) as exc:
            return kit.redirect(FAMILY, str(exc))
        back = PAGE if form.get("from") == "admin" else FAMILY
        return kit.redirect(back, "The family link has ended.")

    # ----- MG7: a cancel reaches the new Themi ---------------------------------------------

    @router.post(NOTICE_PATH)
    async def notice(request: Request) -> Response:
        moves = kit.app.services.maybe(keys.moves)
        if moves is None:
            return JSONResponse({"error": "Account migration isn't on here."}, status_code=404)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError
            undone = moves.notices.answer(body)
        except PairingError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except (KeyError, ValueError):
            return JSONResponse({"error": "That isn't a notice."}, status_code=400)
        if undone.found:
            await moves.tell_cancelled(undone)
        return JSONResponse({"done": True})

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
