"""The Usage page (UC5; the Themi Usage Plan's "Limits" and "Where it shows").

`/admin/usage`, for admins: the usage card as SVG in the page, then each meter with its
last 30 days and the limit in use, where that limit came from, and a form to set the
household's own in its place (or go back to the module's). A module's limit checked more
than six months ago is marked "check this".

WS20: four tiles on top (closest to its limit, needs a look, AI calls today, the busiest
day), each group a table with bars for today and the month against the limit (amber from
80%), a filter (All, Getting close, Needs a look), the limit set in place, and the slow
background jobs folded away.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from markupsafe import Markup

from themi.scheduler import Scheduler
from themi.standard.usage_card import (
    UsageCard,
    backend_labels,
    collect,
    number,
    usage_svg,
)
from themi.usage import GROUPS, Limit, Meter, UsageBook
from themi.web.kit import Kit

STALE_MONTHS = 6
CLOSE = 0.8  # amber from here: "Getting close"
FILTERS = (("all", "All"), ("close", "Getting close"), ("look", "Needs a look"))


@dataclass(frozen=True)
class MeterView:
    key: str
    label: str
    group: str
    module: str
    unit: str
    today: str
    month: str
    days: str  # the last 30 days' total
    busiest: str
    limit: Limit | None
    stale: bool
    used: bool  # this month
    today_value: float = 0
    month_value: float = 0
    measure: str = "count"

    @property
    def day_share(self) -> float | None:
        """Today against the daily limit (0 to 1 and past it); None without one."""
        if self.limit is None or not self.limit.per_day:
            return None
        return self.today_value / self.limit.per_day

    @property
    def month_share(self) -> float | None:
        if self.limit is None or not self.limit.per_month:
            return None
        return self.month_value / self.limit.per_month

    @property
    def share(self) -> float | None:
        """The nearer of the two to its limit."""
        shares = [x for x in (self.day_share, self.month_share) if x is not None]
        return max(shares) if shares else None

    @property
    def close(self) -> bool:
        return self.share is not None and self.share >= CLOSE

    @property
    def requests(self) -> bool:
        """An AI service's calls (not its pictures or neurons): for the AI calls tile."""
        return self.group == "AI" and self.unit == "requests"

    @property
    def line(self) -> str:
        """For its row while it's closed: what's used today, and the limit."""
        said = f"{self.today} today" if self.used else "Not used this month"
        return f"{said} · {self.limit_words}"

    @property
    def limit_words(self) -> str:
        if self.limit is None:
            return "No limit known"
        parts = []
        if self.limit.per_day is not None:
            parts.append(f"{number(self.limit.per_day)} a day")
        if self.limit.per_month is not None:
            parts.append(f"{number(self.limit.per_month)} a month")
        return ", ".join(parts)

    @property
    def source_words(self) -> str:
        limit = self.limit
        if limit is None:
            return ""
        if limit.overridden:
            return f"Set by {limit.set_by}"
        bits = [b for b in (limit.source, f"checked {limit.checked}" if limit.checked else "") if b]
        return "From the module: " + ", ".join(bits) if bits else "From the module"


def stale(checked: str, today: date) -> bool:
    """A "YYYY-MM" more than six months before today."""
    try:
        year, month = (int(p) for p in checked.split("-")[:2])
    except ValueError:
        return False
    return (today.year - year) * 12 + (today.month - month) > STALE_MONTHS


def meter_views(usage: UsageBook) -> list[MeterView]:
    order = {name: i for i, name in enumerate(GROUPS)}
    views = []
    meters: list[Meter] = sorted(
        usage.meters.values(), key=lambda m: (order.get(m.group, 99), m.order, m.label)
    )
    for meter in meters:
        amount = meter.measure == "amount"

        def value(t: Any, amount: bool = amount) -> float:
            return t.amount if amount else t.count

        days = [value(t) for _, t in usage.days(meter.key, 30)]
        limit = usage.limit_for(meter.key)
        views.append(
            MeterView(
                key=meter.key,
                label=meter.label,
                group=meter.group,
                module=meter.module,
                unit=meter.unit,
                today=number(value(usage.today(meter.key))),
                month=number(value(usage.month(meter.key))),
                days=number(sum(days)),
                busiest=number(max(days) if days else 0),
                limit=limit,
                used=bool(value(usage.month(meter.key))),
                today_value=value(usage.today(meter.key)),
                month_value=value(usage.month(meter.key)),
                measure=meter.measure,
                stale=bool(
                    limit and not limit.overridden and limit.checked
                    and stale(limit.checked, usage.day(meter.key))
                ),
            )
        )  # fmt: skip
    return views


def shown(views: list[MeterView], show: str) -> list[MeterView]:
    """WS20's filter: all, those getting close to a limit, those whose limit needs a look."""
    if show == "close":
        return [v for v in views if v.close]
    if show == "look":
        return [v for v in views if v.stale]
    return views


@dataclass(frozen=True)
class Tile:
    name: str
    big: str
    line: str
    warn: bool = False


def percent(share: float) -> str:
    return "Under 1%" if 0 < share < 0.01 else f"{int(share * 100)}%"


