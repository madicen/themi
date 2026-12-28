"""VA11: getting ready for trips, set up on a page of its own.

The readiness list (house jobs by day, and packing) and the pet-sitter checklist (a list per
animal) are household settings stored a line an item (`TripsSettings.template`,
`sitter_list`). This page shows them as rows with a form under each, and writes the lines
itself, so nobody types a `|`. Everyone in the household can see it; changing it is for
admins, as for any household setting.
"""

from __future__ import annotations

from datetime import time, timedelta
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi import region
from themi.accounts import AccountsError
from themi.accounts.together import together
from themi.core import keys as core_keys
from themi.core.wording import and_list
from themi.web.kit import Kit
from themi_home import keys
from themi_home.groceries import CATEGORY as GROCERY_CATEGORY
from themi_home.groceries import EXECUTOR as GROCERY_EXECUTOR
from themi_home.groceries import list_summary
from themi_home.supplies import Supply
from themi_home.trip_template import (
    CHECK_WORDS,
    CHECKS,
    CONDITION_WORDS,
    NIGHTS,
    Item,
    condition_words,
    line_of,
    parse_item,
    parse_template,
)
from themi_home.trips import Trips, TripsSettings
from themi_home.trips import day_words as trip_day_words

PAGE = "/trips/setup"
TABS = ("jobs", "packing", "sitter")  # WS17
WHEN_CHOICES = (7, 5, 3, 2, 1, 0)  # days before leaving, as the job form offers them


def lines_with(lines: tuple[str, ...], at: int | None, line: str | None) -> tuple[str, ...]:
    """The lines with the one at `at` replaced by `line` (None: taken out), or `line` added
    at the end when `at` is None."""
    out = list(lines)
    if at is None:
        if line is not None:
            out.append(line)
    elif 0 <= at < len(out):
        if line is None:
            del out[at]
        else:
            out[at] = line
    return tuple(out)


def moved(lines: tuple[str, ...], at: int, by: int) -> tuple[str, ...]:
    out = list(lines)
    to = at + by
    if 0 <= at < len(out) and 0 <= to < len(out):
        out[at], out[to] = out[to], out[at]
    return tuple(out)


