"""KB7: the baby card's place on the wall, and what its buttons do (AR7: brought by the Baby
module, `themi.modules.wall`)."""

from __future__ import annotations

from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi import clock
from themi.accounts import Child, Member
from themi.modules.wall import WallDesk, WallPart
from themi_home.baby_pictures import send_asked
from themi_home.baby_stats import BabyStats
from themi_home.baby_wall import Asked, BabyWall, picked_time
from themi_home.web.baby_day_pages import day_shown


def wall_part(baby_wall: BabyWall, stats: BabyStats) -> WallPart:
    """At the top of Together, on the night screen and on the phone's Together page (F97)."""
    return WallPart(
        "baby",
        order=10,
        template="wall/_baby.html",
        card=lambda asked: baby_wall.cards(asked=asked),
        at_night=True,
        on_phone=True,
        routes=lambda desk: routes(desk, baby_wall, stats),
    )


def routes(desk: WallDesk, baby_wall: BabyWall, stats: BabyStats) -> APIRouter:
    router = APIRouter()

    def dose_tap(form: dict[str, str], member: Member | None) -> str:
        """KB12: logs a dose; the question to show then: her medicines, with when each was
        last given, or the dose asked again."""
        try:
            return "meds" if baby_wall.give(form, member) else "dose"
        except ValueError:
            return ""

    @router.post("/wall/baby", response_class=HTMLResponse)
    async def baby_tap(request: Request) -> Response:
        """KB7: a button on the baby card logs it now (as whoever's signed in on a phone; on
        a frame at night, as the parent on shift). Answers with the columns, or at night with
        the night screen (`part=night`), on the phone's Together page with the card (`part=baby`).
        F91: `ask` (a kind) shows its question first, `back` puts the buttons back, `undo`
        takes the last log back. KB11: `open` keeps the card open and `at` is the time picked;
        `pick` only moves it. KB12: `medicine` is the one picked, `seen` the dose its question
        named."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        child, ask = form.get("child", ""), form.get("ask", "")
        medicine = form.get("medicine", "")
        try:
            at = picked_time(form.get("at", ""), clock.now())
        except ValueError:  # a page left open: back to now
            at = None
        if child.isdigit() and "dose" in (ask, form.get("kind")) and not form.get("back"):
            await baby_wall.medicines.hear(int(child))  # HH17: the other home's doses first
        if not ask and not form.get("back") and not form.get("pick"):
            if form.get("kind") == "dose":
                ask = dose_tap(form, desk.member(request))
            else:
                baby_wall.tap(form, desk.member(request))
            at = at if ask == "dose" else None  # after one log it's now again
            if form.get("kind") in ("away", "home"):  # KB13: that's all, for now
                form["open"] = ""
        part = form.get("part", "")
        part = part if part in ("night", "baby") else "columns"
        asked = Asked(
            int(child) if child.isdigit() else 0,
            ask,
            open=bool(form.get("open")) and part != "night",
            at=at,
            medicine=int(medicine) if medicine.isdigit() else 0,
        )
        return desk.draw(request, part, baby=asked)

    def theirs(child_id: int, member: Member | None) -> Child | None:
        baby = next((b for b in baby_wall.logs.babies() if b.id == child_id), None)
        allowed = member is None or baby_wall.logs.children.can_act_for(member.id, child_id)
        return baby if allowed else None

    @router.post("/wall/view/baby/{child_id:int}/picture", response_class=HTMLResponse)
    async def baby_picture(request: Request, child_id: int) -> Response:
        """KB16: "Send me this as a picture": to whoever's signed in on a phone, or from a
        frame to her guardians. The answer takes the button's place."""
        form = await desk.posted(request)
        if form is None:
            return desk.gone()
        member = desk.member(request)
        baby = theirs(child_id, member)
        if baby is None:
            return HTMLResponse("", status_code=404)
        shown = day_shown(stats, baby, form.get("day", ""))
        said = await send_asked(baby_wall.logs.services, shown, form.get("which", ""), member)
        return HTMLResponse(f'<p class="bd-quiet" role="status">{escape(said)}</p>')

    @router.get("/wall/view/baby/{child_id:int}", response_class=HTMLResponse)
    def baby_day(request: Request, child_id: int, day: str = "", on: str = "") -> Response:
        """KB15: her day and week, over the wall. `on`: "together" when it was opened from
        the phone's Together page, which it goes back to."""
        if not desk.looking(request):
            return desk.gone()
        member = desk.member(request)
        baby = theirs(child_id, member)
        if baby is None:
            return HTMLResponse("", status_code=404)
        back = {"back": "/wall/view/together", "back_label": "Back to Together"}
        shown = day_shown(stats, baby, day)
        return desk.sheet(
            request,
            "_view_baby.html",
            on=on,
            member=member,
            **shown,
            **(back if on == "together" else {}),
        )

    return router
