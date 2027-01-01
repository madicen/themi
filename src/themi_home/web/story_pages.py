"""SY1: the Stories page: every story someone may see, whether it's on the wall, and Delete."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, Response

from themi.web.kit import Kit
from themi_home import keys
from themi_home.stories import PAGE, Stories, Told


def clip_file(stories: Stories, told: Told, n: int) -> Response:
    made = stories.voice.clip(told, n)
    if made is None:
        return Response(status_code=404)
    # its address changes with the words, so a page may keep it
    return FileResponse(
        made, media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"}
    )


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
            voice=stories().voice.state(), reading=stories().voice.reading,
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

    @router.get(PAGE + "/{key}/clip/{n}")
    def clip(request: Request, key: str, n: int) -> Response:
        """SY4: one sentence of one the family wrote, for whoever may see it."""
        member = kit.current(request).member
        told = stories().get(key)
        if told is None or not stories().may_see(member, told):
            return Response(status_code=404)
        return clip_file(stories(), told, n)

    @router.post(PAGE)
    async def change(request: Request) -> Response:
        session, form = await kit.checked(request)
        key, action = str(form.get("story", "")), str(form.get("action", ""))
        try:
            if action == "say":  # SY4
                word, like = str(form.get("word", "")), str(form.get("like", ""))
                stories().say_like(session.member, word, like)
                return kit.redirect(f"{PAGE}#story-{key}", "Thanks. Themi will read it that way.")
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
