"""The "Household calendar" row on Accounts, for admins (26): whose account Themi's own calendar
is on, at whichever service, and what it's called."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import Response

from themi.accounts import Member
from themi.accounts.at_home import at_home
from themi.calendars.household import HouseholdCalendar
from themi.core import keys
from themi.web.accounts_page import back
from themi.web.kit import Kit


def problems(services: Any, calendar: HouseholdCalendar) -> Callable[[Member], list[str]]:
    """WS9: the family calendar, when Themi can't write to it for a reason the line doesn't
    already name: not before anyone has linked an account, and not when the account is one of
    the viewer's own broken ones (that's named as its address)."""

    def said(member: Member) -> list[str]:
        if not calendar.services() or calendar.problem() is None:
            return []
        chosen, _ = calendar.settings()
        accounts = [a for a in calendar.eligible_accounts() if chosen is None or a.id == chosen]
        if not accounts or all(not a.enabled and a.member_id == member.id for a in accounts):
            return []
        return [at_home(services.store, "the family calendar")]

    return said


def values(calendar: HouseholdCalendar) -> Callable[[Member], dict[str, Any] | None]:
    """The "Family calendar" row (26): where tasks with dates are written."""

    def shown(_member: Member) -> dict[str, Any] | None:
        services = calendar.services()
        if not services:
            return None
        chosen, name = calendar.settings()
        account = calendar.account()
        only = services[0] if len(services) == 1 else None
        return {
            "calendar": {
                "accounts": calendar.eligible_accounts(),
                "chosen": chosen,
                "name": name,
                "using": account.address if account else None,
                "problem": calendar.problem(),
                "service": only.title if only else "A calendar",
                "kind": f"{only.company} calendar" if only else "calendar",
                # Two accounts can have one address, at two services
                "titles": {s.name: s.title for s in services} if only is None else {},
            }
        }

    return shown


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    services = kit.app.services

    @router.post("/family/calendar")
    async def save_calendar(request: Request) -> Response:
        _session, form = await kit.checked(request, admin=True)
        calendar = services.get(keys.household_calendar)
        to = back("family-calendar")
        if not calendar.services():
            return kit.not_set_up(to, "No calendar service is set up on this server yet.", "google")
        account = str(form.get("account", ""))
        try:
            calendar.choose(int(account) if account.isdigit() else None, str(form.get("name", "")))
        except ValueError as exc:
            return kit.redirect(to, f"Not saved: {exc}.")
        return kit.redirect(to, "Saved the calendar settings.")

    return router
