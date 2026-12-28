"""KS7 (Children: School Age Plan): her activities.

A parent keeps her activities on `/children/activities`: soccer, piano. Each has words that
find its events on the calendar ("soccer"), who drives her, a carpool pick-up on the way
(a friend's house), and a gear list. Then:

- who's driving: only the driver gets the leave-time heads-up for it (and the wall's
  countdown, and the driving on their day); the other parent's day is as it was. With no
  driver set, it's as before: everyone whose calendar has it.
- the carpool: a stop on the way, through the travel module's route stops (RS4), so the
  leave time and the maps link go through the friend's house: "plus picking up Maya".
- the gear list: two hours before, once, to the driver (or, with none, her parents):
  "Soccer at 5 pm: Allie's cleats, shin guards, water bottle."

Energy: no new kind. Her activity is calendar evidence for the parent driving, read as it is
today (the driving there and back), now tagged with her; the parent not driving gets none.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from themi import clock, region
from themi.accounts import Child, InvalidValue, Member, NotFound, PermissionDenied
from themi.channels.outbox import Priority
from themi.connectors.travel import Place
from themi.core.calendar_view import Entry
from themi_home import keys
from themi_home.school import SchoolJobs, word_set

GEAR_KIND = "child.activity_gear"
GEAR_BEFORE = timedelta(hours=2)
CARPOOL_MINUTES = 3  # at the friend's house
MAX_GEAR = 12


@dataclass(frozen=True)
class Activity:
    id: int
    child_id: int
    name: str
    driver_id: int | None
    carpool_name: str
    carpool_address: str
    carpool_place: Place | None
    gear: tuple[str, ...]


def _clock(at: datetime) -> str:
    return region.clock(at)


class Activities:
    """KS7: her activities (on `SchoolJobs.activities`)."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.services = jobs.services
        self.db = jobs.db

    # ----- keeping them -------------------------------------------------------------------

    def _of(self, row: dict[str, Any]) -> Activity:
        place = (
            Place(row["carpool_lat"], row["carpool_lon"])
            if row["carpool_lat"] is not None and row["carpool_lon"] is not None
            else None
        )
        gear = tuple(g for g in (row["gear"] or "").splitlines() if g.strip())
        return Activity(
            row["id"], row["child_id"], row["name"], row["driver_id"], row["carpool_name"],
            row["carpool_address"], place, gear,
        )  # fmt: skip

    def of(self, child_id: int) -> list[Activity]:
        return [
            self._of(r)
            for r in self.db.query(
                "SELECT * FROM child_activities WHERE child_id = ? ORDER BY name", (child_id,)
            )
        ]

    def all(self) -> list[Activity]:
        kids = {c.id for c in self.jobs.school_age()}
        rows = self.db.query("SELECT * FROM child_activities ORDER BY id")
        return [self._of(r) for r in rows if r["child_id"] in kids]

    def _require(self, actor: Member, child_id: int) -> Child:
        if not self.jobs.children.can_act_for(actor.id, child_id):
            raise PermissionDenied("Only a parent keeps activities.")
        return self.jobs.children.get(child_id)

    async def save(
        self,
        actor: Member,
        child_id: int,
        name: str,
        *,
        driver_id: int | None = None,
        carpool_name: str = "",
        carpool_address: str = "",
        gear: list[str] | None = None,
        activity_id: int | None = None,
    ) -> Activity:
        """Add one, or change it (`activity_id`). The carpool's address is found on the map
        here, once, so the leave time needs no lookup."""
        self._require(actor, child_id)
        name = " ".join(name.split())[:40]
        if not word_set(name):
            raise InvalidValue("Give the activity a name, like soccer.")
        if driver_id is not None and driver_id not in {
            g.id for g in self.jobs.children.guardians(child_id)
        }:
            raise InvalidValue("The driver is one of the parents.")
        carpool_name = " ".join(carpool_name.split())[:40]
        carpool_address = " ".join(carpool_address.split())[:200]
        place = None
        if carpool_address:
            travel = self.services.maybe(keys.travel)
            place = await travel.place(carpool_address) if travel is not None else None
            if place is None:
                raise InvalidValue(f"Couldn't find {carpool_address} on the map.")
            carpool_name = carpool_name or carpool_address.split(",")[0]
        items = [" ".join(g.split())[:60] for g in gear or [] if g.strip()][:MAX_GEAR]
        values = (
            name, driver_id, carpool_name, carpool_address,
            place.lat if place else None, place.lon if place else None, "\n".join(items),
        )  # fmt: skip
        if activity_id is not None:
            if not self.db.update(
                "UPDATE child_activities SET name = ?, driver_id = ?, carpool_name = ?, "
                "carpool_address = ?, carpool_lat = ?, carpool_lon = ?, gear = ? "
                "WHERE id = ? AND child_id = ?",
                (*values, activity_id, child_id),
            ):
                raise NotFound("No such activity.")
            new_id = activity_id
        else:
            new_id = self.db.execute(
                "INSERT INTO child_activities (name, driver_id, carpool_name, carpool_address, "
                "carpool_lat, carpool_lon, gear, child_id, made_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, child_id, clock.now().isoformat()),
            )
        row = self.db.one("SELECT * FROM child_activities WHERE id = ?", (new_id,))
        assert row is not None
        return self._of(row)

    def remove(self, actor: Member, activity_id: int) -> None:
        row = self.db.one("SELECT child_id FROM child_activities WHERE id = ?", (activity_id,))
        if row is None:
            raise NotFound("No such activity.")
        self._require(actor, row["child_id"])
        self.db.execute("DELETE FROM child_activities WHERE id = ?", (activity_id,))

    # ----- finding them on the calendar ---------------------------------------------------

    def activity_for(self, title: str) -> Activity | None:
        """Her activity this event is: its words are in the title; with two children doing
        the same one, the one the title names."""
        said = word_set(title)
        found = [a for a in self.all() if word_set(a.name) <= said]
        if len(found) > 1:
            named = []
            for activity in found:
                child = self.jobs.children.get(activity.child_id)
                if {child.name.casefold(), child.called.casefold()} & said:
                    named.append(activity)
            found = named or found[:1]
        return found[0] if found else None

    def drives(self, member: Member, entry: Entry) -> bool | None:
        """Travel's `drives` hook: False when another parent is her driver for this."""
        activity = self.activity_for(entry.title)
        if activity is None:
            return None
        if not self.jobs.children.with_us(activity.child_id, entry.starts_at):
            return False  # HH19: the other home drives
        if activity.driver_id is None:
            return None
        return activity.driver_id == member.id

    def stop(self, member: Member, entry: Entry) -> Any:
        """Travel's `stops` hook: the carpool pick-up, for whoever drives."""
        from themi_google.route_stops import CARPOOL, KeptStop

        activity = self.activity_for(entry.title)
        if activity is None or activity.carpool_place is None:
            return None
        if activity.driver_id is not None and activity.driver_id != member.id:
            return None
        return KeptStop(
            CARPOOL, activity.carpool_name, activity.carpool_address, activity.carpool_place,
            CARPOOL_MINUTES,
        )  # fmt: skip

    def with_child(self, title: str) -> str | None:
        """Travel's `with_child` hook: whose activity, to tag the driving with her."""
        activity = self.activity_for(title)
        if activity is None:
            return None
        return self.jobs.children.get(activity.child_id).called

    # ----- the gear list ------------------------------------------------------------------

    async def gear_due(self) -> None:
        """The job: the gear list, two hours before each of her activities, once."""
        reader = self.services.maybe(keys.calendars)
        if reader is None:
            return
        now = clock.now()
        zone = self.jobs.zone()
        sent: set[tuple[int, str]] = set()
        for member in self.services.store.list_members():
            for entry in reader.entries(member, now, now + GEAR_BEFORE):
                activity = self.activity_for(entry.title)
                if activity is None or not activity.gear or entry.starts_at <= now:
                    continue
                if not self.jobs.children.with_us(activity.child_id, entry.starts_at):  # HH19
                    continue
                if activity.driver_id is not None and activity.driver_id != member.id:
                    continue
                guardians = {g.id for g in self.jobs.children.guardians(activity.child_id)}
                if member.id not in guardians:
                    continue
                day = entry.starts_at.astimezone(zone).date().isoformat()
                if (member.id, f"{activity.id}:{day}") in sent:
                    continue
                sent.add((member.id, f"{activity.id}:{day}"))
                child = self.jobs.children.get(activity.child_id)
                at = _clock(entry.starts_at.astimezone(zone))
                await self.services.outbox.send(
                    member,
                    f"{activity.name[:1].upper()}{activity.name[1:]} at {at}: "
                    f"{child.called}'s {', '.join(activity.gear)}.",
                    priority=Priority.NORMAL,  # two hours before: it can't wait for later
                    kind=GEAR_KIND,
                    dedupe_key=f"activity-gear:{activity.id}:{day}:{member.id}",
                    expires=entry.starts_at,
                )
