"""The lists on the wall and what's done to them: a List view, Things to cook, a dish, and which
lists the strip shows (WL5b, WL9b, F59e, F69a)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Member
from themi.accounts.at_home import at_home
from themi_home import keys
from themi_home.wall_desk import Desk, refreshed
from themi_home.wall_lists import GROCERIES, OfferedList, WallLists
from themi_home.wall_taps import TAP, WHERE
from themi_home.wall_view import COOKING, WallSettings
from themi_home.wall_views import dish_view, dishes_view, list_view, recipe_named

OP_WORDS = {"tomorrow": "tomorrow", "nextweek": "next week", "family": "a family to-do"}


def chosen_words(o: OfferedList, skip_empty: bool) -> str:
    """F69a: a list's line under its name when choosing: "6 items", "Empty", and why it
    isn't on the wall when it isn't."""
    ideas = o.named is not None and bool(COOKING.search(o.name))
    noun = "idea" if ideas else "item"
    words = f"{o.count} {noun}{'' if o.count == 1 else 's'}" if o.count else "Empty"
    if not o.shown:
        return f"{words} · not on the wall"
    if not o.count and skip_empty and o.key != GROCERIES:
        return f"{words} · hidden until something goes on it"
    return words


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()
    kit, services = desk.kit, desk.services

    def list_sheet(request: Request, which: str, opened: int = 0, said: str = "") -> Response:
        found = list_view(desk.views(), which, opened, said)
        if found is None:
            return HTMLResponse("")
        response = desk.sheet(request, "_view_list.html", view=found)
        if said:
            response.headers["HX-Trigger"] = "wall-refresh"
        return response

    @router.get("/wall/view/list/{which:path}", response_class=HTMLResponse)
    def list_page(request: Request, which: str, open: int = 0) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        return list_sheet(request, which, open)

    @router.post("/wall/view/list/{which:path}", response_class=HTMLResponse)
    async def list_change(request: Request, which: str) -> Response:
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        found = list_view(desk.views(), which)
        if found is None:
            return HTMLResponse("")
        op, text = form.get("op", ""), form.get("text", "").strip()[:200]
        people = {m.id: m for m in desk.view().people()}
        row = next((r for r in found.rows if str(r.id) == form.get("id")), None)
        whose = which.removeprefix("todo/")
        owner = people.get(int(whose)) if whose.isdigit() else None
        by = owner or next(iter(people.values()), None)
        if by is None:
            return HTMLResponse("")
        payload: dict[str, Any] = {"op": op, "by": by.id}
        if found.named:  # F59e (idea #254): a household list: tick, put back, add
            list_id = int(which.removeprefix("list/"))
            back = next((r for r in found.ticked if str(r.id) == form.get("id")), None)
            if op == "add" and text:
                payload.update(op="list_add", list=list_id, text=text)
                summary = f"Add {text} to {found.title} {WHERE}"
            elif op == "tick" and row is not None:
                said = await stage_list_tick(by, list_id, found.title, row.id, row.title, True)
                return list_sheet(request, which, said=said)
            elif op == "untick" and back is not None:
                said = await stage_list_tick(by, list_id, found.title, back.id, back.title, False)
                return list_sheet(request, which, said=said)
            else:
                return list_sheet(request, which)
            outcome = await services.autonomy.stage(TAP, by, summary, payload, TAP, requested=True)
            return list_sheet(request, which, said=outcome.message)
        if op == "add" and text:
            if found.groceries:  # the grocery list's own way in, through its own category
                outcome = await stage_groceries(by, [text])
                return list_sheet(request, which, said=outcome)
            payload.update(text=text, owner=owner.id if owner else None)
            summary = f"Add {text} to {found.title} {WHERE}"
        elif row is None:
            return list_sheet(request, which)
        elif op == "bought" and found.groceries:
            return list_sheet(request, which, said=await stage_bought(by, row.title))
        elif op in ("tomorrow", "nextweek", "family") and not found.groceries:
            payload["task"] = row.id
            summary = f"{row.title}: {at_home(services.store, OP_WORDS[op])} {WHERE}"
        elif op == "give" and form.get("to", "").isdigit() and int(form["to"]) in people:
            payload.update(task=row.id, to=int(form["to"]))
            summary = f"Give {row.title} to {people[int(form['to'])].name} {WHERE}"
        elif op == "words" and text and not found.groceries:
            payload.update(task=row.id, text=text)
            summary = f"Reword {row.title} as {text} {WHERE}"
        else:
            return list_sheet(request, which, row.id)
        outcome = await services.autonomy.stage(TAP, by, summary, payload, TAP, requested=True)
        return list_sheet(request, which, said=outcome.message)

    async def stage_list_tick(
        by: Member, list_id: int, title: str, item_id: int, name: str, done: bool
    ) -> str:
        """F59e, F69b: a household list's item ticked off (or put back), from its List view
        or its card on the wall."""
        payload = {"op": "list_tick" if done else "list_untick", "by": by.id, "list": list_id,
                   "item": item_id}  # fmt: skip
        summary = (
            f"{name} ticked off {title} {WHERE}" if done else f"{name} back on {title} {WHERE}"
        )
        outcome = await services.autonomy.stage(TAP, by, summary, payload, TAP, requested=True)
        return outcome.message

    async def stage_bought(by: Member, title: str) -> str:
        """WL5b, F69b: a grocery bought, from the List view or its card on the wall."""
        payload = {"op": "bought", "by": by.id, "text": title.lower()}
        outcome = await services.autonomy.stage(
            TAP, by, f"{title} bought, {WHERE}", payload, TAP, requested=True
        )
        return outcome.message

    @router.post("/wall/smalls/tap", response_class=HTMLResponse)
    async def small_tap(request: Request) -> Response:
        """F69b: an item ticked off (or put back) on its list's card at the foot of the wall.
        Answers with the strip, already changed."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        view = desk.view()
        people = view.people()
        small = next((s for s in view.smalls() if s.key == form.get("list")), None)
        row = next((r for r in small.rows if str(r.id) == form.get("id")), None) if small else None
        op = form.get("op", "")
        if small is not None and row is not None and row.tappable and people:
            by = people[0]
            if small.key == GROCERIES and op == "tick" and not row.done:
                await stage_bought(by, row.name)
            elif (
                small.opens == "list" and op in ("tick", "untick") and row.done == (op == "untick")
            ):
                list_id = int(small.key.removeprefix("list:"))
                await stage_list_tick(by, list_id, small.name, row.id, row.name, op == "tick")
            view = desk.view()
        return kit.page(request, "wall/_smalls.html", screen=view.screen())

    async def stage_groceries(by: Member, names: list[str]) -> str:
        from themi_home.groceries import CATEGORY, EXECUTOR, list_summary

        outcome = await services.autonomy.stage(
            CATEGORY, by, list_summary(names), {"items": names}, EXECUTOR, requested=True
        )
        return outcome.message

    def dishes(
        request: Request,
        item_id: int = 0,
        said: str = "",
        undo: dict[str, str] | None = None,
        cook: Member | None = None,
    ) -> HTMLResponse:
        """WL9b: Things to cook, with `item_id` unfolded (its ingredients, Start cooking).
        F64g: `undo`, the change just made, offered back for a few seconds.
        AP6: `cook`, who just started, whose cook screen can open on this frame."""
        found = dishes_view(desk.views(), item_id, said)
        if found is None:
            return HTMLResponse("")
        settings = services.store.household(WallSettings)
        here = cook if settings.my_themi and desk.frame(request) is not None else None
        return desk.sheet(request, "_view_dishes.html", view=found, undo=undo, cook=here)

    @router.post("/wall/view/dishes", response_class=HTMLResponse)
    async def dishes_change(request: Request) -> Response:
        """F64g (idea #271): Things to cook edited on the wall: add a dish, rename one, Made
        it (ticked off, as cooking it does), Remove (off without being made), and Undo."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        found = dishes_view(desk.views())
        people = desk.view().people()
        if found is None or not people:
            return HTMLResponse("")
        op, text = form.get("op", ""), " ".join(form.get("text", "").split())[:200]
        named = dict(found.dishes)
        item = int(form["id"]) if form.get("id", "").isdigit() else 0
        payload: dict[str, Any] = {"by": people[0].id, "list": found.list_id}
        undo: dict[str, str] | None = None
        opened = 0
        if op in ("add", "undo_remove") and text:
            payload.update(op="list_add", text=text)
            summary = f"Add {text} to {found.title} {WHERE}"
        elif op == "rename" and item in named and text and text != named[item]:
            payload.update(op="list_rename", item=item, text=text)
            summary = f"Rename {named[item]} as {text} {WHERE}"
            opened = item
        elif op == "made" and item in named:
            payload.update(op="list_tick", item=item)
            summary = f"{named[item]} made, ticked off {found.title} {WHERE}"
            undo = {"op": "undo_made", "id": str(item), "label": f"{named[item]} ticked off."}
        elif op == "remove" and item in named:
            payload.update(op="list_remove", item=item)
            summary = f"Take {named[item]} off {found.title} {WHERE}"
            undo = {"op": "undo_remove", "text": named[item], "label": f"{named[item]} taken off."}
        elif op == "undo_made" and item:
            payload.update(op="list_untick", item=item)
            summary = f"Put a dish back on {found.title} {WHERE}"
        else:
            return dishes(request, item if item in named else 0)
        outcome = await services.autonomy.stage(
            TAP, people[0], summary, payload, TAP, requested=True
        )
        if outcome.action.status != "done":
            undo = None
        return dishes(request, opened, outcome.message, undo)

    def lists_sheet(request: Request) -> HTMLResponse:
        view = desk.view()
        people = view.people()
        skip = services.store.household(WallSettings).skip_empty_lists
        lists = WallLists(services)
        offered = lists.offered(people)
        rows = [
            {
                "key": o.key,
                "name": o.name,
                "sub": chosen_words(o, skip),
                "shown": o.shown,
                "pinned": o.pinned,
            }
            for o in offered
        ]
        return desk.sheet(
            request,
            "_view_lists.html",
            rows=rows,
            skip=skip,
            on_wall=len(lists.shown(people, skip_empty=skip)),
            tone=view.together_tone(),
        )

    @router.get("/wall/view/lists", response_class=HTMLResponse)
    def lists_page(request: Request) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        return lists_sheet(request)

    @router.post("/wall/view/lists", response_class=HTMLResponse)
    async def lists_change(request: Request) -> Response:
        """F69a: a list on or off the strip, pinned or not, up or down; or Skip empty lists.
        Like the week's calendar chips (F55f), a choice about the wall, made from it; the
        household's first member is recorded as who."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        op = form.get("op", "")
        if op == "skip":
            from themi.accounts import SYSTEM

            skip = services.store.household(WallSettings).skip_empty_lists
            services.store.save_household(SYSTEM, WallSettings, skip_empty_lists=not skip)
        else:
            people = desk.view().people()
            by = people[0] if people else None
            WallLists(services).change(people, form.get("key", ""), op, by)
        return refreshed(lists_sheet(request))

    @router.get("/wall/view/dishes", response_class=HTMLResponse)
    def dishes_page(request: Request) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        return dishes(request)

    @router.get("/wall/view/dish/{item_id:int}", response_class=HTMLResponse)
    def dish_page(request: Request, item_id: int) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        return dishes(request, item_id)

    @router.post("/wall/view/dish/{item_id:int}/add", response_class=HTMLResponse)
    async def dish_add(request: Request, item_id: int) -> Response:
        """Add the rest to Groceries: the ingredients not ticked as in the house, and not
        already on the list, once each, through the grocery list's own category."""
        if await desk.posted(request) is None:
            return desk.gone()
        found = dish_view(desk.views(), item_id)
        if found is None:
            return HTMLResponse("")
        have = set((await request.form()).getlist("have"))
        groceries = services.maybe(keys.groceries)
        rest = [
            name
            for name in found.ingredients
            if name not in have and (groceries is None or not groceries.is_needed(name))
        ]
        people = desk.view().people()
        said = "Everything's in the house or on the list already."
        if rest and people:
            said = await stage_groceries(people[0], rest)
        return dishes(request, item_id, said)

    @router.post("/wall/view/dish/{item_id:int}/cook", response_class=HTMLResponse)
    async def dish_cook(request: Request, item_id: int) -> Response:
        """Start cooking: a cooking session for whoever's cooking. Its cook screen opens on
        their phone, or here once they say so there (AP6)."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        found = dish_view(desk.views(), item_id)
        cooking = services.maybe(keys.cooking)
        people = {m.id: m for m in desk.view().people()}
        cook = people.get(int(form.get("by", "0") or 0))
        recipe = recipe_named(desk.views(), found.name) if found else None
        if found is None or cooking is None or cook is None or recipe is None:
            return HTMLResponse("")
        from themi_home.cooking import TooMany

        try:
            await cooking.start(cook, recipe)
        except TooMany as many:  # F64e: three on the go already
            said = (f"{cook.name} has {len(many.going)} recipes on the go already "
                    f"({cooking.going_text(many.going)}). Stop one first.")  # fmt: skip
            return dishes(request, item_id, said)
        said = f"Started {recipe.name}. The cook screen is on {cook.name}'s phone."
        return dishes(request, item_id, said, cook=cook)

    return router
