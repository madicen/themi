"""KB15: a baby's day and week as a page, for her guardians: hour by hour, the week, the
pediatrician's averages and what's worth knowing (`baby_stats`). The wall has the same over
itself (`baby_wall_pages`), opened from her card."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Child, Member
from themi.web.kit import Kit
from themi_home import keys
from themi_home.baby import BabyLogs
from themi_home.baby_pictures import send_asked
from themi_home.baby_stats import BabyStats, Shown

PAGE = "/children/baby"


def links(logs: BabyLogs, child: Child) -> list[tuple[str, str]]:
    """On her card on /children."""
    if child.id not in {b.id for b in logs.babies()}:
        return []
    return [(child.spoken("Her day and week"), f"{PAGE}?child={child.id}")]


def day_shown(stats: BabyStats, baby: Child, day: str) -> Shown:
    week = stats.week(baby)
    try:
        picked = week.of(date.fromisoformat(day))
    except ValueError:
        picked = week.days[-1]
    return {"week": week, "day": picked, "baby": baby}


def hers(stats: BabyStats | None, member: Member, child: int) -> Child | None:
    """Their baby with that number, or their first for 0."""
    babies = stats.logs.babies_of(member) if stats is not None else []
    return next((b for b in babies if b.id == child or not child), None)


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    @router.get(PAGE, response_class=HTMLResponse)
    def page(request: Request, child: int = 0, day: str = "") -> Response:
        session = kit.current(request)
        stats = kit.app.services.maybe(keys.baby_stats)
        baby = hers(stats, session.member, child)
        if stats is None or baby is None:
            if not child:  # nobody in the Baby stage: where it's turned on
                return kit.redirect("/children")
            return Response("Not found", status_code=404)
        return kit.with_flash(request, "baby_day.html", session, **day_shown(stats, baby, day))

    @router.post(PAGE)
    async def send(request: Request) -> Response:
        """KB16: "Send me this as a picture"."""
        session, form = await kit.checked(request)
        stats = kit.app.services.maybe(keys.baby_stats)
        child, day = str(form.get("child", "")), str(form.get("day", ""))
        baby = hers(stats, session.member, int(child) if child.isdigit() else -1)
        if stats is None or baby is None:
            return Response("Not found", status_code=404)
        shown = day_shown(stats, baby, day)
        said = await send_asked(kit.app.services, shown, str(form.get("which", "")), session.member)
        return kit.redirect(f"{PAGE}?child={baby.id}&day={shown['day'].day}", said)

    return router
