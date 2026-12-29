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
from themi.accounts import AccountsError, Child, InvalidValue, Member, Role
from themi.accounts.spoken import DEFAULT, PRONOUNS
from themi.accounts.store import INVITE_TTL
from themi.autonomy import AutonomyError, Category, Tier
from themi.config import available_modules
from themi.connectors.travel import TravelError
from themi.core import keys
from themi.core.colours import TOGETHER, TONES, Colours
from themi.core.rules import RuleError
from themi.localtime import time_words, to_local
from themi.web.action_rows import action_groups
from themi.web.kit import Kit, Undo
from themi.web.site import surface_names
from themi.web.zones import place_of, places, zone_of


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app
    store = app.store

    # ----- family ---------------------------------------------------------------

    def on_telegram(member: Member) -> bool:
        """Paired with a Telegram this Themi still has: they need no invite."""
        return "telegram" in app.channel.channels and member.telegram_user_id is not None

    def family_values(**extra: Any) -> dict[str, Any]:
        family = store.get_family()
        names = surface_names(app)
        return {
            "family": family,
            "members": store.list_members(),
            "on_telegram": {m.id for m in store.list_members() if on_telegram(m)},
            "surfaces": {  # CH7: where each of them can talk with Themi
                m.id: [names[n] for n in app.channel.surfaces(m)] for m in store.list_members()
            },
            "children": store.list_children(),  # KM1
            "today": clock.now().date(),
            "home": app.services.maybe(keys.travel).home()
            if app.services.maybe(keys.travel)
            else None,
            "travel": app.services.maybe(keys.travel) is not None,
            "household_connections": any(s.household for s in app.services.accounts_sections),
            # WS11: each person's colour (DC14's), chosen here only with the wall's columns
            "tones": Colours(app.services).tones(),
            "can_colour": Colours(app.services).can_choose(),
            "tone_names": TONES,
            "together": TOGETHER,
            "place": place_of(family.timezone) if family else "",
            "places": places(),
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
        try:
            store.update_family(
                session.member,
                name=str(form.get("name", "")),
                timezone=zone_of(str(form.get("timezone", ""))),  # WS11: a place name
            )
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
        return invite_shown(request, session, member, code)

    def invite_shown(request: Request, session: Any, member: Member, code: str) -> HTMLResponse:
        """WS11: the code, big, on the page it was asked from (not in a cookie or the URL),
        with when it stops working."""
        family = store.get_family()
        until = to_local(clock.now() + INVITE_TTL, family.timezone if family else "UTC")
        invite = {
            "member": member,
            "code": code,
            "command": f"/start {code}",
            "link": f"{app.services.site_url}/join/{code}",  # CH7
            "on": [n for n in ("telegram", "slack", "discord") if n in app.channel.channels],
            "until": f"{until:%A} at {time_words(until.time())}",
        }
        return kit.page(
            request, "family.html", member=session.member, csrf=session.csrf_token,
            **family_values(invite=invite),
        )  # fmt: skip

    @router.post("/family/colours")
    async def save_colours(request: Request) -> Response:
        """WS11: each person's colour, and Together's: the same choice as Wall frames."""
        session, form = await kit.checked(request, admin=True)
        colours = Colours(app.services)
        if not colours.can_choose():
            return kit.redirect("/family", "Colours are chosen with the wall, which isn't on.")
        chosen = {
            key: str(form[f"tone_{key}"])
            for key in colours.tones()
            if str(form.get(f"tone_{key}", "")) in TONES
        }
        colours.choose(session.member, chosen)
        return kit.redirect(
            "/family#colours", "Saved the colours. The wall and the picture use them too."
        )

    @router.post("/family/children")
    async def add_child(request: Request) -> Response:
        """KM1: an admin adds a child with her name, what the family calls her, her
        pronouns and her birth date. She gets no invite: a child has no login."""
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
                pronouns=str(form.get("pronouns", "")) or DEFAULT,
                guardians=[m.id for m in store.list_members() if form.get(f"guardian_{m.id}")],
            )
        except AccountsError as exc:
            return kit.redirect("/family", str(exc))
        return kit.redirect("/children", f"{child.called} is part of the household now.")

    @router.get("/children", response_class=HTMLResponse)
    def children_page(request: Request) -> HTMLResponse:
        """KM2: the children a member is a guardian of, with what waits for their yes."""
        session = kit.current(request)
        children = store.children_of(session.member.id)
        return kit.with_flash(
            request,
            "children.html",
            session,
            children=children,
            guardians={c.id: store.guardians(c.id) for c in children},
            changes={c.id: store.child_changes(c.id) for c in children},
            members=store.list_members(),
            today=clock.now().date(),
            person_pronouns=PRONOUNS,
            stages=app.services.maybe(keys.children),  # KM3: the Children module's, if on
            next_stage={c.id: next_stage_words(app, c) for c in children},  # WS11
            tones=Colours(app.services).tones(),
        )

    @router.post("/family/children/{child_id:int}/name")
    async def child_name(request: Request, child_id: int) -> Response:
        """WS11: a guardian changes her name, or what the family calls her, in place."""
        session, form = await kit.checked(request)
        try:
            child = store.rename_child(
                session.member,
                child_id,
                str(form.get("name", "")),
                str(form.get("nickname", "")),
            )
        except AccountsError as exc:
            return kit.redirect(f"/children#child-{child_id}", str(exc))
        return kit.redirect(f"/children#child-{child.id}", f"Saved: {child.called}.")

    @router.post("/family/children/{child_id:int}/remove")
    async def ask_remove_child(request: Request, child_id: int) -> Response:
        """KM2: a guardian asks; she's removed once every guardian has said yes."""
        session, form = await kit.checked(request)
        child = store.get_child(child_id)
        if str(form.get("confirm_name", "")).strip().lower() not in (
            child.name.lower(),
            child.nickname.lower() or child.name.lower(),
        ):
            return kit.redirect("/children", child.spoken("Type her name to confirm."))
        try:
            waiting = store.ask_child_change(session.member, child_id, "remove_child")
        except AccountsError as exc:
            return kit.redirect("/children", str(exc))
        if waiting is None:
            return kit.redirect(
                "/children", f"{child.called} has been removed, with everything kept."
            )
        return kit.redirect("/children", "Asked. It happens once every guardian has said yes.")

    @router.post("/family/children/{child_id:int}/pronouns")
    async def child_pronouns(request: Request, child_id: int) -> Response:
        """F87: a guardian says which pronouns the child goes by."""
        session, form = await kit.checked(request)
        try:
            child = store.set_child_pronouns(
                session.member, child_id, str(form.get("pronouns", ""))
            )
        except AccountsError as exc:
            return kit.redirect("/children", str(exc))
        return kit.redirect(
            f"/children#child-{child.id}", f"Saved: {child.called} is {PRONOUNS[child.pronouns]}."
        )

    @router.post("/family/children/{child_id:int}/guardians")
    async def change_guardian(request: Request, child_id: int) -> Response:
        """KM2: an admin adds a guardian; removing one waits for every guardian's yes."""
        session, form = await kit.checked(request)
        adult_id = int(str(form.get("adult_id", "0")) or 0)
        try:
            if form.get("action") == "add":
                store.add_guardian(session.member, child_id, adult_id)
                return kit.redirect("/children", "Added as a guardian.")
            waiting = store.ask_child_change(session.member, child_id, "remove_guardian", adult_id)
        except AccountsError as exc:
            return kit.redirect("/children", str(exc))
        if waiting is None:
            return kit.redirect("/children", "No longer a guardian.")
        return kit.redirect("/children", "Asked. It happens once every guardian has said yes.")

    @router.post("/family/children/changes/{change_id:int}")
    async def answer_child_change(request: Request, change_id: int) -> Response:
        session, form = await kit.checked(request)
        try:
            if form.get("answer") == "no":
                store.cancel_child_change(session.member, change_id)
                return kit.redirect("/children", "Left as it is.")
            waiting = store.say_yes(session.member, change_id)
        except AccountsError as exc:
            return kit.redirect("/children", str(exc))
        return kit.redirect("/children", "Done." if waiting is None else "Your yes is in.")

    @router.post("/family/members/{member_id:int}/invite")
    async def new_invite(request: Request, member_id: int) -> Response:
        session, _ = await kit.checked(request, admin=True)
        member = store.get_member(member_id)
        if on_telegram(member):
            return kit.redirect("/family", f"{member.name} is already connected.")
        code = store.create_invite(session.member, member.id)
        return invite_shown(request, session, member, code)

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
        state = {c.name: tier_state(c, c.name in mine) for c in categories}
        show = request.query_params.get("show", "all")
        show = show if show in TIER_FILTERS else "all"
        running = {m.name for m in app.modules}
        known = {**available_modules(), **{m.name: type(m) for m in app.modules}}
        shown = [c for c in categories if show == "all" or state[c.name] in TIER_FILTERS[show]]
        groups, off = action_groups(shown, known.values(), running)
        paused = [c for c in categories if state[c.name] == "paused"]
        return kit.with_flash(
            request,
            "tiers.html",
            session,
            groups=groups,
            off=off,
            mine=mine,
            others=others,
            state=state,
            show=show,
            paused=paused,
        )

    @router.post("/tiers/{category}/{change}")
    async def change_tier(request: Request, category: str, change: str) -> Response:
        session, form = await kit.checked(request)  # the rulebook checks who may (F16a)
        rulebook, autonomy = app.rulebook, app.services.autonomy
        show = str(form.get("show", ""))
        back = f"/tiers?show={show}" if show in TIER_FILTERS and show != "all" else "/tiers"
        undo = None
        try:
            if change == "automatic":
                rule = rulebook.grant_automatic(session.member, category)
                message = (
                    "Automatic for you from now on. It's listed with your rules."
                    if rule.scope == "personal"
                    else "Automatic from now on. It's listed with the household rules."
                )
                undo = Undo(f"/tiers/{category}/supervised", {"show": show})  # WS10
            elif change == "supervised":
                rulebook.revoke_automatic(session.member, category)
                message = "Back to asking first."
                undo = Undo(f"/tiers/{category}/automatic", {"show": show})
            elif change == "resume":
                autonomy.resume(category, by=session.member)
                message = "Resumed. It runs automatically again."
            else:
                return kit.page(request, "message.html", 404, title="Not found", body="")
        except (RuleError, AutonomyError, AccountsError) as exc:
            message, undo = str(exc), None
        return kit.redirect(f"{back}#tier-{category}", message, undo)

    return router


