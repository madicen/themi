"""Calendar links on Accounts (IN10a): a person's own calendars by their link, for reading."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from themi.accounts import Member
from themi.calendars.links import CUT, WHY, CalendarLinks, LinkProblem
from themi.core import keys
from themi.web.accounts_page import back
from themi.web.kit import Kit

ROW = "calendar-links"
WHICH = "Not added: say whether it's your own plans or just to see."


def problems(links: CalendarLinks) -> Callable[[Member], list[str]]:
    return lambda member: [x.name for x in links.links(member) if x.problem not in ("", CUT)]


def values(services: Any, links: CalendarLinks) -> Callable[[Member], dict[str, Any] | None]:
    def shown(member: Member) -> dict[str, Any] | None:
        if services.maybe(keys.calendars) is None:
            return None  # Busy times, which reads them, is off
        children = services.store.children_of(member.id)
        return {
            "calendar_links": links.links(member),
            "calendar_children": children,
            "calendar_child_names": {c.id: c.name for c in children},
        }

    return shown


def routes(kit: Kit, links: CalendarLinks) -> APIRouter:
    router = APIRouter()
    services = kit.app.services

    @router.post("/accounts/calendar-links")
    async def add(request: Request) -> Response:
        session, form = await kit.checked(request)
        plans = {"plans": True, "see": False}.get(str(form.get("plans", "")))
        if plans is None:  # asked, never guessed
            return kit.redirect(back(ROW), WHICH)
        about = str(form.get("about", ""))
        try:
            link = await links.add(
                session.member, str(form.get("link", "")), str(form.get("name", "")),
                plans=plans, about=int(about) if about.isdigit() else None,
                reader=services.get(keys.calendars),
            )  # fmt: skip
        except LinkProblem as exc:
            return kit.redirect(back(ROW), f"Not added. {WHY[str(exc)]}")
        except ValueError as exc:
            return kit.redirect(back(ROW), f"Not added: {exc}.")
        return kit.redirect(back(ROW), f"Added {link.name}.")

    @router.post("/accounts/calendar-links/{account_id:int}/plans")
    async def change(request: Request, account_id: int) -> Response:
        session, form = await kit.checked(request)
        plans = form.get("plans") == "plans"
        link = await links.change(session.member, account_id, plans=plans)
        if link is None:
            return kit.redirect(back(ROW), "That calendar isn't one of yours.")
        await services.get(keys.calendars).refresh(session.member)
        said = "counts as your own plans" if plans else "is just to see"
        return kit.redirect(back(ROW), f"{link.name} {said} now.")

    @router.post("/accounts/calendar-links/{account_id:int}/remove")
    async def remove(request: Request, account_id: int) -> Response:
        session, _ = await kit.checked(request)
        link = links.remove(session.member, account_id)
        if link is None:
            return kit.redirect(back(ROW), "That calendar isn't one of yours.")
        await services.get(keys.calendars).refresh(session.member)
        return kit.redirect(back(ROW), f"Themi doesn't read {link.name} any more.")

    return router
