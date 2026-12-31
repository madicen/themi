"""The wall's own page: the whole screen, a part of it for its poll, and the app on the frame
(WL6)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from themi_home.wall_calendars import WallCalendars
from themi_home.wall_desk import Desk
from themi_home.wall_devices import WallDevice
from themi_home.wall_view import THEME_COLOR, WallColumn, WallScreen
from themi_home.wall_visits import WallVisits

PHONE_TABS = ("today", "lists", "people")  # WL12: the phone's tabs, in the tab bar's order


def routes(desk: Desk) -> APIRouter:
    router = APIRouter()
    kit, services = desk.kit, desk.services

    @router.get("/wall", response_class=HTMLResponse)
    def wall(request: Request) -> Response:
        csrf = desk.viewer(request)
        if csrf is None:
            return RedirectResponse("/wall/pair", status_code=303)
        screen = desk.view(request).screen()
        if (device := desk.frame(request)) is not None:
            services.get(WallVisits).back_to_the_wall(device.id)  # AP5
        # WL10: a frame's Layout; a member's phone follows its screen
        tab, who = phone_tab(request, screen, device)
        return kit.page(
            request, "wall/home.html", screen=screen, csrf=csrf, theme_color=THEME_COLOR,
            layout=device.layout if device is not None else None, tab=tab, who=who,
            cook_here=desk.cook_here(request),
        )  # fmt: skip

    def phone_tab(
        request: Request, screen: WallScreen, device: WallDevice | None
    ) -> tuple[str, WallColumn | None]:
        """WL12: the phone's tab from the address (`?tab=`), Today unless it names another,
        and on People whose page (`?who=` a member's id or "together"): the one asked for, else
        the signed-in member's own, else the first column. The frames ignore both."""
        tab = request.query_params.get("tab", "")
        tab = tab if tab in PHONE_TABS else "today"
        asked = request.query_params.get("who", "")
        member = desk.member(request) if device is None else None
        mine = f"m{member.id}" if member is not None else ""
        keys_ = {c.key: c for c in screen.columns}
        wanted = "together" if asked == "together" else f"m{asked}"
        first = screen.columns[0] if screen.columns else None
        who = keys_.get(wanted) or keys_.get(mine) or first
        return tab, who

    @router.get("/wall/part/{part}", response_class=HTMLResponse)
    def wall_part(request: Request, part: str) -> Response:
        """One part of the screen, for the page's poll (WL2)."""
        if not desk.has(part):
            return Response(status_code=404)
        if desk.viewer(request) is None:
            return desk.gone()
        return desk.draw(request, part)

    @router.get("/wall/alerts/mark")
    def alerts_mark(request: Request) -> Response:
        """F84: the kitchen's timers in a few letters, asked for every 3 seconds: the page
        asks for the alerts when it changes. The whole screen is too much to draw so often.
        F103e: and, in a header, a mark of the tasks and routines, for the rest of the page."""
        if desk.viewer(request) is None:
            return Response(status_code=401)
        view = desk.view()
        headers = {"Cache-Control": "no-store", "X-Day-Mark": view.day_mark()}
        return Response(view.kitchen_mark(), media_type="text/plain", headers=headers)

    @router.post("/wall/week/calendar", response_class=HTMLResponse)
    async def week_calendar(request: Request) -> Response:
        """F55f (idea #239): a calendar's chip turns it off in the week ahead, or on again.
        Answers with the week, already changed."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        view = desk.view()
        key = form.get("calendar", "")
        if key in {c.key for c in view.week_calendars()}:
            WallCalendars(services.store.db).toggle(key)
            view = desk.view()
        return kit.page(request, "wall/_week.html", screen=view.screen())

    @router.get("/wall/manifest.webmanifest")
    def manifest() -> JSONResponse:
        """Added to the frame's home screen, /wall opens as its own app: full screen,
        portrait, no browser bars. Nothing private in it."""
        from themi.web.kit import asset

        def icon(name: str, size: int) -> dict[str, str]:
            return {
                "src": asset(f"home/icons/{name}", kit.static_folders),
                "sizes": f"{size}x{size}",
                "type": "image/png",
                "purpose": "any maskable",
            }

        return JSONResponse(
            {
                "name": "Themi Wall",
                "short_name": "Wall",
                "id": "/wall",
                "start_url": "/wall",
                "scope": "/wall",
                "display": "fullscreen",
                "display_override": ["fullscreen", "standalone"],
                "orientation": "any",  # WL10: the wall turns with the frame
                "background_color": "#e8ece6",
                "theme_color": "#e8ece6",
                "icons": [icon("icon-192.png", 192), icon("icon-512.png", 512)],
            },
            media_type="application/manifest+json",
        )

    @router.get("/wall/sw.js")
    def service_worker() -> Response:
        """The frame's last good screen, for when Themi can't be reached (WL6)."""
        from themi.web.kit import static_file

        body = static_file("home/wall-sw.js", kit.static_folders).read_text()
        return Response(
            body,
            media_type="text/javascript",
            headers={"Service-Worker-Allowed": "/wall", "Cache-Control": "no-cache"},
        )

    return router