def sitter_rows(lines: tuple[str, ...]) -> list[tuple[str, list[tuple[int, str]]]]:
    """The sitter's list by animal, in the order the animals first come: (animal, [(line's
    index, item)])."""
    animals: dict[str, list[tuple[int, str]]] = {}
    for i, line in enumerate(lines):
        animal, _, what = (p.strip() for p in line.partition("|"))
        animals.setdefault(animal, []).append((i, what))
    return list(animals.items())


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def settings() -> TripsSettings:
        return app.store.household(TripsSettings)

    def back(anchor: str, message: str) -> Response:
        return kit.redirect(f"{PAGE}#{anchor}", message)

    def save(member: Any, anchor: str, done: str, **changes: Any) -> Response:
        try:
            app.store.save_household(member, TripsSettings, **changes)
        except AccountsError as exc:
            return back(anchor, f"Not saved: {exc}")
        return back(anchor, done)

    def conditions() -> list[tuple[str, str]]:
        """Every "only if" the house can work out now: the plain ones, the nights, and the
        ones a part of trips adds (the sani-solution, the granules, fridge food)."""
        ready = app.services.maybe(keys.trip_ready)
        known = set(ready.conditions) if ready is not None else set()
        plain = [r for r in CONDITION_WORDS if r in ("", "empty house", "sitter", "drive", "fly")]
        added = [r for r in CONDITION_WORDS if r in known] + sorted(known - set(CONDITION_WORDS))
        nights = [f"{n}+ nights" for n in NIGHTS]
        return [(r, condition_words(r)) for r in plain + nights + added]

    def who_choices() -> list[tuple[str, str]]:
        names = [m.name.split()[0] for m in app.store.list_members()]
        return [("either", together(app.store).heading), ("each", "Each of you")] + [
            (n.lower(), n) for n in names
        ]

    def who_words(who: str) -> str:
        return dict([*who_choices(), ("themi", "Themi checks")]).get(who, who.capitalize())

    def trips() -> Trips | None:
        return app.services.maybe(core_keys.trips)

    def next_trip() -> dict[str, Any] | None:
        """WS17: the trip coming up (or under way), and when getting ready starts."""
        found = trips()
        trip = found.current() if found is not None else None
        if found is None or trip is None:
            return None
        today = found.today()
        ready = trip.leaves_on - timedelta(days=found.ready_days())
        going = found.names(trip.going)
        return {
            "trip": trip,
            "leaves": trip_day_words(trip.leaves_on, today, dated=True),
            "back": trip_day_words(trip.back_on, today, dated=True),
            "ready": "now" if ready <= today else trip_day_words(ready, today, dated=True),
            "started": ready <= today,
            "going": and_list(going) if going else "",
        }

    def packers(packing: list[tuple[int, Item]]) -> list[tuple[str, list[str]]]:
        """WS17: each person's packing list: who's going on the next trip, else everyone."""
        found = trips()
        trip = found.current() if found is not None else None
        people = app.store.list_members()
        if trip is not None and trip.going:
            people = [m for m in people if m.id in trip.going]
        days = str(trip.days) if trip is not None else "[the trip's days]"
        return [
            (
                m.name,
                [
                    item.what.replace("{days}", days)
                    for _, item in packing
                    if item.who in ("each", "either") or item.who == m.name.split()[0].lower()
                ],
            )
            for m in people
        ]

    def lasting() -> list[dict[str, Any]]:
        """WS17: each supply a device reports, and whether it lasts the next trip."""
        found, supplies = trips(), app.services.maybe(keys.trip_supplies)
        trip = found.current() if found is not None else None
        if found is None or supplies is None:
            return []
        today = found.today()
        until = supplies.until(trip) if trip is not None else today + timedelta(days=7)
        return [
            {
                "supply": s,
                "lasts": s.lasts(today, until),
                "left": s.left_words(),
                "item": grocery_item(s),
            }
            for s in supplies.all()
        ]

    @router.post(f"{PAGE}/supplies/groceries")
    async def supply_to_groceries(request: Request) -> Response:
        """WS17: "Add it to groceries", staged like an item typed on Lists (its tier)."""
        session, form = await kit.checked(request)
        groceries = app.services.maybe(keys.groceries)
        name = " ".join(str(form.get("item", "")).split())[:80]
        to = f"{PAGE}?tab=sitter#lasting"
        if groceries is None or not name:
            return kit.redirect(to, "The grocery list isn't set up on this server.")
        if groceries.is_needed(name) or name in groceries.awaiting_approval():
            return kit.redirect(to, f"{name.capitalize()} is on the grocery list already.")
        outcome = await app.services.autonomy.stage(
            GROCERY_CATEGORY, session.member, list_summary([name]), {"items": [name]},
            GROCERY_EXECUTOR, requested=True,
        )  # fmt: skip
        return kit.redirect(to, outcome.message)

    @router.get(PAGE, response_class=HTMLResponse)
    def setup_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        current = settings()
        items = parse_template(current.template)
        jobs = [(i, item) for i, item in enumerate(items) if not item.packing]
        days = sorted({item.days_before or 0 for _, item in jobs}, reverse=True)
        sitter = sitter_rows(current.sitter_list)
        tab = request.query_params.get("tab", "jobs")
        packing = [(i, item) for i, item in enumerate(items) if item.packing]
        return kit.with_flash(
            request,
            "trip_setup.html",
            session,
            tab=tab if tab in TABS else "jobs",
            next_trip=next_trip(),  # WS17: the banner
            packers=packers(packing),  # WS17: each person's list, side by side
            lasting=lasting(),  # WS17: will it last?
            can_edit=session.member.is_admin,
            ready_days=current.ready_days,
            by_day=[
                (d, day_words(d), [(i, item) for i, item in jobs if item.days_before == d])
                for d in days
            ],
            packing=packing,
            jobs_count=len(jobs),
            who_choices=who_choices(),
            who_words=who_words,
            conditions=conditions(),
            condition_words=condition_words,
            checks=[(c, CHECK_WORDS[c]) for c in CHECKS],
            when_choices=[(d, day_words(d)) for d in WHEN_CHOICES],
            sitter=sitter,
            sitter_from=current.sitter_from,
            sitter_until=current.sitter_until,
            hours=[(h, hour_words(h)) for h in range(25)],
            ticks_itself=ticks_itself,
        )

    # ----- the readiness list -----------------------------------------------------------

    def job_line(form: dict[str, Any], packing: bool) -> str:
        what = " ".join(str(form.get("what", "")).split())
        if "|" in what:
            raise ValueError("an item can't have a | in it")
        if packing:
            who = str(form.get("who", "")).strip() or "each"
            return line_of(Item(what, who, None, "", ()))
        who = str(form.get("who", "")).strip() or "either"
        try:
            days = int(str(form.get("when", "1")))
        except ValueError as exc:
            raise ValueError("pick a day for it") from exc
        checks = tuple(c for c in CHECKS if form.get(f"check_{c}") == "on")
        only_if = str(form.get("only_if", "")).strip()
        return line_of(parse_item(line_of(Item(what, who, days, only_if, checks))))

    async def change_template(
        request: Request, at: int | None, *, packing: bool, delete: bool = False
    ) -> Response:
        session, form = await kit.checked(request, admin=True)
        anchor = "packing" if packing else "jobs"
        lines = settings().template
        if at is not None and not 0 <= at < len(lines):
            return back(anchor, "That item has gone already.")
        if delete:
            gone = parse_item(lines[at]).what if at is not None else ""
            return save(session.member, anchor, f"Took off {gone}.",
                        template=lines_with(lines, at, None))  # fmt: skip
        try:
            line = job_line(form, packing)
        except ValueError as exc:
            return back(anchor, f"Not saved: {exc}.")
        what = parse_item(line).what
        done = f"Saved {what}." if at is not None else f"Added {what}."
        return save(session.member, anchor, done, template=lines_with(lines, at, line))

    @router.post(f"{PAGE}/job")
    async def add_job(request: Request) -> Response:
        return await change_template(request, None, packing=False)

    @router.post(f"{PAGE}/packing")
    async def add_packing(request: Request) -> Response:
        return await change_template(request, None, packing=True)

    @router.post(PAGE + "/item/{at:int}")
    async def edit_item(request: Request, at: int) -> Response:
        lines = settings().template
        packing = 0 <= at < len(lines) and parse_item(lines[at]).packing
        return await change_template(request, at, packing=packing)

    @router.post(PAGE + "/item/{at:int}/delete")
    async def delete_item(request: Request, at: int) -> Response:
        lines = settings().template
        packing = 0 <= at < len(lines) and parse_item(lines[at]).packing
        return await change_template(request, at, packing=packing, delete=True)

    @router.post(PAGE + "/item/{at:int}/move")
    async def move_item(request: Request, at: int) -> Response:
        """Up or down among the items of its own day (or the packing list)."""
        session, form = await kit.checked(request, admin=True)
        lines = settings().template
        if not 0 <= at < len(lines):
            return back("jobs", "That item has gone already.")
        items = parse_template(lines)
        same = [i for i, item in enumerate(items) if item.days_before == items[at].days_before]
        place = same.index(at) + (-1 if form.get("to") == "up" else 1)
        anchor = "packing" if items[at].packing else "jobs"
        if not 0 <= place < len(same):
            return back(anchor, f"{items[at].what} is at the {'top' if place < 0 else 'end'}.")
        return save(session.member, anchor, f"Moved {items[at].what}.",
                    template=moved(lines, at, same[place] - at))  # fmt: skip

    # ----- the pet-sitter checklist -----------------------------------------------------

    def animal_of(form: dict[str, Any]) -> str:
        return " ".join(str(form.get("animal", "")).split()).replace("|", "")

    @router.post(f"{PAGE}/sitter")
    async def add_sitter_item(request: Request) -> Response:
        session, form = await kit.checked(request, admin=True)
        animal = animal_of(form)
        what = " ".join(str(form.get("what", "")).split()).replace("|", "")
        anchor = f"animal-{animal.lower()}"
        if not animal or not what:
            return back(anchor or "sitter", "Not saved: an item needs an animal and what to do.")
        lines = lines_with(settings().sitter_list, None, f"{animal} | {what}")
        return save(session.member, anchor, f"Added {what} for the {animal.lower()}.",
                    sitter_list=lines)  # fmt: skip

    @router.post(PAGE + "/sitter/{at:int}/delete")
    async def delete_sitter_item(request: Request, at: int) -> Response:
        session, _ = await kit.checked(request, admin=True)
        lines = settings().sitter_list
        if not 0 <= at < len(lines):
            return back("sitter", "That item has gone already.")
        animal, _, what = (p.strip() for p in lines[at].partition("|"))
        return save(session.member, f"animal-{animal.lower()}", f"Took off {what}.",
                    sitter_list=lines_with(lines, at, None))  # fmt: skip

    @router.post(PAGE + "/sitter/{at:int}/move")
    async def move_sitter_item(request: Request, at: int) -> Response:
        session, form = await kit.checked(request, admin=True)
        lines = settings().sitter_list
        if not 0 <= at < len(lines):
            return back("sitter", "That item has gone already.")
        animal = lines[at].partition("|")[0].strip()
        same = [i for i, line in enumerate(lines) if line.partition("|")[0].strip() == animal]
        place = same.index(at) + (-1 if form.get("to") == "up" else 1)
        if not 0 <= place < len(same):
            return back(f"animal-{animal.lower()}", "It's there already.")
        return save(session.member, f"animal-{animal.lower()}", "Moved.",
                    sitter_list=moved(lines, at, same[place] - at))  # fmt: skip

    @router.post(f"{PAGE}/animal")
    async def change_animal(request: Request) -> Response:
        """Rename an animal (`name`), or take it and its list off (`remove`)."""
        session, form = await kit.checked(request, admin=True)
        animal = animal_of(form)
        lines = settings().sitter_list
        mine = [i for i, line in enumerate(lines) if line.partition("|")[0].strip() == animal]
        if not mine:
            return back("sitter", "That animal isn't on the list.")
        if form.get("remove"):
            kept = tuple(line for i, line in enumerate(lines) if i not in mine)
            return save(session.member, "sitter", f"Took the {animal.lower()} off.",
                        sitter_list=kept)  # fmt: skip
        name = " ".join(str(form.get("name", "")).split()).replace("|", "")
        if not name:
            return back(f"animal-{animal.lower()}", "Not saved: the animal needs a name.")
        renamed = tuple(
            f"{name} | {line.partition('|')[2].strip()}" if i in mine else line
            for i, line in enumerate(lines)
        )
        return save(session.member, f"animal-{name.lower()}", f"Saved the {name.lower()}.",
                    sitter_list=renamed)  # fmt: skip

    return router


def day_words(days: int) -> str:
    return {0: "Leaving day", 1: "The day before"}.get(days, f"{days} days before")


def ticks_itself(what: str) -> str:
    """What ticks a sitter's item on its own (as `TripWall.confirmed` reads it), or ""."""
    words = what.lower()
    return "the feeders" if "feeder" in words else "the litter box" if "litter" in words else ""


def hour_words(hour: int) -> str:
    """8 → "8 am", 12 → "noon", 24 → "midnight"."""
    if hour in (0, 24):
        return "midnight"
    if hour == 12:
        return "noon"
    return region.clock(time(hour))


GROCERY_WORDS = {"sani-solution": "CatGenie sani-solution", "granules": "CatGenie granules"}


def grocery_item(supply: Supply) -> str:
    """WS17: what goes on the grocery list for a supply that won't last."""
    if supply.what in GROCERY_WORDS:
        return GROCERY_WORDS[supply.what]
    if supply.what == "food":
        return "cat food" if "cat" in supply.device.lower() else "pet food"
    return supply.what
