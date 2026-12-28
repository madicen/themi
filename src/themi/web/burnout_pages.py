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
from themi.standard.burnout_plan import MEDICINE, PAGE, BurnoutPreferences
from themi.standard.habits import KeptHabits
from themi.web.kit import Kit, Undo
from themi.web.setting_rows import SettingsPage

PARTS = (  # (part, its title, what's always in it); WS13: the four cards
    ("me", "Still comes to you", "Your medicines stay here."),
    ("partner", "Goes to {other}", "Anything with a real date goes too, two new things a day."),
    ("short", "A shorter version", ""),
    ("rest", "Can wait", "Waits, with nothing asked about it. It's shown if you ask."),
)
SHORT_TITLES = {  # a Move button's words
    "me": "Still comes to you",
    "partner": "{other}",
    "short": "Shorter",
    "rest": "Can wait",
}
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

    def taker(member: Member) -> Member | None:
        """Whoever takes things on for them: the first they chose (HH3)."""
        return next(iter(app.services.store.ties.who_hears(member, "tasks")), None)

    def carried_for(member: Member) -> list[Member]:
        """Those whose things would come to this one."""
        here = app.services.store.ties.others(member)
        return [m for m in here if (other := taker(m)) is not None and other.id == member.id]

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
        other = taker(member)
        lines = plan.lines(member)
        settings = SettingsPage(app, Preferences, member)
        told = settings.part("burnout", ("medicine_told",))
        hello = settings.part("burnout", ("burnout_hello",))
        assert told is not None and hello is not None
        by_part = {part: [x for x in lines if x.part == part] for part, _, _ in PARTS}
        medicines = [t.title for t in burnout().board.open_for(member) if t.medicine]
        kept = check_ins(member)
        counts = {part: len(found) for part, found in by_part.items()}
        counts["me"] += (1 if medicines else 0) + sum(1 for h in kept if h["burnout"] != "held")
        counts["rest"] += sum(1 for h in kept if h["burnout"] == "held")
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
            lines=by_part,
            medicine_lines={x.id for x in lines if MEDICINE.search(x.words)},
            counts=counts,
            summary=summing_up(counts, other),
            nobody=burnout().nobody_chosen(member),
            moves=[
                (part, SHORT_TITLES[part].format(other=other.name if other else ""))
                for part, _, _ in PARTS
                if part != "partner" or other is not None
            ],
            medicines=medicines,
            medicine_part=replace(told, action=f"{PAGE}/settings"),
            hello_part=replace(hello, action=f"{PAGE}/settings"),
            hello=app.store.preferences(member.id, BurnoutPreferences).burnout_hello,
            check_ins=kept,
            check_in_words=CHECK_INS,
            theirs=[  # only what comes to this one: never what stays, waits or is done small
                (m, [x.words for x in plan.lines(m) if x.part == "partner"])
                for m in carried_for(member)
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

    @router.post(PAGE + "/{line_id:int}/move")
    async def move_line(request: Request, line_id: int) -> Response:
        """WS13: a line to another card in one tap, with Undo back to where it was."""
        session, form = await kit.checked(request)
        plan = burnout().plan
        before = plan.line(session.member, line_id)
        if before is None:
            return kit.redirect(PAGE)
        part = str(form.get("part", ""))
        try:
            moved = plan.move(session.member, line_id, part, str(form.get("short", "")))
        except InvalidValue as exc:
            return kit.redirect(f"{PAGE}#{before.part}", f"{str(exc).capitalize()}.")
        if moved is None or moved.part == before.part:
            return kit.redirect(f"{PAGE}#{before.part}")
        other = taker(session.member)
        titles = {part: title for part, title, _ in PARTS}
        where = titles[moved.part].format(other=other.name if other else "someone else")
        back = Undo(f"{PAGE}/{line_id}/move", {"part": before.part, "short": before.short})
        return kit.redirect(f"{PAGE}#{moved.part}", f"Moved {moved.words} to {where}.", back)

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


def summing_up(counts: dict[str, int], other: Member | None) -> str:
    """WS13: a burnout day in one line: "On a burnout day, 3 things still come to you, 2 go
    to Sam, 1 is done smaller and 4 wait.\""""

    def things(n: int) -> str:
        return f"{n} thing{'' if n == 1 else 's'}"

    me = counts["me"]
    said = [
        "nothing still comes to you"
        if me == 0
        else f"{things(me)} still come{'s' if me == 1 else ''} to you"
    ]
    if other is not None and counts["partner"]:
        goes = "goes" if counts["partner"] == 1 else "go"
        said.append(f"{counts['partner']} {goes} to {other.name}")
    if counts["short"]:
        said.append(f"{counts['short']} {'is' if counts['short'] == 1 else 'are'} done smaller")
    if counts["rest"]:
        said.append(f"{counts['rest']} wait{'s' if counts['rest'] == 1 else ''}")
    joined = said[0] if len(said) == 1 else f"{', '.join(said[:-1])} and {said[-1]}"
    return f"On a burnout day, {joined}."
