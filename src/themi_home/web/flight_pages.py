"""FL1: the Flights page on More: the flights Themi is following, who flies on them, and the
AirLabs calls this month. The key itself is the module's setting (encrypted, on its Modules
page, linked from here). Anyone in the household can change a traveller's habits or stop
following a flight.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from themi.connectors.flights.adsb import DAY_LIMIT
from themi.web.kit import Kit
from themi_home import keys
from themi_home.flight_book import MONTH_LIMIT, Flight, Flights, spaced
from themi_home.flight_follow import FlightWords
from themi_home.trips import day_words

PAGE = "/flights"
USE_WORDS = {"pickup": "Picking up", "dropoff": "Dropping off", "ours": "Flying"}
PRONOUNS = (("she", "she/her"), ("he", "he/him"), ("they", "they/them"))


def routes(kit: Kit) -> APIRouter:
    router = APIRouter()
    app = kit.app

    def flights() -> Flights:
        found = app.services.maybe(keys.flights)
        assert found is not None
        return found

    def row(flight: Flight) -> dict[str, Any]:
        f = flights()
        words = FlightWords(f)
        driver = f.driver(flight)
        reading = flight.reading
        return {
            "f": flight,
            "title": f"{USE_WORDS[flight.use]} {words.who(flight)} · {spaced(flight.number)}",
            "day": day_words(flight.day, f.today(), dated=True),
            "route": words.route(reading),
            "driver": driver.name if driver and flight.use != "ours" else "",
            "time": words.first_time(flight),
            "read": words.clock(flight.read_at) if flight.read_at else "",
            "codeshare": spaced(flight.operating) if flight.codeshare else "",
        }

    def learned() -> list[dict[str, str]]:
        """FL8: each time kept, and where it came from."""
        from themi_home.flight_learn import WHATS, FlightLearning

        learning = app.services.maybe(FlightLearning)
        if learning is None:
            return []
        found = []
        for t in learning.shown():
            source = {
                "said": f"Said by {t.said_by}" if t.said_by else "Said",
                "learned": f"Learned: the middle of the last {min(t.seen, 5)} of {t.seen}",
                "seen": f"Seen {t.seen} {'time' if t.seen == 1 else 'times'}; used after 3",
            }[t.source]
            found.append({
                "what": WHATS.get(t.what, t.what),
                "where": learning.place_words(t.place),
                "minutes": f"{t.minutes} min" if t.minutes else "not yet",
                "source": source,
            })  # fmt: skip
        return found

    @router.get(PAGE, response_class=HTMLResponse)
    def flights_page(request: Request) -> HTMLResponse:
        session = kit.current(request)
        f = flights()
        return kit.with_flash(
            request,
            "flights.html",
            session,
            flights=[row(x) for x in f.watching()],
            travellers=f.travellers(),
            pronouns=PRONOUNS,
            used=f.calls.used(),
            limit=MONTH_LIMIT,
            has_source=f.source is not None,
            learned=learned(),
            adsb_used=app.services.usage.today("adsb.calls").count if app.services.usage else 0,
            adsb_limit=DAY_LIMIT,
        )

    @router.post(PAGE + "/{flight_id:int}/off")
    async def stop_following(request: Request, flight_id: int) -> Response:
        await kit.checked(request)
        flight = flights().get(flight_id)
        if flight is None or not flight.watching:
            return kit.redirect(PAGE, "That flight isn't followed any more.")
        flights().change(flight, status="off")
        follow = app.services.maybe(keys.flight_follow)
        if follow is not None:
            await follow.changed(flights().get(flight_id) or flight)
        return kit.redirect(PAGE, f"Stopped following {spaced(flight.number)}.")

    @router.post(PAGE + "/travellers/{traveller_id:int}")
    async def change_traveller(request: Request, traveller_id: int) -> Response:
        _, form = await kit.checked(request)
        traveller = flights().traveller(traveller_id)
        if traveller is None:
            return kit.redirect(PAGE, "That traveller isn't here any more.")
        values: dict[str, Any] = {
            "checks_bag": form.get("checks_bag") == "on",
            "assistance": form.get("assistance") == "on",
            "global_entry": form.get("global_entry") == "on",
            "precheck": form.get("precheck") == "on",
        }
        if traveller.guest and str(form.get("pronouns") or "") in dict(PRONOUNS):
            values["pronouns"] = str(form["pronouns"])
        flights().change_traveller(traveller, **values)
        return kit.redirect(PAGE, f"Saved {traveller.name}.")

    return router
