"""KL1: the help library, for the parents: how a small child could join each chore, by age.
Added, changed and removed a row at a time, and "Put back the starting list"."""

from __future__ import annotations

from datetime import time
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue, PermissionDenied
from themi.web.kit import Kit
from themi_home import keys
from themi_home.little import HelpLibrary, age_words, months_from_words
from themi_home.little_cues import Stopped
from themi_home.little_daycare import DAY_NAMES
from themi_home.web.recipe_books import recipe_address

PAGE = "/children/help"
ROUTINES = "/children/routines"  # KL3
DAYCARE = "/children/daycare"  # KL6
STORIES = "/children/stories"  # KL8


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def library() -> HelpLibrary | None:
        return kit.app.services.maybe(keys.help_library)

    def fields(form: dict[str, Any]) -> tuple[str, int, int, str]:
        return (
            str(form.get("pattern", "")),
            months_from_words(str(form.get("from", ""))),
            months_from_words(str(form.get("to", ""))),
            str(form.get("line", "")),
        )

    def stopped_for(member_id: int) -> list[Stopped]:
        """KL2: the chores whose cues a parent stopped, for her parents."""
        cues = kit.app.services.maybe(keys.little_cues)
        if cues is None:
            return []
        children = kit.app.services.get(keys.children)
        return [s for s in cues.stopped_list() if children.can_act_for(member_id, s.child.id)]

    @router.get(PAGE, response_class=HTMLResponse)
    def page(request: Request) -> Response:
        help_library = library()
        if help_library is None:
            return Response("Not found", status_code=404)
        session = kit.current(request)
        return kit.with_flash(
            request,
            "little_help.html",
            session,
            entries=help_library.entries(),
            may_edit=help_library.may_edit(session.member),
            stopped=stopped_for(session.member.id),
            age_words=age_words,
        )

    @router.post(PAGE)
    async def change(request: Request) -> Response:
        help_library = library()
        if help_library is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        member = session.member
        action = str(form.get("action", ""))
        try:
            if action == "add":
                help_library.add(member, *fields(form))
                return kit.redirect(PAGE, "Added.")
            if action == "change":
                help_library.change(member, int(form.get("id", 0)), *fields(form))
                return kit.redirect(PAGE, "Saved.")
            if action == "remove":
                help_library.remove(member, int(form.get("id", 0)))
                return kit.redirect(PAGE, "Removed.")
            if action == "cue_on":  # KL2: a chore's cues back on
                cues = kit.app.services.maybe(keys.little_cues)
                if cues is not None:
                    cues.turn_back_on(member, int(form.get("child", 0)), int(form.get("task", 0)))
                return kit.redirect(PAGE, "Cues for that chore are back on.")
            if action == "put_back":
                help_library.put_back(member)
                return kit.redirect(PAGE, "The starting list is back.")
        except (InvalidValue, PermissionDenied, PermissionError, ValueError) as exc:
            return kit.redirect(PAGE, str(exc))
        return kit.redirect(PAGE)

    # ----- KL3: picture routines -------------------------------------------------------

    @router.get(ROUTINES, response_class=HTMLResponse)
    def routines_page(request: Request) -> Response:
        pictures = kit.app.services.maybe(keys.little_routines)
        if pictures is None:
            return Response("Not found", status_code=404)
        session = kit.current(request)
        children = kit.app.services.get(keys.children)
        mine = [c for c in pictures.little_ones() if children.can_act_for(session.member.id, c.id)]
        return kit.with_flash(
            request,
            "little_routines.html",
            session,
            rows=pictures.rows(session.member) if mine else [],
            children=mine,
        )

    @router.post(ROUTINES)
    async def change_routines(request: Request) -> Response:
        pictures = kit.app.services.maybe(keys.little_routines)
        if pictures is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        member, action = session.member, str(form.get("action", ""))
        try:
            if action == "with":
                child = str(form.get("child", ""))
                pictures.mark(
                    member, int(form.get("routine", 0)), int(child) if child.isdigit() else None
                )
                return kit.redirect(ROUTINES, "Saved.")
            if action == "picture":
                upload = form.get("photo")
                readable = upload is not None and hasattr(upload, "read")
                data = await upload.read() if readable and upload is not None else b""
                if not data:
                    return kit.redirect(ROUTINES, "Choose a photo first.")
                pictures.add_picture(member, int(form.get("item", 0)), data)
                return kit.redirect(ROUTINES, "Picture added.")
            if action == "no_picture":
                pictures.remove_picture(member, int(form.get("item", 0)))
                return kit.redirect(ROUTINES, "Picture taken off; the drawing is back.")
        except (ValueError, PermissionError, PermissionDenied) as exc:
            return kit.redirect(ROUTINES, str(exc))
        return kit.redirect(ROUTINES)

    # ----- KL7: a recipe step tagged as hers -------------------------------------------------

    @router.post("/recipes/{recipe_id:int}/kid")
    async def tag_step(request: Request, recipe_id: int) -> Response:
        kid_steps = kit.app.services.maybe(keys.kid_steps)
        recipes = kit.app.services.maybe(keys.recipes)
        recipe = recipes.get(recipe_id) if recipes is not None else None
        if kid_steps is None or recipe is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        page = f"/recipes/{recipe_id}"
        try:
            step = int(form.get("step", -1))
            page = recipe_address(recipe_id, str(form.get("scale", "")), f"step-{step + 1}")
            hers = kid_steps.toggle(session.member, recipe, step)
        except (ValueError, PermissionError) as exc:
            return kit.redirect(page, str(exc))
        who = kid_steps.names()
        return kit.redirect(page, f"Marked as {who}'s step." if hers else "Tag taken off.")

    # ----- KL8: calm stories a parent kept ----------------------------------------------

    @router.get(STORIES, response_class=HTMLResponse)
    def stories_page(request: Request) -> Response:
        stories = kit.app.services.maybe(keys.calm_stories)
        if stories is None:
            return Response("Not found", status_code=404)
        session = kit.current(request)
        return kit.with_flash(
            request, "little_stories.html", session, stories=stories.kept(session.member)
        )

    @router.post(STORIES)
    async def change_stories(request: Request) -> Response:
        stories = kit.app.services.maybe(keys.calm_stories)
        if stories is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        try:
            stories.delete(session.member, int(form.get("id", 0)))
        except (ValueError, PermissionError) as exc:
            return kit.redirect(STORIES, str(exc))
        return kit.redirect(STORIES, "Deleted.")

    # ----- KL6: her daycare week ---------------------------------------------------------

    @router.get(DAYCARE, response_class=HTMLResponse)
    def daycare_page(request: Request) -> Response:
        daycare = kit.app.services.maybe(keys.daycare)
        if daycare is None:
            return Response("Not found", status_code=404)
        session = kit.current(request)
        children = kit.app.services.get(keys.children)
        mine = [c for c in daycare.little_ones() if children.can_act_for(session.member.id, c.id)]
        return kit.with_flash(
            request,
            "little_daycare.html",
            session,
            rows=[(c, daycare.week(c.id), children.guardians(c.id)) for c in mine],
            days=DAY_NAMES,
            settings=daycare.settings(),
        )

    @router.post(DAYCARE)
    async def change_daycare(request: Request) -> Response:
        daycare = kit.app.services.maybe(keys.daycare)
        if daycare is None:
            return Response("Not found", status_code=404)
        session, form = await kit.checked(request)
        child_id = int(form.get("child", 0))

        def at(name: str) -> time | None:
            said = str(form.get(name, "")).strip()
            return time.fromisoformat(said) if said else None

        def by(name: str) -> int | None:
            said = str(form.get(name, ""))
            return int(said) if said.isdigit() else None

        try:
            for weekday in range(7):
                daycare.set_day(
                    session.member, child_id, weekday,
                    at(f"drop_at_{weekday}"), by(f"drop_by_{weekday}"),
                    at(f"pick_at_{weekday}"), by(f"pick_by_{weekday}"),
                )  # fmt: skip
        except (ValueError, PermissionError) as exc:
            return kit.redirect(DAYCARE, str(exc))
        return kit.redirect(DAYCARE, "Saved.")

    return router
