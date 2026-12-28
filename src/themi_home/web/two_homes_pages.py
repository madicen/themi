"""HH15: a child's other home, for their guardians (from the child's card on Children), and the
address the other home's Themi writes to (`POST /two-homes`, JSON, signed)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from themi.accounts import Member
from themi.web.kit import Kit
from themi_home import keys
from themi_home.baby_doses import saved_words
from themi_home.two_homes import PAGE, TwoHomes
from themi_home.two_homes_record import Allergy, Shared, every_words
from themi_home.two_homes_wire import MOST, PATH, HomesError


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def homes() -> TwoHomes:
        return kit.app.services.get(keys.two_homes)

    def record_change(me: Member, link_id: int, action: str, form: dict) -> str:
        link, record = homes().get(link_id), homes().record
        if link is None:
            raise HomesError("That link isn't here any more.")
        row = int(form.get("row") or 0)
        if action == "agree":
            hours = float(form["every"]) if form.get("every") else None
            if record.agree(me, link, row, hours):
                return "Both homes agree now."
            return "Saved. Themi asks before each dose until the other home says the same."
        if action == "seen":
            record.see(me, link, row)
            return "Okay."
        if action == "allergy":
            record.add_allergy(me, link, str(form.get("words", "")))
            return "Added, in both homes."
        if action == "stays":
            record.keep_allergy(me, link, row)
            return "It stays."
        if record.take_away(me, link, row):
            return "Taken away."
        return "It still counts until the other home takes it away too."

    @router.get(PAGE, response_class=HTMLResponse)
    async def page(request: Request, child: int = 0, code: str = "") -> Response:
        session = kit.current(request)
        theirs = homes().children.children_of(session.member.id)
        chosen = next((c for c in theirs if c.id == child), theirs[0] if theirs else None)
        link = homes().of(chosen.id) if chosen else None
        more: list[tuple[str, list[str]]] = []
        medicines: list[Shared] = []
        allergies: list[Allergy] = []
        if chosen is not None and link is not None and link.linked_at is not None:
            if link.linked:
                homes().record.from_settings(link)
            more = await homes().their_more(link)
            medicines = homes().record.shared(link)
            allergies = homes().record.allergies(chosen.id)
        return kit.with_flash(
            request, "two_homes.html", session, page=PAGE, kids=theirs, child=chosen,
            link=homes().of(chosen.id) if chosen else None, code=code, more=more,
            url=homes().services.site_url, switches=homes().more, medicines=medicines,
            allergies=allergies, saved_words=saved_words, every_words=every_words,
        )  # fmt: skip

    @router.post(PAGE)
    async def change(request: Request) -> Response:
        session, form = await kit.checked(request)
        me, action = session.member, str(form.get("action", ""))
        back, said = PAGE, None
        try:
            child_id, link_id = int(form.get("child") or 0), int(form.get("link") or 0)
            back = f"{PAGE}?child={child_id}"
            if action == "code":
                return kit.redirect(f"{back}&code={homes().new_code(me, child_id)}")
            if action == "enter":
                await homes().enter(
                    me, child_id, str(form.get("url", "")), str(form.get("code", ""))
                )
            elif action in ("same", "not_same"):
                link = await homes().same_child(me, link_id, action == "same")
                said = homes().answered(link)
            elif action == "share":
                chosen = {m.id for m in homes().more if form.get(m.id)}
                homes().share(me, link_id, chosen, bool(form.get("house_sees")))
                said = "Saved."
            elif action in ("agree", "seen", "allergy", "gone", "stays"):  # HH16
                said = record_change(me, link_id, action, form)
            elif action == "end":
                await homes().end(me, link_id)
                said = "The link has ended."
        except (HomesError, PermissionError, ValueError) as exc:
            return kit.redirect(back, str(exc))
        return kit.redirect(back, said)

    @router.post(PATH)
    async def answer(request: Request) -> Response:
        raw = await request.body()
        try:
            if len(raw) > MOST:
                raise HomesError("That message is too long.")
            return JSONResponse(await homes().answer(json.loads(raw)))
        except HomesError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except ValueError:
            return JSONResponse({"error": "That isn't a message between homes."}, status_code=400)

    return router
