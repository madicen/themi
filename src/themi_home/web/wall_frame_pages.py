"""Pairing a frame (WL1), and Wall frames: who's in which column, the calendars and the lists."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from themi_home.wall_app import app_file, older
from themi_home.wall_calendars import WallCalendars
from themi_home.wall_columns import TONES, BadLayout, WallColumns, moved
from themi_home.wall_desk import Desk
from themi_home.wall_devices import CODE_TTL, DISPLAYS, LAYOUTS, WALL_COOKIE
from themi_home.wall_lists import GROCERIES, OfferedList, WallLists
from themi_home.wall_view import COOKING, STRIP_FROM, WallSettings
from themi_home.wall_visits import WallVisits

COOKIE_AGE = timedelta(days=400)  # the longest a browser keeps a cookie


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

    def pair_page(request: Request, status: int = 200, error: str = "") -> HTMLResponse:
        return kit.page(request, "wall/pair.html", status, error=error)

    @router.get("/wall/pair", response_class=HTMLResponse)
    def pair_form(request: Request) -> Response:
        if desk.frame(request) is not None:
            return RedirectResponse("/wall", status_code=303)
        return pair_page(request)

    @router.post("/wall/pair")
    async def pair(request: Request) -> Response:
        if desk.devices.locked():
            return pair_page(
                request, 429, "Too many wrong codes. Wait ten minutes, then ask for a new one."
            )
        form = await request.form()
        token = desk.devices.pair(str(form.get("code", "")), str(form.get("name", "")))
        if token is None:
            return pair_page(
                request,
                400,
                "That code didn't work. Codes last ten minutes and work once: "
                "ask for a new one on the Wall frames page.",
            )
        response = RedirectResponse("/wall", status_code=303)
        response.set_cookie(
            WALL_COOKIE,
            token,
            max_age=int(COOKIE_AGE.total_seconds()),
            httponly=True,
            samesite="lax",
            secure=kit.ctx.secure_cookies,
        )
        return response

    def wall_columns() -> WallColumns:
        return WallColumns(services.store.db)

    def frames_page(request: Request, session: Any, **values: Any) -> HTMLResponse:
        members = services.store.list_members()
        skip_empty = services.store.household(WallSettings).skip_empty_lists
        frames, app = desk.devices.all(), app_file()
        return kit.with_flash(
            request,
            "wall/frames.html",
            session,
            frames=frames,
            app=app,
            outdated={f.id for f in frames if app and older(f.app_version, app.version)},
            displays=DISPLAYS,
            layouts=LAYOUTS,
            columns=wall_columns().layout(members),
            chosen=bool(wall_columns().chosen()),
            calendars=list(WallCalendars(services.store.db).known(members).values()),
            hidden_calendars=WallCalendars(services.store.db).hidden(),
            wall_lists=[
                (o, chosen_words(o, skip_empty)) for o in WallLists(services).offered(members)
            ],
            tones=TONES,
            strip_from=STRIP_FROM,
            **values,
        )

    @router.get("/wall/frames", response_class=HTMLResponse)
    def frames(request: Request) -> HTMLResponse:
        return frames_page(request, kit.admin(request))

    @router.post("/wall/frames/code", response_class=HTMLResponse)
    async def new_code(request: Request) -> HTMLResponse:
        session, _ = await kit.checked(request, admin=True)
        code = desk.devices.new_code(session.member)
        return frames_page(
            request,
            session,
            code=f"{code[:3]} {code[3:]}",
            minutes=int(CODE_TTL.total_seconds() // 60),
        )

    @router.post("/wall/frames/columns")
    async def save_columns(request: Request) -> Response:
        """F53: People on the wall. Save keeps the colours; Up or Down moves a column (and
        keeps the colours on the form too); Put them back goes back to the defaults."""
        session, form = await kit.checked(request, admin=True)
        back = "/wall/frames#columns"
        if form.get("reset"):
            wall_columns().reset()
            return kit.redirect(back, "The wall's columns are back as they were.")
        members = services.store.list_members()
        order = [k for k in str(form.get("order", "")).split(",") if k]
        tones = {k: str(form[f"tone_{k}"]) for k in order if f"tone_{k}" in form}
        said = "Saved the colours."
        move = str(form.get("move", ""))
        key, _, way = move.rpartition(":")
        if key and way in ("up", "down"):
            order = moved(order, key, -1 if way == "up" else 1)
            said = "Moved."
        try:
            wall_columns().save(session.member, members, order, tones)
        except BadLayout as exc:
            return kit.redirect(back, f"{exc} Nothing changed.")
        return kit.redirect(back, f"{said} The wall shows it at its next refresh.")

    @router.post("/wall/frames/calendars")
    async def save_calendars(request: Request) -> Response:
        """F55f: the calendars shown in the week ahead; the ones not ticked are off there."""
        session, _ = await kit.checked(request, admin=True)
        shown = {str(v) for v in (await request.form()).getlist("shown")}
        members = services.store.list_members()
        calendars = WallCalendars(services.store.db)
        calendars.save((k for k in calendars.known(members) if k not in shown), session.member)
        return kit.redirect(
            "/wall/frames#calendars", "Saved. The wall shows it at its next refresh."
        )

    @router.post("/wall/frames/lists")
    async def save_lists(request: Request) -> Response:
        """F69a: the lists at the foot of the wall, as on the wall's own Choose lists."""
        session, form = await kit.checked(request, admin=True)
        key, _, op = str(form.get("change", "")).rpartition(":")
        members = services.store.list_members()
        changed = WallLists(services).change(members, key, op, session.member)
        said = "Saved. The wall shows it at its next refresh." if changed else "Nothing changed."
        return kit.redirect("/wall/frames#lists", said)

    @router.post("/wall/frames/{device_id:int}/layout")
    async def save_layout(request: Request, device_id: int) -> Response:
        """WL10: a frame's Layout: follow the screen, always portrait or always landscape."""
        _, form = await kit.checked(request, admin=True)
        done = desk.devices.set_layout(device_id, str(form.get("layout", "")))
        said = "Saved. The frame shows it at its next refresh." if done else "Nothing changed."
        return kit.redirect(f"/wall/frames#frame-{device_id}", said)

    @router.post("/wall/frames/{device_id:int}/revoke")
    async def revoke(request: Request, device_id: int) -> Response:
        await kit.checked(request, admin=True)
        done = desk.devices.revoke(device_id)
        services.get(WallVisits).signed_out(device_id)  # AP5
        return kit.redirect(
            "/wall/frames", "Signed that frame out." if done else "That frame was already gone."
        )

    return router
