"""Rules and memory: locked rules, your drafts, remembered facts, and the repair log.

Facts shown are household facts plus the member's own personal ones;
nothing else can be seen or edited, whatever a form says.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Member, NotFound, PermissionDenied
from themi.core import keys
from themi.core.rules import RuleError
from themi.core.tools import ToolFailed
from themi.standard.memory import Fact, Memory
from themi.standard.places import NameTaken, SavedPlace, read_hours
from themi.web.kit import Kit

# WS12: the page's tabs, and where each change goes back to
TABS = ("rules", "memory", "places", "journal")
RULES, MEMORY = "/knowledge?tab=rules", "/knowledge?tab=memory"
PLACES, JOURNAL = "/knowledge?tab=places", "/knowledge?tab=journal"


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def memory() -> Memory:
        assert app.services.maybe(keys.memory) is not None
        return app.services.maybe(keys.memory)

    @router.get("/knowledge", response_class=HTMLResponse)
    def knowledge_page(request: Request, q: str = "", tab: str = "") -> HTMLResponse:
        session = kit.current(request)
        member = session.member
        tab = tab if tab in TABS else ("journal" if q.strip() else "rules")  # WS12
        journal = app.services.maybe(keys.journal)
        query = q.strip()[:200]
        entries = (
            []
            if journal is None
            else journal.search(member, query, limit=20)
            if query
            else journal.recent(member)
        )
        locked, personal = app.rulebook.household(), app.rulebook.personal(member)
        facts, places = memory().visible(member), memory().places.visible(member)
        counts = {
            "rules": len(locked) + len(personal),
            "memory": len(facts),
            "places": len(places),
            "journal": len(journal.recent(member)) if journal is not None else 0,
        }
        return kit.with_flash(
            request,
            "knowledge.html",
            session,
            tab=tab,
            counts=counts,
            locked=locked,
            personal=personal,
            drafts=app.rulebook.drafts(member),
            facts=facts,
            places=places,
            parking_at=parking_for(places),
            repairs=list(reversed(memory().repairs(member.id)))[:20],
            entries=entries,
            query=query,
        )

    # ----- the journal (M1) ---------------------------------------------------------

    @router.post("/journal/{entry_id:int}/delete")
    async def delete_entry(request: Request, entry_id: int) -> Response:
        session, _ = await kit.checked(request)
        journal = app.services.maybe(keys.journal)
        if journal is None or not journal.delete(session.member, entry_id):
            return kit.redirect(JOURNAL, "That entry isn't one of yours.")
        return kit.redirect(JOURNAL, "Deleted that day from your journal.")

    # ----- rules ------------------------------------------------------------------

    @router.post("/rules/{rule_id:int}/{change}")
    async def change_rule(request: Request, rule_id: int, change: str) -> Response:
        session, _ = await kit.checked(request)
        rulebook = app.rulebook
        try:
            if change == "lock":
                message = await rulebook.lock(rule_id, session.member)
            elif change == "discard":
                message = await rulebook.discard(rule_id, session.member)
            elif change == "retire":
                rulebook.unlock(rule_id, session.member)
                message = "That rule is retired."
            else:
                return kit.page(request, "message.html", 404, title="Not found", body="")
        except (RuleError, PermissionDenied, NotFound) as exc:
            message = str(exc) or "That one can't be changed from here."
        return kit.redirect(RULES, message)

    # ----- facts ------------------------------------------------------------------

    def editable(member: Member, fact_id: int) -> Fact | None:
        try:
            fact = memory().get(fact_id)
        except NotFound:
            return None
        return fact if memory().can_edit(member, fact) else None

    @router.post("/facts/{fact_id:int}/{change}")
    async def change_fact(request: Request, fact_id: int, change: str) -> Response:
        session, form = await kit.checked(request)
        fact = editable(session.member, fact_id)
        if fact is None:
            return kit.redirect(MEMORY, "That fact isn't one you can change.")
        if change == "pin":
            memory().pin(fact.id, True)
            message = "Pinned: it's always in front of Themi now."
        elif change == "unpin":
            memory().pin(fact.id, False)
            message = "Unpinned: it comes up when it's relevant."
        elif change == "edit":
            text = str(form.get("fact", "")).strip()
            if not text:
                return kit.redirect(f"{MEMORY}#fact-{fact.id}", "A fact needs some words.")
            memory().correct(fact.id, text)
            if "keywords" in form:  # F57a
                memory().set_keywords(fact.id, str(form.get("keywords", "")))
            message = "Updated."
        elif change == "delete":
            memory().forget(fact.id)
            message = "Forgotten."
        else:
            return kit.page(request, "message.html", 404, title="Not found", body="")
        kept = "" if change == "delete" else f"#fact-{fact.id}"
        return kit.redirect(f"{MEMORY}{kept}", message)

    # ----- places (F57b) ---------------------------------------------------------------

    def parking_for(places: list[SavedPlace]) -> dict[int, tuple[int, str]]:
        """PW2: each saved place's parking and walk-in minutes kept, and where they came
        from ('said' or 'estimate')."""
        travel = app.services.maybe(keys.travel)
        if travel is None:
            return {}
        found = {p.id: travel.parking_at(p.address) for p in places}
        return {k: v for k, v in found.items() if v is not None}

    async def save_parking(member: Member, place: SavedPlace, form: object) -> str:
        """PW2: the page's "Parking and walk-in" for a saved place: a number is said for it,
        blank takes back what was said (the map's guess, or the person's default, again)."""
        travel = app.services.maybe(keys.travel)
        said = str(form.get("parking_minutes", "") or "").strip()  # type: ignore[attr-defined]
        if travel is None:
            return ""
        kept = travel.parking_at(place.address)
        if not said:
            if kept is not None and kept[1] == "said":
                await travel.forget_parking(place.address)
            return ""
        try:
            minutes = max(0, min(int(said), 60))
        except ValueError:
            return " Parking minutes need a number."
        if kept == (minutes, "said"):
            return ""
        try:
            await travel.set_parking(member, place.name, minutes)
        except ToolFailed as exc:
            return f" {exc}"
        return ""

    def place_fields(form: object) -> dict[str, object]:
        get = form.get  # type: ignore[attr-defined]
        try:
            early = int(str(get("arrive_early", "") or 0))
        except ValueError:
            early = 0
        said = " ".join(str(get("hours", "")).split())
        return {
            "aliases": str(get("aliases", "")),
            "note": str(get("note", "")),
            "arrive_early": early,
            "hours": read_hours(said) if said else {},  # F58e: ValueError when unreadable
        }

    def place_problem(exc: ValueError) -> str:
        said = str(exc)
        if said.startswith("couldn't read those hours"):
            return (
                "Couldn't read those hours. Say them like "
                "“weekdays 6:30-8:30 pm, weekends 12-8:30 pm”."
            )
        return "A place needs a name and an address."

    @router.post("/places/new")
    async def add_place(request: Request) -> Response:
        session, form = await kit.checked(request)
        scope = "member" if form.get("about") == "personal" else "family"
        try:
            place = memory().places.save(
                session.member,
                str(form.get("name", "")),
                str(form.get("address", "")),
                scope=scope,
                **place_fields(form),  # type: ignore[arg-type]
            )
        except NameTaken as exc:  # F109b: to the one there is, to change it
            said = f"There's already a place called {exc.place.name}: change that one, below."
            return kit.redirect(f"{PLACES}#place-{exc.place.id}", said)
        except ValueError as exc:
            return kit.redirect(PLACES, place_problem(exc))
        return kit.redirect(PLACES, f"Saved {place.name}.")

    @router.post("/places/{place_id:int}/{change}")
    async def change_place(request: Request, place_id: int, change: str) -> Response:
        session, form = await kit.checked(request)
        places = memory().places
        try:
            place = places.get(place_id)
        except NotFound:
            place = None
        if place is None or not places.can_edit(session.member, place):
            return kit.redirect(PLACES, "That place isn't one you can change.")
        if change == "edit":
            try:
                places.update(
                    place.id,
                    str(form.get("name", "")),
                    str(form.get("address", "")),
                    **place_fields(form),  # type: ignore[arg-type]
                )
            except ValueError as exc:
                return kit.redirect(PLACES, place_problem(exc))
            message = "Updated." + await save_parking(session.member, place, form)  # PW2
        elif change == "delete":
            places.remove(place.id)
            message = f"Forgot {place.name}."
        else:
            return kit.page(request, "message.html", 404, title="Not found", body="")
        return kit.redirect(PLACES, message)

    return router
