"""What's to do on the wall: ticks, the Person and Together views (WL5a, WL9d), and a task held
and dropped somewhere else (F64i, F65j, F70f)."""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi import clock
from themi.accounts import Member
from themi.accounts.at_home import at_home
from themi_home import keys
from themi_home.wall_desk import Desk, refreshed
from themi_home.wall_taps import TAP, WHERE
from themi_home.wall_view import WallView, is_for_both
from themi_home.wall_views import WallViews

# The Undos of a task taken off a page: no longer on it
MAKE_SHARED = "make it a family to-do"
UNDOS = ("undo_delete", "undo_skip", "undo_moved")


def _day(value: str) -> date:
    """A day from a view's address; today's date for nonsense (the view then shows nothing
    it shouldn't, since each looks the day up itself)."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        return clock.now().date()


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()
    kit, services = desk.kit, desk.services

    @router.post("/wall/tap", response_class=HTMLResponse)
    async def tap(request: Request) -> Response:
        """WL4: tick or untick something showing on the wall. A Together item asks who did
        it first. Answers with the columns, already changed; a tap in a Person view (WL5a,
        `view=person/<id>`, with its unfolded routine as `open`) or the Together view (WL9d,
        `view=together`) answers with that view and has the columns refresh."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        view = desk.view()
        key = form.get("key", "")
        if form.get("part") == "night":  # F96: a last call step, on the night screen
            call = next((c for c in view.last_call() if c.item.key == key), None)
            if call is not None:
                await desk.tick(call.member, key, call.item)
            response = desk.draw(request, "night")
            response.headers["HX-Trigger"] = "wall-refresh"
            return response
        whose = form.get("view", "").removeprefix("person/")
        if whose.isdigit():
            item = WallViews(view).find(int(whose), key)
            by = next((m for m in view.people() if m.id == int(whose)), None)
            if item is not None and item.tappable and by is not None:
                await desk.tick(by, key, item)
            opened = form.get("open", "")
            response = person_view(
                request,
                view,
                int(whose),
                int(opened) if opened.isdigit() else 0,
                short=bool(form.get("short")),
            )
            response.headers["HX-Trigger"] = "wall-refresh"
            return response
        if whose == "together":
            return await together_tap(request, view, form)
        found = view.find(key) if not form.get("cancel") else None
        if found is None or not found[1].tappable:
            return columns(request, view)
        column, item = found
        people = {m.id: m for m in view.people()}
        if column.part:  # AR7: a module's column (KS2: a child's); it says who's ticking
            for part in services.wall_parts:
                if part.name == column.part and part.tapped and column.member_id is not None:
                    by = part.tapped(column.member_id, key)
                    if by is not None:
                        await desk.tick(by, key, item)
            return columns(request, view)
        if column.member_id is not None:
            by = people.get(column.member_id)
        elif item.done:  # unticking a shared one: whoever ticked it doesn't matter
            by = next(iter(people.values()), None)
        else:
            raw = form.get("by", "")
            by = people.get(int(raw)) if raw.isdigit() else None
            if by is None:
                return columns(request, view, ask=key)
        if by is not None:
            await desk.tick(by, key, item)
        return columns(request, view)

    @router.post("/wall/up-for", response_class=HTMLResponse)
    async def up_for(request: Request) -> Response:
        """BO10: a button on "Up for something?" in a resting person's column (`member`).
        `op`: "show" (Show me one, Another), "other" (Something else), "not_now", "tick" (the
        ring: the one on the card, ticked as any tap is) or "undo" (unticked). Answers with
        the columns, or on the phone's short page (`part=person`) with that page."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        view = desk.view()
        raw = form.get("member", "")
        member = next((m for m in view.people() if str(m.id) == raw), None)
        burnout = services.maybe(keys.burnout)
        if member is not None and burnout is not None:
            offers, op = burnout.offers, form.get("op", "")
            if op in ("show", "other"):
                offers.show(member)
            elif op == "not_now":
                offers.not_now(member)
            elif op in ("tick", "undo") and (offer := view.offer(member)) is not None:
                item = offer.item
                shown = form.get("key", "")  # F114a: what the page that was tapped has on it
                if item is not None and shown in ("", item.key) and offer.done == (op == "undo"):
                    await desk.tick(member, item.key, item)
        view = desk.view()
        if form.get("part") == "person" and member is not None:
            response = person_view(request, view, member.id, short=True)
            response.headers["HX-Trigger"] = "wall-refresh"
            return response
        return columns(request, view)

    async def together_tap(request: Request, view: WallView, form: dict[str, str]) -> Response:
        """WL9d: a tap on the Together page. An open one asks who did it (as the column does);
        a done one is unticked."""
        key = form.get("key", "")
        item = WallViews(view).find_together(key) if not form.get("cancel") else None
        people = {m.id: m for m in view.people()}
        asking = ""
        if item is not None and item.tappable:
            raw = form.get("by", "")
            by = (
                next(iter(people.values()), None)
                if item.done
                else people.get(int(raw))
                if raw.isdigit()
                else None
            )
            if by is None and not item.done:
                asking = key
            elif by is not None:
                await desk.tick(by, key, item)
        response = together_page(request, view, asking)
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    def together_page(
        request: Request, view: WallView, asking: str = "", **shown: Any
    ) -> HTMLResponse:
        found = WallViews(view).together(asking)
        cards = [c for c in view.cards({}) if c.on_phone]  # F97
        return desk.sheet(request, "_view_together.html", view=found, cards=cards, **shown)

    async def take_off(by: Member, task: Any, op: str) -> tuple[Any, dict[str, str] | None] | None:
        """F64i, F65j, F70f: a held task dropped on Delete ("delete", "stop": cancelled, its
        record kept) or a repeating one's "Just this time" ("skip"), staged as a tap, with its
        Undo once done. None for any other op. A repeating chore's plain "delete" is asked
        first by the caller."""
        payload: dict[str, Any] = {"by": by.id, "task": task.id}
        if op in ("delete", "stop"):
            payload["op"] = "cancel"
            summary = f"Delete {task.title} {WHERE}"
            undo = {"op": "undo_delete", "task": str(task.id), "label": f"{task.title} deleted."}
        elif op == "skip" and task.repeats:  # "N times a week" has no rounds: tomorrow, then
            payload["op"] = "skip" if task.repeat is not None else "tomorrow"
            summary = f"Skip {task.title} this time {WHERE}"
            due = task.due_on.isoformat() if task.due_on else ""
            undo = {"op": "undo_skip", "task": str(task.id), "due": due,
                    "label": f"{task.title} skipped this time."}  # fmt: skip
        else:
            return None
        outcome = await services.autonomy.stage(TAP, by, summary, payload, TAP,
                                                        requested=True)  # fmt: skip
        return outcome, (undo if outcome.action.status == "done" else None)

    async def put_back(by: Member, task: Any, op: str, form: dict[str, str]) -> Any:
        """The Undo of `take_off`: "undo_delete" restores it, "undo_skip" puts the round back
        on its day, "undo_moved" (F103e) takes it off the routine it went to."""
        payload: dict[str, Any] = {"by": by.id, "op": "restore", "task": task.id}
        if op == "undo_moved":
            payload["op"] = "unmove"
        if op == "undo_skip":
            payload.update(op="unskip", due=form.get("due", ""))
        return await services.autonomy.stage(
            TAP, by, f"Undo for {task.title} {WHERE}", payload, TAP, requested=True
        )

    @router.post("/wall/view/together/move", response_class=HTMLResponse)
    async def together_move(request: Request) -> Response:
        """F65j (bug #275): F64i's press and hold on the Together page: dropped in its card
        (the family's order), on a person (theirs now, not shared), or on Delete (cancelled,
        its record kept; a repeating chore asks first), with Undo."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        view = desk.view()
        people = {m.id: m for m in view.people()}
        if not people:
            return HTMLResponse("")
        found = WallViews(view).together()
        board = services.get(keys.taskboard)
        op, raw = form.get("op", ""), form.get("task", "")
        cards = {"either": found.either, "family": found.family}
        here = {
            name: [int(i.key[5:]) for i in sec.items if i.key.startswith("task-") and not i.done]
            for name, sec in cards.items()
        }
        task_id = int(raw) if raw.isdigit() else 0
        card = next((name for name, ids in here.items() if task_id in ids), None)
        if op in ("edit", "undo_edit") and card is not None:  # F65k
            task = board.get(task_id)
            by = people.get(task.assignee or 0) or next(iter(people.values()))
            outcome, undo = await save_edit(view, by, form, task_id)
            response = together_page(request, view, said=outcome.message, undo=undo)
            response.headers["HX-Trigger"] = "wall-refresh"
            return response
        if op in UNDOS and task_id:
            task = board.get(task_id)
            if task is None or not is_for_both(task):
                return together_page(request, view)
            by = people.get(task.assignee or 0) or next(iter(people.values()))
            outcome = await put_back(by, task, op, form)
            return refreshed(together_page(request, view, said=outcome.message))
        if card is None:
            return together_page(request, view)
        task = board.get(task_id)
        by = people.get(task.assignee or 0) or next(iter(people.values()))
        if op == "move":
            ids = [i for i in here[card] if i != task_id]
            before = form.get("before", "")
            at = ids.index(int(before)) if before.isdigit() and int(before) in ids else len(ids)
            ids.insert(at, task_id)
            view.set_family_order(ids)
            return refreshed(together_page(request, view))
        to = form.get("to", "")
        undo: dict[str, str] | None = None
        if op == "give" and to.isdigit() and int(to) in people:
            payload = {"by": by.id, "task": task_id, "op": "give", "to": int(to)}
            summary = f"Give {task.title} to {people[int(to)].name} {WHERE}"
            outcome = await services.autonomy.stage(TAP, by, summary, payload, TAP,
                                                            requested=True)  # fmt: skip
        elif op == "delete" and task.repeats:
            return together_page(request, view, asking_task=task_id, asking_title=task.title)
        elif (taken := await take_off(by, task, op)) is not None:
            outcome, undo = taken
        else:
            return together_page(request, view)
        response = together_page(request, view, said=outcome.message, undo=undo)
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    def columns(request: Request, view: WallView, ask: str = "", **shown: Any) -> HTMLResponse:
        """The home screen's columns; `shown` (F70f): `said`, `undo`, `asking_task` and
        `asking_title` for the bar under them."""
        return kit.page(request, "wall/_columns.html", screen=view.screen(ask), **shown)

    def column_places(view: WallView) -> dict[tuple[str, str], list[int]]:
        """F70f: where each open task is on the home screen's columns: (member id or "family",
        "chores" or "todos") -> its task ids, in their order."""
        out: dict[tuple[str, str], list[int]] = {}
        for c in view.columns():
            to = str(c.member_id) if c.member_id else "family"
            for sec in c.sections:
                if sec.kind:
                    out[(to, sec.kind)] = [
                        int(i.key[5:]) for i in sec.items
                        if i.key.startswith("task-") and i.tappable and not i.done
                    ]  # fmt: skip
        return out

    @router.post("/wall/columns/move", response_class=HTMLResponse)
    async def columns_move(request: Request) -> Response:
        """F70f (Michael, 1 Dec: "dragging items between lists and reordering on the main
        page, just like how the drilled in pages have it"): F64i's press and hold on the home
        screen's columns. `to` is a member id or "family", `before` the task it lands before
        ("" for the end), in the section of its kind. In its own column it's put in order; in
        another person's it's given to them (told, as from chat) at that place; in Together
        it's the family's at that place, and from Together to a person it's theirs alone.
        `op` "delete", "stop", "skip" and their Undos are the drilled-in pages'."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        view = desk.view()
        people = {m.id: m for m in view.people()}
        if not people:
            return HTMLResponse("")
        board = services.get(keys.taskboard)
        op, raw = form.get("op", "move") or "move", form.get("task", "")
        task_id = int(raw) if raw.isdigit() else 0
        first = next(iter(people.values()))
        if op in UNDOS and task_id:
            task = board.get(task_id)
            if task is None:
                return columns(request, view)
            outcome = await put_back(people.get(task.assignee or 0) or first, task, op, form)
            return columns(request, desk.view(), said=outcome.message)
        places = column_places(view)
        source = next((where for where, ids in places.items() if task_id in ids), None)
        if source is None:
            return columns(request, view)
        task = board.get(task_id)
        here, kind = source
        by = people[int(here)] if here != "family" else people.get(task.assignee or 0) or first
        if op in ("delete", "stop", "skip"):
            if op == "delete" and task.repeats:  # which kind of delete, asked first
                return columns(request, view, asking_task=task_id, asking_title=task.title)
            taken = await take_off(by, task, op)
            if taken is None:
                return columns(request, view)
            outcome, undo = taken
            return columns(request, desk.view(), said=outcome.message, undo=undo)
        to = form.get("to", "")
        if op != "move" or not (to == "family" or (to.isdigit() and int(to) in people)):
            return columns(request, view)
        ids = [i for i in places.get((to, kind), []) if i != task_id]
        before = form.get("before", "")
        ids.insert(ids.index(int(before)) if before.isdigit() and int(before) in ids else len(ids),
                   task_id)  # fmt: skip
        said = ""
        if to != here:
            if to == "family":
                payload: dict[str, Any] = {"by": by.id, "task": task_id, "op": "family"}
                summary = f"{task.title}: {at_home(services.store, MAKE_SHARED)} {WHERE}"
            else:
                payload = {"by": by.id, "task": task_id, "op": "give", "to": int(to)}
                summary = f"Give {task.title} to {people[int(to)].name} {WHERE}"
            outcome = await services.autonomy.stage(TAP, by, summary, payload, TAP,
                                                            requested=True)  # fmt: skip
            said = outcome.message
            if outcome.action.status != "done":  # waiting on someone: nothing moved yet
                return columns(request, desk.view(), said=said)
        if to == "family":
            view.set_family_order(ids)
        else:
            view.set_order(people[int(to)], ids)
        return columns(request, desk.view(), said=said)

    def editing(view: WallView, task_id: int) -> dict[str, Any] | None:
        """F65k (idea #276): a task unfolded on a page to change its words and its day: what
        the editor shows, with its day chips."""
        board = services.get(keys.taskboard)
        try:
            task = board.get(task_id)
        except Exception:
            return None
        if task.status not in ("open", "snoozed"):
            return None
        today = view.household_day()
        saturday = today + timedelta(days=(5 - today.weekday()) % 7 or 7)
        monday = today + timedelta(days=7 - today.weekday())
        tomorrow = today + timedelta(days=1)
        chips = [("Today", today.isoformat()), ("Tomorrow", tomorrow.isoformat()),
                 ("The weekend", saturday.isoformat()), ("Next week", monday.isoformat()),
                 ("No date", "none")]  # fmt: skip
        return {
            "key": f"task-{task.id}",
            "id": task.id,
            "title": task.title,
            "due": task.due_on.isoformat() if task.due_on else "none",
            "time": task.due_time.strftime("%H:%M") if task.due_time else "",
            "repeats": task.repeats,
            "chips": chips,
        }

    async def save_edit(view: WallView, by: Member, form: dict[str, str], task_id: int) -> Any:
        """F65k: the editor's Save, staged as the wall's taps are; its Undo puts back what
        was there."""
        board = services.get(keys.taskboard)
        task = board.get(task_id)
        before = {
            "op": "undo_edit", "task": str(task_id), "title": task.title,
            "due": task.due_on.isoformat() if task.due_on else "none",
            "time": task.due_time.strftime("%H:%M") if task.due_time else "none",
        }  # fmt: skip
        is_undo = form.get("op") == "undo_edit"
        title = " ".join(form.get("title", "").split())[:200]
        due = form.get("pick", "") or form.get("due", "")  # "Pick a day" wins
        if due and due != "none":
            try:
                date.fromisoformat(due)
            except ValueError:
                due = ""
        at = form.get("time", "").strip()
        if at and at != "none":
            try:
                time.fromisoformat(at)
            except ValueError:
                at = ""
        if not at and task.due_time is not None:
            at = "none"  # the time box emptied
        payload = {"by": by.id, "op": "edit", "task": task_id, "text": title, "due": due,
                   "time": at}  # fmt: skip
        outcome = await services.autonomy.stage(
            TAP, by, f"Change {task.title} {WHERE}", payload, TAP, requested=True
        )
        undo = None
        if outcome.action.status == "done" and not is_undo:
            undo = before | {"label": f"{title or task.title} saved."}
        return outcome, undo

    def person_view(
        request: Request,
        view: WallView,
        member_id: int,
        opened: int = 0,
        *,
        short: bool = False,
        **shown: Any,
    ) -> HTMLResponse:
        views = WallViews(view)
        found = views.short_person(member_id) if short else views.person(member_id, opened)
        if found is None:
            return HTMLResponse("")
        others = [  # F64i: where a held item can go
            (m.id, m.name, view.tone_of(m)) for m in view.people() if m.id != member_id
        ]
        return desk.sheet(request, "_view_person.html", person=found, others=others,
                     family_tone=view.together_tone(), **shown)  # fmt: skip

    @router.post("/wall/view/person/{member_id:int}/move", response_class=HTMLResponse)
    async def person_move(request: Request, member_id: int) -> Response:
        """F64i (idea #274): a chore or to-do held and dropped on their page: somewhere else
        in its card (their own order), on another person or Family (given to them), or on
        Delete (cancelled, its record kept; a repeating chore asks first). Undo for a few
        seconds after a delete."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        view = desk.view()
        people = {m.id: m for m in view.people()}
        member = people.get(member_id)
        found = WallViews(view).person(member_id) if member else None
        if member is None or found is None:
            return HTMLResponse("")
        board = services.get(keys.taskboard)
        op, raw = form.get("op", ""), form.get("task", "")
        cards = {k: sec for k, sec in (("chores", found.chores), ("todos", found.todos)) if sec}
        here = {
            name: [int(i.key[5:]) for i in sec.items if i.key.startswith("task-") and not i.done]
            for name, sec in cards.items()
        }
        task_id = int(raw) if raw.isdigit() else 0
        card = next((name for name, ids in here.items() if task_id in ids), None)
        if op in ("edit", "undo_edit") and task_id in [i for ids in here.values() for i in ids]:
            outcome, undo = await save_edit(view, member, form, task_id)  # F65k
            return refreshed(person_view(request, view, member_id, said=outcome.message, undo=undo))
        if op in UNDOS and task_id:  # its Undo: no longer on the page
            task = board.get(task_id)
            if task is None or task.assignee != member_id:
                return person_view(request, view, member_id)
            outcome = await put_back(member, task, op, form)
            return refreshed(person_view(request, view, member_id, said=outcome.message))
        if card is None:
            return person_view(request, view, member_id)
        task = board.get(task_id)
        if op == "move":
            ids = [i for i in here[card] if i != task_id]
            before = form.get("before", "")
            at = ids.index(int(before)) if before.isdigit() and int(before) in ids else len(ids)
            ids.insert(at, task_id)
            view.set_order(member, ids)
            return refreshed(person_view(request, view, member_id))
        payload: dict[str, Any] = {"by": member_id, "task": task_id}
        undo: dict[str, str] | None = None
        to = form.get("to", "")
        if op == "give" and to.isdigit() and int(to) in people and int(to) != member_id:
            payload.update(op="give", to=int(to))
            summary = f"Give {task.title} to {people[int(to)].name} {WHERE}"
        elif op == "give" and to == "family":
            payload["op"] = "family"
            summary = f"{task.title}: {at_home(services.store, MAKE_SHARED)} {WHERE}"
            view.to_family_end(task_id)  # F65j: at the end of the family's order
        elif op == "delete" and task.repeats:  # a chore: which kind of delete, asked in place
            return person_view(request, view, member_id, asking=task_id, asking_title=task.title)
        elif (taken := await take_off(member, task, op)) is not None:
            outcome, undo = taken
            return refreshed(person_view(request, view, member_id, said=outcome.message, undo=undo))
        else:
            return person_view(request, view, member_id)
        outcome = await services.autonomy.stage(TAP, member, summary, payload, TAP, requested=True)
        return refreshed(person_view(request, view, member_id, said=outcome.message, undo=undo))

    @router.get("/wall/view/person/{member_id:int}", response_class=HTMLResponse)
    def person(
        request: Request, member_id: int, open: int = 0, edit: int = 0, short: int = 0
    ) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        view = desk.view()  # F65k: `edit`, a task unfolded to change
        return person_view(request, view, member_id, open, short=bool(short),
                           editing=editing(view, edit) if edit else None)  # fmt: skip

    @router.get("/wall/view/together", response_class=HTMLResponse)
    def together(request: Request, edit: int = 0) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        view = desk.view()
        return together_page(request, view, editing=editing(view, edit) if edit else None)

    return router