# WS10: the page's filter, by each kind of action's state
TIER_FILTERS: dict[str, tuple[str, ...]] = {
    "all": (),
    "automatic": ("automatic",),
    "asks": ("asks", "locked"),
    "paused": ("paused",),
}


def tier_state(category: Category, mine: bool) -> str:
    """WS10: "locked" (always asks), "paused", "automatic" or "asks", for whoever's looking
    (a personal one is automatic only for those who turned it on)."""
    if category.capped:
        return "locked"
    personal = category.scope == "member"
    automatic = mine if personal else category.tier is Tier.AUTOMATIC
    if automatic and category.escalated:
        return "paused"
    return "automatic" if automatic else "asks"


def next_stage_words(app: Any, child: Child) -> str:
    """WS11: the stage after hers, said plainly, and that nothing turns on by itself."""
    stages = app.services.maybe(keys.children)
    stage = stages.next_stage(child.id) if stages is not None else None
    if stage is None:
        return ""
    months = stage.from_months
    if months == 0:
        when = "from birth"
    elif months % 12 == 0:
        when = f"from about age {months // 12}"
    else:
        when = f"from about {months} months"
    return child.spoken(
        f"Next: {stage.title}, {when}. A guardian turns it on when she's ready; "
        "nothing turns on by itself."
    )
