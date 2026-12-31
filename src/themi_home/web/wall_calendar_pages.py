"""The wall's calendar, a day, an event and the weather."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi import clock
from themi_home.wall_calendars import WallCalendars
from themi_home.wall_desk import Desk
from themi_home.wall_moves import WallMoves, phrase
from themi_home.wall_views import calendar_view


def _day(value: str) -> date:
    """A day from a view's address; today's date for nonsense (the view then shows nothing
    it shouldn't, since each looks the day up itself)."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        return clock.now().date()


BACK = re.compile(r"/wall/view/person/(\d+)")  # MV3: a person's day, which a card opens from
# F104b: or a day, on the calendar screen or the Day view
BACK_DAY = re.compile(r"/wall/(?:calendar\?day=|view/day/)(\d{4}-\d{2}-\d{2})")


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()
    services = desk.services

    @router.get("/wall/view/event", response_class=HTMLResponse)
    async def event_view(
        request: Request, day: str = "", m: int = 0, c: str = "", e: str = ""
    ) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        found = await desk.views().event(_day(day), m, c, e, desk.member(request))
        if found is None:
            return HTMLResponse("")
        return desk.sheet(request, "_view_event.html", event=found, **back(request))

    def back(request: Request) -> dict[str, str]:
        """MV3: a card opened from a person's day goes back there, not to the wall: where
        (`back`) and the words on its button (`back_label`). F104b: from a day, to the day."""
        where = request.query_params.get("back", "")
        if on := BACK_DAY.fullmatch(where):
            try:
                day = date.fromisoformat(on[1])
            except ValueError:
                return {}
            return {"back": where, "back_label": f"Back to {day:%A}, {day:%B} {day.day}"}
        found = BACK.fullmatch(where)
        if found is None:
            return {}
        names = {m.id: m.name for m in desk.views().view.people()}
        name = names.get(int(found[1]))
        return {"back": where, "back_label": f"Back to {name}'s day"} if name else {}

    # ----- MV2: Move to another calendar ------------------------------------------------

    def named(request: Request) -> tuple[date, int, str, str]:
        """The event its view's address names (day, whose reading, calendar, event)."""
        query = request.query_params
        m = query.get("m", "")
        return (
            _day(query.get("day", "")),
            int(m) if m.isdigit() else 0,
            query.get("c", ""),
            query.get("e", ""),
        )

    @router.get("/wall/view/event/move", response_class=HTMLResponse)
    async def move_view(request: Request, to: str = "") -> Response:
        """Which calendar, or (with `to`, for a repeating event) which ones."""
        if desk.viewer(request) is None:
            return desk.gone()
        views = desk.views()
        found = await views.wall_event(*named(request))
        if found is None:
            return HTMLResponse("")
        member = desk.member(request)
        picker = await WallMoves(views).picker(found, member, to)
        if picker is None:  # it can't move now: the card says why
            card = views.event_view(found, member)
            return desk.sheet(request, "_view_event.html", event=card, **back(request))
        return desk.sheet(request, "_view_event_move.html", view=picker, **back(request))

    @router.post("/wall/view/event/move", response_class=HTMLResponse)
    async def move_event(request: Request) -> Response:
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        views = desk.views()
        found = await views.wall_event(*named(request))
        if found is None:
            return HTMLResponse("")
        member, frame = desk.member(request), desk.frame(request)
        by = member or services.store.get_member(found.member_id)
        where = (frame.name or "wall") if frame is not None and member is None else ""
        moves = WallMoves(views)
        moved, said, _ = await moves.move(
            found, form.get("to", ""), form.get("part", ""), by, where
        )
        now = await moves.find(moved.to_event, found.start.date()) if moved is not None else None
        card = views.event_view(now or found, member)
        if moved is not None:
            card = replace(card, moved=said, undo=moved.id)
            if now is None:  # on a calendar the wall doesn't show
                card = replace(card, can_move=False, why_not="")
        elif said:
            card = replace(card, moved=said)
        response = desk.sheet(request, "_view_event.html", event=card, **back(request))
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    @router.post("/wall/view/event/undo", response_class=HTMLResponse)
    async def undo_move(request: Request) -> Response:
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        views = desk.views()
        day, m, c, e = named(request)
        found = await views.wall_event(day, m, c, e)
        member, frame = desk.member(request), desk.frame(request)
        by = member or services.store.get_member(found.member_id if found else m)
        where = (frame.name or "wall") if frame is not None and member is None else ""
        moves = WallMoves(views)
        move_id = form.get("move", "")
        undone = await moves.undo(int(move_id), by, where) if move_id.isdigit() else None
        again = await moves.find(undone.from_event, day) if undone is not None else None
        if again is not None:
            card = replace(views.event_view(again, member),
                           moved=f"Back on {phrase(moves.calendar_name(again))}.")  # fmt: skip
        elif found is not None:
            said = "" if undone is not None else "That can't be undone now, so it stays here."
            card = replace(views.event_view(found, member), moved=said)
        else:
            return HTMLResponse("")
        response = desk.sheet(request, "_view_event.html", event=card, **back(request))
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    @router.post("/wall/view/event/send", response_class=HTMLResponse)
    async def send_event(request: Request) -> Response:
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        views = desk.views()
        query = request.query_params  # the event, as its view's address names it
        day = _day(query.get("day", ""))
        m = int(query["m"]) if query.get("m", "").isdigit() else 0
        found = await views.event(day, m, query.get("c", ""), query.get("e", ""))
        to = next(
            (p for p, _ in (found.send_to if found else ()) if str(p) == form.get("to")), None
        )
        if found is None or to is None:
            return HTMLResponse("")
        sent = await views.send_event(found, day, services.store.get_member(to))
        return desk.sheet(request, "_view_event.html", event=replace(found, sent=sent),
                          **back(request))  # fmt: skip

    @router.get("/wall/view/day/{day}", response_class=HTMLResponse)
    def day_view(request: Request, day: str) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        found = desk.views(request).day(_day(day))
        return desk.sheet(request, "_view_day.html", view=found) if found else HTMLResponse("")

    @router.get("/wall/calendar", response_class=HTMLResponse)
    async def calendar_screen(request: Request, day: str = "", month: str = "") -> Response:
        """F59f (idea #258): the calendar on its own screen: `day` (ISO, "" for today) a
        day at a time, or `month` ("2026-11") as a month. 404 outside what it goes to."""
        if desk.viewer(request) is None:
            return desk.gone()
        found = await calendar_view(desk.views(request), day=day, month=month)
        if found is None:
            return HTMLResponse("", status_code=404)
        return desk.sheet(request, "_view_calendar.html", view=found)

    @router.post("/wall/calendar/calendar", response_class=HTMLResponse)
    async def calendar_toggle(request: Request) -> Response:
        """F59f: a calendar's chip on the calendar screen, as in the week ahead (F55f)."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        day, month = form.get("day", ""), form.get("month", "")
        found = await calendar_view(desk.views(request), day=day, month=month)
        if found is None:
            return HTMLResponse("", status_code=404)
        if form.get("calendar", "") in {c.key for c in found.calendars}:
            WallCalendars(services.store.db).toggle(form["calendar"])
            found = await calendar_view(desk.views(request), day=day, month=month)
        response = desk.sheet(request, "_view_calendar.html", view=found)
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    @router.get("/wall/view/weather", response_class=HTMLResponse)
    def weather_view(request: Request) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        found = desk.views(request).weather()
        return desk.sheet(request, "_view_weather.html", view=found) if found else HTMLResponse("")

    return router
