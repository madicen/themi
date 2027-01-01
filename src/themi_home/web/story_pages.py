"""SY1: the Stories page: every story someone may see, whether it's on the wall, and Delete."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.web.kit import Kit
from themi_home import keys
from themi_home.stories import PAGE, Stories


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def stories() -> Stories:
        return kit.app.services.get(keys.stories)

    @router.get(PAGE, response_class=HTMLResponse)
    def page(request: Request) -> Response:
        session = kit.current(request)
        member = session.member
        seen = stories().seen_by(member)
        return kit.with_flash(
            request, "stories.html", session, page=PAGE,
            kept=[(t, stories().may_change(member, t)) for t in seen if not t.built_in],
            built_in=[(t, stories().may_change(member, t)) for t in seen if t.built_in],
        )  # fmt: skip

    @router.get(PAGE + "/{key}/read", response_class=HTMLResponse)
    def read(request: Request, key: str) -> Response:
        """SY2: one over the whole screen; on a page of its own without a script."""
        session = kit.current(request)
        told = stories().get(key)
        if told is None or not stories().may_see(session.member, told):
            return kit.redirect(PAGE, "That story isn't here any more.")
        alone = "_story_over.html" if request.headers.get("HX-Request") else "story_read.html"
        return kit.with_flash(
            request, alone, session, page=PAGE, story=told, sound=stories().sound(told)
        )

    @router.post(PAGE)
    async def change(request: Request) -> Response:
        session, form = await kit.checked(request)
        key, action = str(form.get("story", "")), str(form.get("action", ""))
        try:
            if action == "delete":
                stories().delete(session.member, key)
                return kit.redirect(PAGE, "Deleted.")
            if action in ("on", "off"):
                told = stories().put(session.member, key, on_wall=action == "on")
                where = "on the wall" if action == "on" else "off the wall"
                return kit.redirect(f"{PAGE}#story-{key}", f"'{told.title}' is {where}.")
        except (ValueError, PermissionError) as exc:
            return kit.redirect(PAGE, str(exc))
        return kit.redirect(PAGE)

    return router
