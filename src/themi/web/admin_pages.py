"""Household pages: the family (admins only) and trust tiers (admins change, all can see).

Turning a category's "automatic" switch on creates and locks an autonomy-grant
rule in the admin's name, so the change is visible in /rules and can be
undone like any other rule. Capped categories have no switch at all.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi import clock
from themi.accounts import AccountsError, InvalidValue, Role
from themi.accounts.setup import pairing_instructions, parse_money_to_cents
from themi.autonomy import AutonomyError
from themi.connectors.travel import TravelError
from themi.core import keys
from themi.core.rules import RuleError
from themi.web.accounts_page import household_models, household_settings
from themi.web.kit import Kit


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app
    store = app.store

    # ----- family ---------------------------------------------------------------

    def family_values(**extra: Any) -> dict[str, Any]:
        family = store.get_family()
        household = household_settings(app)  # CR7c: each loaded module's
        spending = household.get("spending")
        return {
            "family": family,
            "household": household,
            "budget": f"{spending.takeout_budget_cents / 100:.2f}" if spending else "0.00",
            "members": store.list_members(),
            "children": store.list_children(),  # KM1
            "today": clock.now().date(),
            "home": app.services.maybe(keys.travel).home()
            if app.services.maybe(keys.travel)
            else None,
            "travel": app.services.maybe(keys.travel) is not None,
            "household_connections": any(s.household for s in app.services.accounts_sections),
            **extra,
        }

    @router.post("/family/home")
    async def save_home(request: Request) -> Response:
        """The family's home, for travel times (K4)."""
        _, form = await kit.checked(request, admin=True)
        travel = app.services.maybe(keys.travel)
        if travel is None:
            return kit.not_set_up("/family", "Travel times aren't set up.", "travel")
        address = str(form.get("address", ""))
        try:
            place = await travel.set_home(address)
        except TravelError:
            return kit.redirect("/family", "The map service didn't answer; try again shortly.")
        if place is None:
            return kit.redirect(
                "/family", "That address wasn't found on the map. Try adding the city."
            )
        return kit.redirect("/family", "Home saved. Travel times start from there.")

    @router.get("/family", response_class=HTMLResponse)
    def family_page(request: Request) -> HTMLResponse:
        session = kit.admin(request)
        return kit.with_flash(request, "family.html", session, **family_values())

    @router.post("/family")
    async def save_family(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        models = household_models(app)
        try:
            store.update_family(
                session.member,
                name=str(form.get("name", "")),
                timezone=str(form.get("timezone", "")),
            )
            if "spending" in models and "budget" in form:  # CR7c: the module's own
                cents = parse_money_to_cents(str(form.get("budget", "0")))
                store.save_household(session.member, models["spending"], takeout_budget_cents=cents)
            if "pantry" in models and "staples" in form:
                lines = tuple(str(form.get("staples", "")).splitlines())
                store.save_household(session.member, models["pantry"], staples=lines)
        except AccountsError as exc:
            return kit.page(
                request,
                "family.html",
                400,
                member=session.member,
                csrf=session.csrf_token,
                **family_values(error=str(exc)),
            )
        return kit.redirect("/family", "Saved.")

    @router.post("/family/members")
    async def add_member(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        role = Role.ADMIN if form.get("role") == "admin" else Role.MEMBER
        try:
            member = store.create_member(session.member, str(form.get("name", "")), role)
            code = store.create_invite(session.member, member.id)
        except AccountsError as exc:
            return kit.redirect("/family", str(exc))
        return kit.redirect("/family", pairing_instructions(member, code))

    @router.post("/family/children")
    async def add_child(request: Request) -> Response:
        """KM1: an admin adds a child with her name, what the family calls her and her birth
        date. She gets no invite: a child has no login."""
        session, form = await kit.checked(request, admin=True)
        try:
            born = date.fromisoformat(str(form.get("birth_date", "")).strip())
        except ValueError:
            return kit.redirect("/family", "The birth date needs to be a date.")
        try:
            child = store.create_child(
                session.member,
                str(form.get("name", "")),
                born,
                nickname=str(form.get("nickname", "")),
            )
        except AccountsError as exc:
            return kit.redirect("/family", str(exc))
        return kit.redirect("/family", f"{child.called} is part of the household now.")

    @router.post("/family/members/{member_id:int}/invite")
    async def new_invite(request: Request, member_id: int) -> Response:
        session, _ = await kit.checked(request, admin=True)
        member = store.get_member(member_id)
        if member.telegram_user_id is not None:
            return kit.redirect("/family", f"{member.name} is already connected.")
        code = store.create_invite(session.member, member.id)
        return kit.redirect("/family", pairing_instructions(member, code))

    @router.post("/family/members/{member_id:int}/email")
    async def set_email(request: Request, member_id: int) -> Response:
        session, form = await kit.checked(request, admin=True)
        try:
            member = store.set_email(session.member, member_id, str(form.get("email", "")))
        except AccountsError as exc:
            return kit.redirect("/family", str(exc))
        if member.email:
            return kit.redirect(
                "/family", f"{member.name} can sign in with Google as {member.email}."
            )
        return kit.redirect("/family", f"{member.name} no longer signs in with Google.")

    @router.post("/family/members/{member_id:int}/role")
    async def change_role(request: Request, member_id: int) -> Response:
        session, form = await kit.checked(request, admin=True)
        role = Role.ADMIN if form.get("role") == "admin" else Role.MEMBER
        try:
            member = store.set_role(session.member, member_id, role)
        except InvalidValue as exc:
            return kit.redirect("/family", str(exc))
        return kit.redirect(
            "/family", f"{member.name} is now {'an admin' if member.is_admin else 'a member'}."
        )

    @router.post("/family/members/{member_id:int}/remove")
    async def remove_member(request: Request, member_id: int) -> Response:
        session, form = await kit.checked(request, admin=True)
        member = store.get_member(member_id)
        if form.get("confirm_name", "").strip().lower() != member.name.lower():
            return kit.redirect("/family", f"To remove {member.name}, type their name to confirm.")
        # Their Gmail tokens are revoked at Google once they're removed here.
        tokens = [store.refresh_token(a.id) for a in store.linked_accounts(member_id)]
        try:
            store.delete_member(session.member, member_id)
        except InvalidValue as exc:
            return kit.redirect("/family", str(exc))
        google = kit.app.services.maybe(keys.google)
        if google is not None:
            for token in tokens:
                await google.revoke_quietly(token)
        return kit.redirect("/family", f"{member.name} has been removed, with their data.")

    # ----- trust tiers ------------------------------------------------------------

    @router.get("/tiers", response_class=HTMLResponse)
    def tiers_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        autonomy = app.services.autonomy
        categories = autonomy.categories()
        names = {m.id: m.name for m in store.list_members()}
        # F16a: a personal category is automatic per person, so show theirs and who else's.
        mine = {c.name for c in categories if autonomy.granted(c.name, session.member)}
        others = {
            c.name: [names[i] for i in autonomy.granted_to(c.name) if i != session.member.id]
            for c in categories
            if c.scope == "member"
        }
        return kit.with_flash(
            request, "tiers.html", session, categories=categories, mine=mine, others=others
        )

    @router.post("/tiers/{category}/{change}")
    async def change_tier(request: Request, category: str, change: str) -> Response:
        session, _ = await kit.checked(request)  # the rulebook checks who may (F16a)
        rulebook, autonomy = app.rulebook, app.services.autonomy
        try:
            if change == "automatic":
                rule = rulebook.grant_automatic(session.member, category)
                message = (
                    "Automatic for you from now on. It's listed with your rules."
                    if rule.scope == "personal"
                    else "Automatic from now on. It's listed with the household rules."
                )
            elif change == "supervised":
                rulebook.revoke_automatic(session.member, category)
                message = "Back to asking first."
            elif change == "resume":
                autonomy.resume(category, by=session.member)
                message = "Resumed. It runs automatically again."
            else:
                return kit.page(request, "message.html", 404, title="Not found", body="")
        except (RuleError, AutonomyError, AccountsError) as exc:
            message = str(exc)
        return kit.redirect("/tiers", message)

    return router
