"""VA8: a trip from the calendar, and the weather where they're going.

- An all-day event at a place, a night or more, on someone's calendar in the next 60 days
  (as `mark_away` reads one) is offered once as a trip: [Make it a trip] [No thanks]. A tap
  makes it with the people whose calendars have it. Asked once per event, whatever the
  answer.
- Where they're going is found once (the travel module's geocoder) when getting ready
  starts, and its forecast fetched once a day from then until they're back.
- While away, the morning message's weather line is the destination's ("In La Honda: rain
  likely from about 2 pm..."), never home's, and the trip's line says how home is: "All
  quiet at home." or what's waiting.
- Once the forecast reaches the trip: weather items for the packing list, offered once
  (cold nights, rain, heat).
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from themi import clock
from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import held_by
from themi.channels.outbox import Priority
from themi.connectors.weather import Forecast
from themi.core.services import Services
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.trip_ready import TripReady
from themi_home.trips import Trip, Trips, day_words

log = logging.getLogger(__name__)

KIND = "trip_ready"
BUTTON = "trip_offer"
LOOK_AHEAD = timedelta(days=60)
COLD_F = 50.0
HOT_F = 85.0
WET = 50  # % chance


class TripOutside:
    def __init__(self, services: Services, trips: Trips, ready: TripReady) -> None:
        self.services = services
        self.trips = trips
        self.ready = ready
        self.db = services.store.db

    def install(self) -> None:
        self.trips.on_tick.append(self.tick)
        self.trips.weather_lines.append(self.weather_line)
        self.trips.morning_lines.append(self.home_line)
        self.services.button_handlers[BUTTON] = self.on_button

    # ----- the calendar's offer ----------------------------------------------------------

    async def offer(self) -> int:
        """Hourly: offer each new all-day event at a place as a trip, once."""
        reader = self.services.maybe(keys.calendars)
        if reader is None:
            return 0
        now = clock.now()
        tz = self.trips.tz()
        found: dict[str, dict[str, Any]] = {}
        for member in self.services.store.list_members():
            for entry in reader.entries(member, now, now + LOOK_AHEAD):
                if not entry.all_day or not entry.location or entry.video or entry.source:
                    continue
                if not entry.plans:
                    continue  # IN10a: a school's break isn't their trip
                leaves_on = entry.starts_at.astimezone(tz).date()
                back_on = (entry.ends_at.astimezone(tz) - timedelta(seconds=1)).date()
                if back_on <= leaves_on or leaves_on < self.trips.today():
                    continue  # a single day out isn't a trip
                key = f"{entry.title.strip().lower()}|{leaves_on.isoformat()}"
                seen = found.setdefault(key, {
                    "member": member, "title": entry.title.strip(), "location": entry.location,
                    "leaves_on": leaves_on, "back_on": back_on, "going": [],
                })  # fmt: skip
                if member.id not in seen["going"]:
                    seen["going"].append(member.id)
        sent = 0
        for key, event in found.items():
            if self.db.one("SELECT 1 FROM trip_offers WHERE key = ?", (key,)) is not None:
                continue
            if self.trips.overlapping(event["leaves_on"], event["back_on"]):
                continue
            self.db.execute(
                "INSERT INTO trip_offers (key, member_id, title, location, leaves_on, back_on, "
                "going, offered_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (key, event["member"].id, event["title"], event["location"],
                 event["leaves_on"].isoformat(), event["back_on"].isoformat(),
                 json.dumps(event["going"]), to_utc_iso(now)),
            )  # fmt: skip
            await self._send_offer(key, event)
            sent += 1
        return sent

    async def _send_offer(self, key: str, event: dict[str, Any]) -> None:
        today = self.trips.today()
        leaves = day_words(event["leaves_on"], today, dated=True)
        back = day_words(event["back_on"], today, dated=True)
        text = (
            f'"{event["title"]}" at {event["location"]} is on your calendar, {leaves} to '
            f"{back}. Make it a trip, so I can help get the house ready?"
        )
        await self.services.outbox.send(
            event["member"],
            text,
            priority=Priority.NORMAL,
            kind=KIND,
            buttons=[
                Button("Make it a trip", BUTTON, {"offer": key, "answer": "yes"}),
                Button("No thanks", BUTTON, {"offer": key, "answer": "no"}),
            ],
            dedupe_key=f"trip-offer-{key}",
        )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        key = str(event.button.payload.get("offer") or "")
        answer = str(event.button.payload.get("answer") or "")
        row = self.db.one("SELECT * FROM trip_offers WHERE key = ?", (key,))
        if row is None or row["answer"] is not None:
            await self._reply(event.member, "That one's already answered.")
            return
        self.db.execute("UPDATE trip_offers SET answer = ? WHERE key = ?", (answer, key))
        if answer != "yes":
            await self._reply(event.member, "Okay, I'll leave it as a calendar event.")
            return
        leaves_on, back_on = (
            date.fromisoformat(row["leaves_on"]),
            date.fromisoformat(row["back_on"]),
        )
        if clash := self.trips.overlapping(leaves_on, back_on):
            await self._reply(event.member, f"That overlaps {clash[0].name}, so I left it.")
            return
        ids = set(json.loads(row["going"]))
        going = [m for m in self.services.store.list_members() if m.id in ids]
        trip = self.trips.make(
            event.member, leaves_on, back_on, going, name=row["title"],
            destination=row["location"],
        )  # fmt: skip
        await self.trips.changed(trip)
        await self._reply(event.member, f"Made it a trip. {self.trips.describe(trip)}")

    async def _reply(self, member: Member, text: str) -> None:
        await self.services.outbox.send(member, text, priority=Priority.REPLY, kind=KIND)

    # ----- the forecast there ------------------------------------------------------------

    async def tick(self, trip: Trip, now: datetime) -> None:
        if not trip.destination or self.trips.phase(trip, now) not in (
            "getting_ready", "leaving", "away"
        ):  # fmt: skip
            return
        today = self.trips.today()
        row = self.db.one("SELECT * FROM trip_places WHERE trip_id = ?", (trip.id,))
        if row is not None and row["fetched_on"] == today.isoformat():
            return
        if row is None:
            place = await self._geocode(trip.destination)
            self.db.execute(
                "INSERT INTO trip_places (trip_id, lat, lon) VALUES (?, ?, ?)",
                (trip.id, place[0] if place else None, place[1] if place else None),
            )
            row = self.db.one("SELECT * FROM trip_places WHERE trip_id = ?", (trip.id,))
        assert row is not None
        if row["lat"] is None:
            return  # not found: no weather there
        forecast = await self._forecast(float(row["lat"]), float(row["lon"]))
        self.db.execute(
            "UPDATE trip_places SET fetched_on = ?, forecast = COALESCE(?, forecast) "
            "WHERE trip_id = ?",
            (today.isoformat(), json.dumps(forecast.to_json()) if forecast else None, trip.id),
        )
        if (
            forecast is not None
            and forecast.day(trip.leaves_on) is not None
            and self.weather_items(trip)
            and self.trips.done_once(trip, "packing-weather")
        ):
            await self._offer_weather(trip)

    async def _geocode(self, address: str) -> tuple[float, float] | None:
        travel = self.services.maybe(keys.travel)
        if travel is None:
            return None
        try:
            place = await travel.client.geocode(address)
        except Exception:
            log.warning("Couldn't find the trip's place")
            return None
        return (place.lat, place.lon) if place else None

    async def _forecast(self, lat: float, lon: float) -> Forecast | None:
        weather = self.services.maybe(keys.weather)
        if weather is None:
            return None
        try:
            return await weather.source.forecast(lat, lon, self.trips.tz().key)
        except Exception:
            log.warning("The trip's forecast didn't come")
            return None

    def forecast(self, trip: Trip) -> Forecast | None:
        row = self.db.one("SELECT forecast FROM trip_places WHERE trip_id = ?", (trip.id,))
        if row is None or not row["forecast"]:
            return None
        return Forecast.from_json(json.loads(row["forecast"]))

    def place_name(self, trip: Trip) -> str:
        return trip.destination.split(",")[0].strip()

    def weather_line(self, member: Member, start: datetime) -> str | None:
        trip = self.trips.away(member, start)
        if trip is None:
            return None
        weather = self.services.maybe(keys.weather)
        forecast = self.forecast(trip)
        if weather is None or forecast is None:
            return ""
        from themi.standard.weather import DAY_ENDS, noteworthy

        local = start.astimezone(self.trips.tz())
        end = datetime.combine(local.date(), DAY_ENDS, self.trips.tz())
        if local >= end:
            return ""
        line = noteworthy(forecast, local, end, weather.settings)
        return f"In {self.place_name(trip)}: {line[:1].lower()}{line[1:]}" if line else ""

    # ----- packing for the weather -------------------------------------------------------

    def weather_items(self, trip: Trip) -> list[str]:
        forecast = self.forecast(trip)
        if forecast is None:
            return []
        days = [d for d in forecast.days if trip.leaves_on <= d.day <= trip.back_on]
        if not days:
            return []
        items = []
        if min(d.low for d in days) < COLD_F:
            items.append("Warm layers for cold nights")
        if max(d.chance for d in days) >= WET:
            items.append("A rain jacket or umbrella")
        if max(d.high for d in days) >= HOT_F:
            items.append("Sunscreen and a hat")
        return items

    async def _offer_weather(self, trip: Trip) -> None:
        lists = self.services.maybe(keys.lists)
        if lists is None:
            return
        name = self.ready.packing_name(trip)
        for member in self.services.store.list_members():
            if member.id not in trip.going:
                continue
            nl = next((x for x in lists.visible(member) if x.name == name and x.owner_id), None)
            if nl is None:
                continue
            have = {i.name for i in nl.items}
            offered = set(self.ready.suggestions(trip))  # at packing: not again
            items = [x for x in self.weather_items(trip) if x not in have | offered]
            if items:
                await self.ready.offer_for_list(member, nl.id, nl.name, items)

    # ----- home, while away --------------------------------------------------------------

    def home_line(self, member: Member, day: date) -> str | None:
        at = datetime.combine(day, time(9), self.trips.tz())
        if self.trips.away(member, max(at, clock.now())) is None:
            return None
        kinds = held_by("trip")
        waiting = [r for r in self.services.outbox.queued(member.id) if r["kind"] in kinds]
        if not waiting:
            return "All quiet at home."
        things = "thing" if len(waiting) == 1 else "things"
        return f"At home: {len(waiting)} {things} waiting for when you're back."
