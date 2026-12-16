"""The wall's calendar, a day, an event and the weather."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi import clock
from themi_home.wall_calendars import WallCalendars
from themi_home.wall_desk import Desk
from themi_home.wall_views import calendar_view


def _day(value: str) -> date:
    """A day from a view's address; today's date for nonsense (the view then shows nothing
    it shouldn't, since each looks the day up itself)."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        return clock.now().date()


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()
    services = desk.services

    @router.get("/wall/view/event", response_class=HTMLResponse)
    def event_view(
        request: Request, day: str = "", m: int = 0, c: str = "", e: str = ""
    ) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        found = desk.views().event(_day(day), m, c, e)
        return desk.sheet(request, "_view_event.html", event=found) if found else HTMLResponse("")

    @router.post("/wall/view/event/send", response_class=HTMLResponse)
    async def send_event(request: Request) -> Response:
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        views = desk.views()
        query = request.query_params  # the event, as its view's address names it
        day = _day(query.get("day", ""))
        m = int(query["m"]) if query.get("m", "").isdigit() else 0
        found = views.event(day, m, query.get("c", ""), query.get("e", ""))
        to = next(
            (p for p, _ in (found.send_to if found else ()) if str(p) == form.get("to")), None
        )
        if found is None or to is None:
            return HTMLResponse("")
        sent = await views.send_event(found, day, services.store.get_member(to))
        return desk.sheet(request, "_view_event.html", event=replace(found, sent=sent))

    @router.get("/wall/view/day/{day}", response_class=HTMLResponse)
    def day_view(request: Request, day: str) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        found = desk.views().day(_day(day))
        return desk.sheet(request, "_view_day.html", view=found) if found else HTMLResponse("")

    @router.get("/wall/calendar", response_class=HTMLResponse)
    async def calendar_screen(request: Request, day: str = "", month: str = "") -> Response:
        """F59f (idea #258): the calendar on its own screen: `day` (ISO, "" for today) a
        day at a time, or `month` ("2026-11") as a month. 404 outside what it goes to."""
        if desk.viewer(request) is None:
            return desk.gone()
        found = await calendar_view(desk.views(), day=day, month=month)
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
        found = await calendar_view(desk.views(), day=day, month=month)
        if found is None:
            return HTMLResponse("", status_code=404)
        if form.get("calendar", "") in {c.key for c in found.calendars}:
            WallCalendars(services.store.db).toggle(form["calendar"])
            found = await calendar_view(desk.views(), day=day, month=month)
        response = desk.sheet(request, "_view_calendar.html", view=found)
        response.headers["HX-Trigger"] = "wall-refresh"
        return response

    @router.get("/wall/view/weather", response_class=HTMLResponse)
    def weather_view(request: Request) -> Response:
        if desk.viewer(request) is None:
            return desk.gone()
        found = desk.views().weather()
        return desk.sheet(request, "_view_weather.html", view=found) if found else HTMLResponse("")

    return router
