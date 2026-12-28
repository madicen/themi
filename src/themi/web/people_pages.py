"""HH3: "Your people": who someone's partners are, and who Themi may tell. Each person's own
page: nobody else sees the list, an admin included."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue
from themi.accounts.ties import HEARS
from themi.core.people import PAGE, PeopleTalk
from themi.web.kit import Kit

HEARS_WORDS = {
    "medicine": "Hears about a medicine I haven't ticked off in burnout mode",
    "tasks": "Takes on what can't wait in burnout mode",
    "company": "Can be told I'd like some company, with a tap of mine",
}
CHILD_TEXT = "That page is for the grown-ups."


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    store = kit.app.store
    ties, talk = store.ties, PeopleTalk(kit.app.services)

    @router.get(PAGE, response_class=HTMLResponse)
    def people_page(request: Request) -> Response:
        session = kit.current(request)
        member = session.member
        if member.is_child:
            return kit.redirect("/", CHILD_TEXT)
        told = {t.person.id: t.hears for t in ties.told(member)}
        partners, asked_by = ties.partners(member), ties.asked_by(member)
        waiting, others = ties.waiting_on(member), ties.others(member)
        chosen = [t.person for t in ties.told(member)]
        return kit.with_flash(
            request,
            "people.html",
            session,
            page=PAGE,
            partners=partners,
            asked_by=asked_by,
            waiting=waiting,
            could_ask=[m for m in others if m not in (*partners, *asked_by, *waiting)],
            people=[*chosen, *(m for m in others if m not in chosen)],
            told=told,
            hears=HEARS_WORDS,
        )

    @router.post(PAGE + "/partners/{person_id:int}")
    async def partner(request: Request, person_id: int) -> Response:
        session, form = await kit.checked(request)
        back = f"{PAGE}#partners"
        if form.get("do") == "end":
            ended = ties.end(session.member, person_id)
            return kit.redirect(back, "Done." if ended else None)
        try:
            agreed = await talk.ask(session.member, person_id)
        except InvalidValue as exc:
            return kit.redirect(back, f"{str(exc).capitalize()}.")
        return kit.redirect(back, "Saved." if agreed else "Asked. It counts once they say yes.")

    @router.post(PAGE + "/tell/{person_id:int}")
    async def tell(request: Request, person_id: int) -> Response:
        session, form = await kit.checked(request)
        back = f"{PAGE}#tell"
        if form.get("do") == "first":
            ties.first(session.member, person_id)
            return kit.redirect(back, "Saved.")
        try:
            ties.tell(session.member, person_id, [h for h in HEARS if form.get(h) == "on"])
        except InvalidValue as exc:
            return kit.redirect(back, f"{str(exc).capitalize()}.")
        return kit.redirect(back, "Saved.")

    return router
