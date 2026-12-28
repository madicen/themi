"""KB15: a baby's day and week as a page, for her guardians: hour by hour, the week, the
pediatrician's averages and what's worth knowing (`baby_stats`). The wall has the same over
itself (`baby_wall_pages`), opened from her card."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.accounts import Child
from themi.web.kit import Kit
from themi_home import keys
from themi_home.baby import BabyLogs
from themi_home.baby_stats import BabyStats

PAGE = "/children/baby"


def links(logs: BabyLogs, child: Child) -> list[tuple[str, str]]:
    """On her card on /children."""
    if child.id not in {b.id for b in logs.babies()}:
        return []
    return [(child.spoken("Her day and week"), f"{PAGE}?child={child.id}")]


def day_shown(stats: BabyStats, baby: Child, day: str) -> dict[str, Any]:
    """What `_baby_week.html` draws: the week, and the day of it that was picked."""
    week = stats.week(baby)
    try:
        picked = week.of(date.fromisoformat(day))
    except ValueError:
        picked = week.days[-1]
    return {"week": week, "day": picked, "baby": baby}


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    @router.get(PAGE, response_class=HTMLResponse)
    def page(request: Request, child: int = 0, day: str = "") -> Response:
        session = kit.current(request)
        stats = kit.app.services.maybe(keys.baby_stats)
        babies = stats.logs.babies_of(session.member) if stats is not None else []
        baby = next((b for b in babies if b.id == child or not child), None)
        if stats is None or baby is None:
            return Response("Not found", status_code=404)
        return kit.with_flash(request, "baby_day.html", session, **day_shown(stats, baby, day))

    return router
