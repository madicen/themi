"""KL1: the help library, for the parents: how a small child could join each chore, by age.
Added, changed and removed a row at a time, and "Put back the starting list"."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue, PermissionDenied
from themi.core import keys
from themi.web.kit import Kit
from themi_home.little import HelpLibrary, age_words, months_from_words

PAGE = "/children/help"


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
            if action == "put_back":
                help_library.put_back(member)
                return kit.redirect(PAGE, "The starting list is back.")
        except (InvalidValue, PermissionDenied, ValueError) as exc:
            return kit.redirect(PAGE, str(exc))
        return kit.redirect(PAGE)

    return router
