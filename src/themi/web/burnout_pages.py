"""BO6a: "When I'm running on empty", each grown-up's own plan for those days. Theirs alone to
see and change; what goes to someone else is shown to them, and nothing more."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import InvalidValue, Member
from themi.accounts.preferences import Preferences
from themi.core import keys
from themi.standard.burnout import Burnout
from themi.standard.burnout_plan import PAGE, BurnoutPreferences
from themi.standard.habits import KeptHabits
from themi.web.kit import Kit
from themi.web.setting_rows import SettingsPage

PARTS = (  # (part, its title, what's always in it)
    ("me", "Still comes to me", ""),
    ("partner", "Goes to {other}", "Anything with a real date goes too, two new things a day."),
    ("short", "The short version", ""),
    ("rest", "Everything else", "Waits, with nothing asked about it. It's shown if you ask."),
)
CHECK_INS = {
    "held": "Waits",
    "keep": "Still comes",
    "only": "Comes only then",
}
CHILD_TEXT = "That page is for the grown-ups."


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def burnout() -> Burnout:
        found = app.services.maybe(keys.burnout)
        assert found is not None
        return found

    def others(member: Member) -> list[Member]:
        return [
            m
            for m in app.services.store.list_members()
            if m.id != member.id and m.reachable and not m.is_child
        ]

    def check_ins(member: Member) -> list[dict[str, Any]]:
        habits = app.services.maybe(keys.habits)
        found = habits.habits(member) if habits is not None else []
        return [h for h in found if h["status"] == "active"]

    @router.get(PAGE, response_class=HTMLResponse)
    def plan_page(request: Request) -> Response:
        session = kit.current(request)
        member, plan = session.member, burnout().plan
        if member.is_child:
            return kit.redirect("/", CHILD_TEXT)
        plan.make(member)
        plan.seen(member)
        other = next(iter(others(member)), None)
        lines = plan.lines(member)
        settings = SettingsPage(app, Preferences, member)
        told = settings.part("burnout", ("medicine_told",))
        hello = settings.part("burnout", ("burnout_hello",))
        assert told is not None and hello is not None
        return kit.with_flash(
            request,
            "running_on_empty.html",
            session,
            page=PAGE,
            parts=[
                (part, title.format(other=other.name if other else "someone else"), note)
                for part, title, note in PARTS
                if part != "partner" or other is not None
            ],
            lines={part: [x for x in lines if x.part == part] for part, _, _ in PARTS},
            medicines=[t.title for t in burnout().board.open_for(member) if t.medicine],
            medicine_part=replace(told, action=f"{PAGE}/settings"),
            hello_part=replace(hello, action=f"{PAGE}/settings"),
            hello=app.store.preferences(member.id, BurnoutPreferences).burnout_hello,
            check_ins=check_ins(member),
            check_in_words=CHECK_INS,
            theirs=[  # only what comes to this one: never what stays, waits or is done small
                (m.name, [x.words for x in plan.lines(m) if x.part == "partner"])
                for m in others(member)
            ],
        )

    @router.post(f"{PAGE}/add")
    async def add_line(request: Request) -> Response:
        session, form = await kit.checked(request)
        if session.member.is_child:
            return kit.redirect("/", CHILD_TEXT)
        part = str(form.get("part", ""))
        try:
            line = burnout().plan.add(
                session.member, part, str(form.get("words", "")), str(form.get("short", ""))
            )
        except InvalidValue as exc:
            return kit.redirect(f"{PAGE}#{part}", f"{str(exc).capitalize()}.")
        return kit.redirect(f"{PAGE}#{line.part}", f"Added: {line.words}.")

    @router.post(PAGE + "/{line_id:int}")
    async def change_line(request: Request, line_id: int) -> Response:
        session, form = await kit.checked(request)
        part = str(form.get("part", ""))
        try:
            changed = burnout().plan.change(
                session.member,
                line_id,
                part,
                str(form.get("words", "")),
                str(form.get("short", "")),
            )
        except InvalidValue as exc:
            return kit.redirect(PAGE, f"{str(exc).capitalize()}.")
        return kit.redirect(f"{PAGE}#{part}" if changed else PAGE, "Saved." if changed else None)

    @router.post(PAGE + "/{line_id:int}/remove")
    async def remove_line(request: Request, line_id: int) -> Response:
        session, _ = await kit.checked(request)
        gone = burnout().plan.remove(session.member, line_id)
        return kit.redirect(PAGE, "Taken off." if gone else None)

    @router.post(f"{PAGE}/settings")
    async def save_setting(request: Request) -> Response:
        """One of the module's settings, the same as on the Settings page, on its own."""
        session, form = await kit.checked(request)
        member, changes = session.member, {}
        if form.get("shown") == "burnout.medicine_told":
            changes["medicine_told"] = form.get("medicine_told")
        elif form.get("shown") == "burnout.burnout_hello":
            changes["burnout_hello"] = form.get("burnout_hello") == "on"
        try:
            app.store.save_preferences(member, member.id, BurnoutPreferences, **changes)
        except InvalidValue as exc:
            return kit.redirect(f"{PAGE}#me", f"{str(exc).capitalize()}.")
        return kit.redirect(f"{PAGE}#me", "Saved.")

    @router.post(PAGE + "/check-ins/{habit_id:int}")
    async def set_check_in(request: Request, habit_id: int) -> Response:
        """The same setting as in chat (`habits.burnout`)."""
        session, form = await kit.checked(request)
        mode = str(form.get("mode", ""))
        if mode in CHECK_INS and any(h["id"] == habit_id for h in check_ins(session.member)):
            words = " ".join(str(form.get("words", "")).split())[:120]
            KeptHabits(app.services.store.db).in_burnout(habit_id, mode, words)
            return kit.redirect(f"{PAGE}#me", "Saved.")
        return kit.redirect(PAGE)

    return router
