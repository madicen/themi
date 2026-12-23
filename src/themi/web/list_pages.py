"""Lists (L1a): Themi's named lists, the household's and your own.

You see the household's lists and your personal ones, never someone else's personal list,
whatever a form says. Changes here are the person's own, so nothing waits for a yes.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue, Member
from themi.core import keys
from themi.standard.lists import ListItem, Lists, NamedList
from themi.web.kit import Kit, Undo


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def lists() -> Lists:
        assert app.services.maybe(keys.lists) is not None
        return app.services.maybe(keys.lists)

    def mine(member: Member, list_id: int) -> NamedList | None:
        return lists().get(list_id, member)

    def item_of(nl: NamedList, item_id: int) -> ListItem | None:
        return next((i for i in nl.items if i.id == item_id), None)

    def back(nl: NamedList | None, message: str | None = None) -> Response:
        """The Lists page with this list open (W4), so ticking in the shop keeps your place."""
        if nl is None:
            return kit.redirect("/lists", message)
        return kit.redirect(f"/lists?open={nl.id}#list-{nl.id}", message)

    @router.get("/lists", response_class=HTMLResponse)
    def lists_page(request: Request, opened: str = Query("", alias="open")) -> HTMLResponse:
        session = kit.current(request)
        found = lists().visible(session.member)
        groceries = app.services.maybe(keys.groceries)
        chosen = bool(opened)  # WS4: on a phone, a list they picked is shown on its own
        if not opened:  # the grocery list is the one used most; else the first list
            opened = "groceries" if groceries else str(found[0].id) if found else ""
        needed = groceries.needed() if groceries else None
        names = {m.id: m.name for m in app.store.list_members()}
        return kit.with_flash(
            request,
            "lists.html",
            session,
            lists=found,
            stores={nl.id: lists().stores(nl) for nl in found if nl.purpose},
            someday={nl.id: _whose(lists(), nl) for nl in found if nl.purpose},
            groceries=needed,
            grocery_groups=_by_store(app, needed) if needed else [],
            why={i.id: _why(i, session.member, names) for i in needed or []},
            fill=groceries.cart_fill() if groceries else None,
            opened=opened,
            chosen=chosen,
        )

    @router.post("/lists/{list_id:int}/items/{item_id:int}/back")
    async def untick_item(request: Request, list_id: int, item_id: int) -> Response:
        """WS4: Undo after a tick: back on the list, as it was."""
        session, _ = await kit.checked(request)
        nl = mine(session.member, list_id)
        item = item_of(nl, item_id) if nl else None
        if item is None:
            return kit.redirect("/lists", "That item isn't on a list you can see any more.")
        if item.done:
            lists().tick(item, False, session.member)
        return back(nl, f"{item.name} is back on {nl.name}." if nl else None)

    @router.post("/lists")
    async def create_list(request: Request) -> Response:
        session, form = await kit.checked(request)
        personal = form.get("personal") == "on"
        try:
            nl = lists().create(session.member, str(form.get("name", "")), personal=personal)
        except InvalidValue as exc:
            return kit.redirect("/lists", f"{str(exc).capitalize()}.")
        return back(nl, f"Made the list {nl.name}.")

    @router.post("/lists/{list_id:int}/add")
    async def add_item(request: Request, list_id: int) -> Response:
        session, form = await kit.checked(request)
        nl = mine(session.member, list_id)
        if nl is None:
            return kit.redirect("/lists", "That list isn't one you can see.")
        try:
            added = lists().add(nl, [str(form.get("item", ""))], session.member)
        except InvalidValue as exc:
            return back(nl, f"{str(exc).capitalize()}.")
        return back(nl, f"Added to {nl.name}." if added else "That's on it already.")

    @router.post("/lists/{list_id:int}/items/{item_id:int}/tick")
    async def tick_item(request: Request, list_id: int, item_id: int) -> Response:
        session, form = await kit.checked(request)
        nl = mine(session.member, list_id)
        item = item_of(nl, item_id) if nl else None
        if item is None:
            return kit.redirect("/lists", "That item isn't on a list you can see.")
        done = form.get("done") == "1"
        lists().tick(item, done, session.member)
        if not done or nl is None:
            return back(nl)
        undo = Undo(f"/lists/{nl.id}/items/{item.id}/back", {})
        return kit.redirect(f"/lists?open={nl.id}#list-{nl.id}", f"Ticked {item.name}.", undo)

    @router.post("/lists/{list_id:int}/items/{item_id:int}/remove")
    async def remove_item(request: Request, list_id: int, item_id: int) -> Response:
        session, _ = await kit.checked(request)
        nl = mine(session.member, list_id)
        item = item_of(nl, item_id) if nl else None
        if item is None:
            return kit.redirect("/lists", "That item isn't on a list you can see.")
        lists().remove(item)
        return back(nl, f"Took {item.name} off.")

    @router.post("/lists/{list_id:int}/items/{item_id:int}/store")
    async def set_store(request: Request, list_id: int, item_id: int) -> Response:
        """Where a thing to buy usually comes from (L2a)."""
        session, form = await kit.checked(request)
        nl = mine(session.member, list_id)
        item = item_of(nl, item_id) if nl else None
        buying = app.services.maybe(keys.buying)
        if item is None or buying is None:
            return kit.redirect("/lists", "That item isn't on a list you can see.")
        store = " ".join(str(form.get("store", "")).split())[:40]
        if store:
            buying.remember(item.name, store=store)
            return back(nl, f"{item.name}: usually from {store}.")
        buying.forget_store(item.name)
        return back(nl, f"Forgot where {item.name} comes from.")

    @router.post("/lists/{list_id:int}/items/{item_id:int}/someday")
    async def set_someday(request: Request, list_id: int, item_id: int) -> Response:
        """F36b: a thing to buy for someday (research included), or an ordinary one again."""
        session, form = await kit.checked(request)
        nl = mine(session.member, list_id)
        item = item_of(nl, item_id) if nl else None
        if item is None or nl is None or not nl.purpose:
            return kit.redirect("/lists", "That item isn't on a list you can see.")
        on = form.get("on") == "1"
        lists().set_someday(item, on)
        return back(nl, f"{item.name}: for someday." if on else f"{item.name}: to buy as usual.")

    @router.post("/lists/{list_id:int}/clear")
    async def clear_ticked(request: Request, list_id: int) -> Response:
        session, _ = await kit.checked(request)
        nl = mine(session.member, list_id)
        if nl is None:
            return kit.redirect("/lists", "That list isn't one you can see.")
        cleared = lists().clear_ticked(nl)
        return back(nl, f"Cleared {cleared} ticked from {nl.name}.")

    @router.post("/lists/{list_id:int}/delete")
    async def delete_list(request: Request, list_id: int) -> Response:
        session, _ = await kit.checked(request)
        nl = mine(session.member, list_id)
        if nl is None:
            return kit.redirect("/lists", "That list isn't one you can see.")
        lists().delete(nl)
        return kit.redirect("/lists", f"Deleted the list {nl.name}.")

    return router


def _whose(lists: Lists, nl: NamedList) -> dict[int, str]:
    """F36b: someday item id -> "Someday (Erin's)", for the page."""
    return {
        item_id: f"Someday ({lists.name_of(who)}'s)" if lists.name_of(who) else "Someday"
        for item_id, who in lists.someday(nl).items()
    }


def _why(item: Any, member: Member, names: dict[int, str]) -> str:
    """WS4: why a grocery is there: what put it there ("for Lasagna", "running low"), or who
    asked for it when it wasn't them."""
    if item.reason:
        return item.reason
    if item.added_by is not None and item.added_by != member.id and item.added_by in names:
        return f"added by {names[item.added_by]}"
    return ""


def _by_store(app: Any, items: list[Any]) -> list[tuple[str, list[Any]]]:
    """WS4: groceries by where they usually come from; those with no home last, as
    "Anywhere". One group without a heading when nothing has a home yet."""
    buying = app.services.maybe(keys.buying)
    homes = {i.id: (buying.store_of(i.name) if buying else None) for i in items}
    if not any(homes.values()):
        return [("", items)]
    stores = sorted({h for h in homes.values() if h}, key=str.lower)
    groups = [(s, [i for i in items if homes[i.id] == s]) for s in stores]
    rest = [i for i in items if not homes[i.id]]
    return groups + ([("Anywhere", rest)] if rest else [])
