"""HH18 to HH22: whose days a child's are (`/children/days`, for their guardians, linked with the
other home or not), the wall's line about where they are, the private page for a parent with no
Themi (`/other-home/{token}`), and a guardian's copy of all that's kept."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from themi import clock
from themi.accounts import Child, Member
from themi.migration.moves import registry
from themi.modules.wall import WallPart
from themi.web.kit import Kit
from themi_home import keys
from themi_home.two_homes import DAYS_PAGE, TwoHomes
from themi_home.two_homes_days import HAND, PATTERNS, THIRD, cycle_of, day_words
from themi_home.two_homes_entries import SCHOOL, at_time
from themi_home.two_homes_export import ChildExport
from themi_home.two_homes_talk import day_lines
from themi_home.two_homes_wire import HomesError

SHOWN = 42  # six weeks of days
PICKS = 14
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def wall_part(homes: TwoHomes) -> WallPart:
    """HH18: where a child is and until when, a line under Themi's note."""

    def lines(asked: Any) -> tuple[tuple[str, str], ...]:
        found = []
        for child in homes.children.children():
            link = homes.linked(child.id)
            if link is not None and not homes.shown_at_home(link):
                continue
            if words := homes.days.now_words(child):
                found.append((child.called, words))
        return tuple(found)

    return WallPart(
        "two_homes", order=20, template="wall/_two_homes.html", card=lines, under_note=True
    )


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()

    def homes() -> TwoHomes:
        return kit.app.services.get(keys.two_homes)

    def home_id(child_id: int, said: str) -> str:
        days = homes().days
        return {"here": days.here, "there": days.there(child_id), THIRD: THIRD}[said]

    def pattern(me: Member, child_id: int, form: dict[str, str]) -> None:
        third = form.get("third", "").strip()
        first, second = "here", "there"
        if form.get("first") == "there":
            first, second = second, first
        order = [home_id(child_id, h) for h in (first, second)]
        kind = form["pattern"]
        if third and kind == "weeks":
            order.append(THIRD)
        picked = [home_id(child_id, form.get(f"pick{n}", "here")) for n in range(PICKS)]
        body = {
            "pattern": kind, "starts": form["starts"], "at": form["at"],
            "place": form.get("place", ""),
            "cycle": cycle_of(kind, order, picked) if kind in PATTERNS else [],
            "names": {THIRD: third} if third else {},
        }  # fmt: skip
        homes().days.suggest(me, child_id, "pattern", body)

    def swap(me: Member, child_id: int, form: dict[str, str]) -> None:
        first = date.fromisoformat(form["first"])
        if first < clock.now().astimezone(homes().days.zone()).date():
            raise HomesError("That day has passed.")
        homes().days.suggest(
            me, child_id, "swap",
            {
                "first": form["first"], "last": form.get("last") or form["first"],
                "home": home_id(child_id, form["home"]), "at": form.get("at", ""),
                "place": form.get("place", ""),
            },
        )  # fmt: skip

    def holiday(me: Member, child_id: int, form: dict[str, str]) -> None:
        turns = {
            "here": ["here"], "there": ["there"], "turns_here": ["here", "there"],
            "turns_there": ["there", "here"],
        }[form["whose"]]  # fmt: skip
        nth = int(form.get("nth") or 0)
        year = clock.now().astimezone(homes().days.zone()).year
        homes().days.suggest(
            me, child_id, "holiday",
            {
                "title": form["title"], "month": form["month"], "nth": nth,
                "day": form["weekday"] if nth else form["day"], "days": form.get("days") or 1,
                "homes": [home_id(child_id, h) for h in turns], "at": form.get("at", ""),
                "since": form.get("since") or year, "place": form.get("place", ""),
            },
        )  # fmt: skip

    def change_days(me: Member, child_id: int, action: str, form: dict[str, str]) -> str:
        days, schedule = homes().days, homes().schedule
        linked = homes().linked(child_id) is not None
        asked = "Suggested. It counts once the other home says yes." if linked else "Saved."
        if action in ("pattern", "swap", "holiday"):
            {"pattern": pattern, "swap": swap, "holiday": holiday}[action](me, child_id, form)
            return asked
        if action in ("yes", "no"):
            return days.answer(me, int(form["row"]), action == "yes")
        if action == "withdraw":
            days.withdraw(me, int(form["row"]))
            return "Taken back." if linked else "Taken away."
        if action == "along":
            homes().handovers.set_along(me, child_id, form.get("items", ""))
            return "Saved."
        if action == "add":
            starts = at_time(form["day"], form["at"], days.zone())
            ends = at_time(form["day"], form["until"], days.zone()) if form.get("until") else None
            schedule.add(me, child_id, form["title"], form.get("place", ""), starts, ends)
            return "Added, in both homes."
        if action == "remove":
            schedule.remove(me, child_id, form["uid"])
            return "Taken away, in both homes."
        if action == "suggest_time":
            schedule.suggest(
                me, child_id, form["uid"], at_time(form["day"], form["at"], days.zone())
            )
            return "Suggested."
        if action == "end_card":
            homes().cards.stop(me, child_id)
            return "Ended. That link doesn't open any more."
        raise HomesError("That isn't something this page does.")

    def shown(me: Member, child: Child) -> dict[str, Any]:
        found, days, now = homes(), homes().days, clock.now()
        today, link = now.astimezone(days.zone()).date(), found.linked(child.id)
        coming = [
            d for kind in ("pattern", "swap") for d in days.agreed(child.id, kind)
            if kind == "pattern" or d.body["last"] >= today.isoformat()
        ]  # fmt: skip
        current = days.pattern(child.id, today)
        patterns = [
            d for d in coming
            if d.kind != "pattern" or d == current or d.body["starts"] > today.isoformat()
        ]  # fmt: skip
        entries = (
            found.schedule.between(child.id, now, now + timedelta(days=SHOWN))
            if link is not None
            else [e for e in found.schedule.own(child.id) if e.kind != SCHOOL]
        )
        return {
            "link": link, "now_words": days.now_words(child), "today": today.isoformat(),
            "lines": day_lines(found, child, SHOWN), "waiting": days.waiting(child.id),
            "agreed": patterns + days.agreed(child.id, "holiday"), "said": days.said,
            "patterns": PATTERNS, "hand": HAND, "picks": range(PICKS), "entries": entries,
            "when": found.schedule.when, "weekdays": WEEKDAYS, "year": today.year,
            "months": [f"{date(2024, m, 1):%B}" for m in range(1, 13)],
            "along": "\n".join(found.handovers.along(child.id)),
            "has_card": found.cards.on(child.id), "day_words": day_words,
        }  # fmt: skip

    def page_for(request: Request, session: Any, child_id: int, card: str = "") -> Response:
        theirs = homes().children.children_of(session.member.id)
        chosen = next((c for c in theirs if c.id == child_id), theirs[0] if theirs else None)
        return kit.with_flash(
            request, "two_homes_days.html", session, page=DAYS_PAGE, kids=theirs, child=chosen,
            card_url=card, **(shown(session.member, chosen) if chosen else {}),
        )  # fmt: skip

    @router.get(DAYS_PAGE, response_class=HTMLResponse)
    def days_page(request: Request, child: int = 0) -> Response:
        return page_for(request, kit.current(request), child)

    @router.post(DAYS_PAGE)
    async def change(request: Request) -> Response:
        session, form = await kit.checked(request)
        back, said = DAYS_PAGE, None
        try:
            child_id, action = int(form.get("child") or 0), str(form.get("action", ""))
            back = f"{DAYS_PAGE}?child={child_id}"
            if action == "card":  # its link is shown this once, and never in an address here
                token = homes().cards.make(session.member, child_id)
                return page_for(request, session, child_id, homes().cards.url(token))
            values = {k: str(v) for k, v in form.items()}
            said = change_days(session.member, child_id, action, values)
        except KeyError:
            said = "Something's missing. Fill it in and try again."
        except (HomesError, PermissionError) as exc:
            said = str(exc)
        except ValueError:
            said = "Check the dates and the time."
        return kit.redirect(back, said)

    @router.get(f"{DAYS_PAGE}/copy")
    def copy(request: Request, child: int = 0) -> Response:
        """HH22: a guardian's copy of all that's kept about a child."""
        me = kit.current(request).member
        found = next((c for c in homes().children.children_of(me.id) if c.id == child), None)
        if found is None:
            return PlainTextResponse("That isn't yours to see.", status_code=403)
        store = homes().store
        text = ChildExport(store.db, store.cipher, registry()).text(found)
        name = re.sub(r"[^A-Za-z0-9]+", "-", found.name).strip("-").lower() or "child"
        return PlainTextResponse(
            text,
            headers={
                "Content-Disposition": f'attachment; filename="{name}-themi.txt"',
                "Cache-Control": "no-store",
            },
        )

    # ----- the other parent's page --------------------------------------------------------

    def theirs(request: Request, token: str, **more: Any) -> Response:
        cards = homes().cards
        child = cards.live(token)
        response = kit.page(
            request, "other_home.html", status=200 if child else 410, token=token if child else "",
            card=cards.card(child) if child else None, **more,
        )  # fmt: skip
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Robots-Tag"] = "noindex"
        response.headers["Cache-Control"] = "no-store"
        return response

    @router.get("/other-home/{token}", response_class=HTMLResponse)
    def other_home(request: Request, token: str, logged: int = 0) -> Response:
        return theirs(request, token, logged=logged)

    @router.post("/other-home/{token}", response_class=HTMLResponse)
    async def log_there(request: Request, token: str) -> Response:
        cards = homes().cards
        child, form = cards.live(token), await request.form()
        if child is None:
            return theirs(request, token)
        try:
            medicine, said = int(str(form.get("medicine") or 0)), str(form.get("at") or "")
            at = cards.at(said)
            if not await cards.give(child, medicine, at, str(form.get("seen") or "")):
                words, key = cards.asks(child, medicine, at)
                ask = {"words": words, "seen": key, "medicine": medicine, "at": said}
                return theirs(request, token, ask=ask)
        except HomesError as exc:
            return theirs(request, token, problem=str(exc))
        except ValueError:
            return theirs(request, token, problem="Which medicine?")
        return RedirectResponse(f"/other-home/{token}?logged=1", status_code=303)

    return router