def tiles(usage: UsageBook, views: list[MeterView]) -> list[Tile]:
    """WS20: what's closest to its limit, which limits need a look, the AI's calls today,
    and the busiest day for them in the last 30."""
    found: list[Tile] = []
    limited = [v for v in views if v.share]
    if limited:
        top = max(limited, key=lambda v: v.share or 0)
        assert top.share is not None
        which = "today's" if top.share == top.day_share else "this month's"
        found.append(
            Tile("Closest to its limit", percent(top.share), f"{top.label}, of {which}",
                 warn=top.close)
        )  # fmt: skip
    else:
        found.append(Tile("Closest to its limit", "None", "Nothing used near a limit"))
    look = [v for v in views if v.stale]
    found.append(
        Tile(
            "Needs a look",
            str(len(look)),
            ", ".join(v.label for v in look[:2]) + (" and more" if len(look) > 2 else "")
            if look
            else "Every limit was checked lately",
            warn=bool(look),
        )
    )
    ai = [v for v in views if v.requests]
    found.append(Tile("AI calls", number(sum(v.today_value for v in ai)), "today, all AI services"))
    by_day: dict[date, float] = {}
    for v in ai:
        for day, totals in usage.days(v.key, 30):
            by_day[day] = by_day.get(day, 0) + totals.count
    busiest = max(by_day.items(), key=lambda kv: (kv[1], kv[0])) if by_day else None
    if busiest and busiest[1]:
        day, calls = busiest
        found.append(
            Tile("Busiest day", f"{day:%a} {day.day} {day:%b}", f"{number(calls)} AI calls")
        )
    else:
        found.append(Tile("Busiest day", "None", "No AI calls in the last 30 days"))
    return found


def meter_groups(views: list[MeterView]) -> list[tuple[str, list[MeterView]]]:
    """ST4: each kind of service under a heading, the ones used this month first."""
    under: dict[str, list[MeterView]] = {}
    for view in views:
        under.setdefault(view.group, []).append(view)
    return [(name, sorted(rows, key=lambda v: not v.used)) for name, rows in under.items()]


@dataclass(frozen=True)
class JobView:
    """AR3: one of the background jobs that took longest, in words."""

    name: str
    longest: str
    last: str
    runs: int
    stopped: int


def seconds(value: float) -> str:
    if value < 1:
        return "under a second"
    if value < 90:
        return f"{value:.0f} second{'' if round(value) == 1 else 's'}"
    return f"{value / 60:.0f} minutes"


def job_views(scheduler: Scheduler | None) -> list[JobView]:
    """The slowest since Themi started, leaving out those nobody would notice."""
    if scheduler is None:
        return []
    return [
        JobView(t.name, seconds(t.longest), seconds(t.last), t.runs, t.stopped)
        for t in scheduler.slowest()
        if t.longest >= 1 or t.stopped
    ]


def _number(raw: object) -> float | None:
    """A limit from the form: blank is none; anything else a whole number, not negative."""
    text = str(raw or "").replace(",", "").strip()
    if not text:
        return None
    value = float(text)
    if value < 0 or value != int(value):
        raise ValueError(text)
    return value


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    @router.get("/admin/usage", response_class=HTMLResponse)
    def usage_page(request: Request) -> HTMLResponse:
        session = kit.admin(request)
        usage = app.services.usage
        from themi.standard.drawings import DrawingsPreferences

        theme = app.store.preferences(session.member.id, DrawingsPreferences).picture_theme
        data = collect(usage, backend_labels(app.services))
        # The template escaped every word from data; the SVG is Themi's own markup.
        card = Markup(usage_svg(data, theme))
        views = meter_views(usage)
        show = request.query_params.get("show", "all")
        show = show if show in dict(FILTERS) else "all"
        return kit.with_flash(
            request,
            "usage.html",
            session,
            card=card,
            tiles=tiles(usage, views),
            groups=meter_groups(shown(views, show)),
            show=show,
            filters=[(key, words, len(shown(views, key))) for key, words in FILTERS],
            jobs=job_views(app.scheduler),
        )

    @router.post("/admin/usage/{key}/limit")
    async def set_limit(request: Request, key: str) -> Response:
        session, form = await kit.checked(request, admin=True)
        usage = app.services.usage
        meter = usage.meters.get(key)
        if meter is None:
            return kit.page(request, "message.html", 404, title="Not found", body="")
        back = f"/admin/usage#meter-{key}"
        if form.get("clear"):
            usage.clear_limit(key)
            return kit.redirect(
                f"/admin/usage#meter-{key}", f"{meter.label}: back to the module's limit."
            )
        try:
            per_day, per_month = _number(form.get("per_day")), _number(form.get("per_month"))
        except ValueError:
            return kit.redirect(back, "A limit is a whole number, or blank.")
        if per_day is None and per_month is None:
            return kit.redirect(
                f"/admin/usage#meter-{key}",
                "Give a daily or monthly limit, or go back to the module's.",
            )
        usage.set_limit(key, per_day=per_day, per_month=per_month, set_by=session.member.name)
        return kit.redirect(
            f"/admin/usage#meter-{key}", f"{meter.label}: the household's limit is saved."
        )

    return router


__all__ = ["UsageCard", "routes"]
