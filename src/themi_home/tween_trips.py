"""KT5 (Children: Tween Plan): on her own.

A walk to school or a friend's: the place, when she leaves and when she'll be there by
(`child_trips`). She says it at the wall ("I'm walking to Priya's, there by 4"), or a parent
says it in chat (`child_trip`). Her "I'm here" is one tap: on her column on the wall (a walk
home), or in her chat once KT4 builds it. There's no location tracking anywhere: Themi only
knows what she taps or says.

If her tap hasn't come by the time she planned to be there plus the grace period (a
parent's setting, 15 minutes to start), one note goes to whichever parent is home (the one
with nowhere else on their calendar right now; the trip's maker first): "No “I'm here” yet
from Allie's walk to Priya's. She planned to be there by 4:00." with [She's fine]. It's one
of the two safety exceptions to "just me", so it goes in her privacy page's log, and she's
told how it works there. An on-time tap sends nothing.

Energy: `child.trip_late` is an outbox kind ("neither"). Her taps aren't evidence about
anyone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from themi import clock
from themi.accounts import Child, Member, NotFound
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core import keys
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi.localtime import to_utc_iso
from themi_home.school import SchoolJobs

LATE_KIND = "child.trip_late"
BUTTON = "child_trip"
FINE = "She's fine"
GOING = re.compile(
    r"^i'?m (walking|biking|cycling|going|heading)(?: home)?(?: to (.+?))?"
    r"(?:,? leaving (?:at )?(\d{1,2}(?::\d{2})?))?,? (?:there|home) by (\d{1,2}(?::\d{2})?)$"
)
HERE = re.compile(r"^(?:i'?m here|i'?m home|i made it|i got here|here)$")
KEEP_FOR = timedelta(days=30)


@dataclass(frozen=True)
class Trip:
    id: int
    child_id: int
    how: str  # "walk"
    place: str  # "Priya's", or "home"
    leave_at: datetime
    arrive_by: datetime
    made_by: int | None  # the parent who said it, or None for her
    here_at: datetime | None
    late_sent_at: datetime | None

    @property
    def words(self) -> str:
        """ "walk to Priya's", "walk home"."""
        return f"{self.how} home" if self.place == "home" else f"{self.how} to {self.place}"


def _clock(at: datetime) -> str:
    hour = at.hour % 12 or 12
    return f"{hour}:{at.minute:02d}"


def at_time(said: str, day: date, now: datetime) -> datetime:
    """ "4" or "4:15" today. Under 12 it's the next one still ahead (4 is 4 pm after noon),
    and before 7 always the afternoon or evening."""
    hour_s, _, minute_s = said.partition(":")
    hour, minute = int(hour_s), int(minute_s or 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(said)
    if hour >= 12:
        return datetime.combine(day, time(hour, minute), now.tzinfo)
    am = datetime.combine(day, time(hour, minute), now.tzinfo)
    pm = datetime.combine(day, time(hour + 12, minute), now.tzinfo)
    if hour < 7:
        return pm
    return am if am > now else pm


class Trips:
    """KT5 (on `SchoolJobs.trips`)."""

    def __init__(self, jobs: SchoolJobs) -> None:
        self.jobs = jobs
        self.services = jobs.services
        self.db = jobs.db

    def grace(self) -> timedelta:
        from themi_home.tween import TweenSettings

        return timedelta(minutes=self.jobs.store.household(TweenSettings).trip_grace_minutes)

    def _of(self, row: dict[str, Any]) -> Trip:
        def when(value: str | None) -> datetime | None:
            return datetime.fromisoformat(value) if value else None

        return Trip(
            row["id"], row["child_id"], row["how"], row["place"],
            datetime.fromisoformat(row["leave_at"]), datetime.fromisoformat(row["arrive_by"]),
            row["made_by"], when(row["here_at"]), when(row["late_sent_at"]),
        )  # fmt: skip

    def get(self, trip_id: int) -> Trip | None:
        row = self.db.one("SELECT * FROM child_trips WHERE id = ?", (trip_id,))
        return self._of(row) if row else None

    def open_for(self, child_id: int) -> list[Trip]:
        """Her trips today with no "I'm here" yet."""
        start = datetime.combine(self.jobs.today(), time(0), self.jobs.zone())
        rows = self.db.query(
            "SELECT * FROM child_trips WHERE child_id = ? AND here_at IS NULL AND arrive_by >= ? "
            "ORDER BY arrive_by",
            (child_id, to_utc_iso(start)),
        )
        return [self._of(r) for r in rows]

    # ----- making one ----------------------------------------------------------------------

    def make(
        self,
        child: Child,
        place: str,
        arrive_by: datetime,
        *,
        leave_at: datetime | None = None,
        how: str = "walk",
        made_by: Member | None = None,
    ) -> Trip:
        if not self.jobs.children.in_stage(child.id, "tween") and not self.jobs.children.in_stage(
            child.id, "teen"
        ):
            raise ValueError("Trips alone start at the Tween stage.")
        now = clock.now()
        leave_at = leave_at or now
        if arrive_by <= leave_at:
            raise ValueError(child.spoken("She'd be there before she leaves."))
        place = " ".join(place.split())[:60] or "home"
        trip_id = self.db.execute(
            "INSERT INTO child_trips (child_id, how, place, leave_at, arrive_by, made_by, "
            "made_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (child.id, how, place, to_utc_iso(leave_at), to_utc_iso(arrive_by),
             made_by.id if made_by else None, to_utc_iso(now)),
        )  # fmt: skip
        trip = self.get(trip_id)
        assert trip is not None
        return trip

    def intent(self, child: Child, plain: str) -> str | None:
        """Her wall-talk intent: "I'm walking to Priya's, there by 4", and "I'm here"."""
        if HERE.match(plain):
            trips = self.open_for(child.id)
            if not trips:
                return None
            self.here(trips[0].id)
            return "Got it."
        found = GOING.match(plain)
        if found is None:
            return None
        verb, place, leaving, by = found.groups()
        if place:  # as she said it: "Priya's", not "priya's"
            said = getattr(self.jobs.talk, "said_as", "") or ""
            at = said.casefold().find(place)
            place = said[at : at + len(place)] if at >= 0 else place
        how = {"walking": "walk", "biking": "bike ride", "cycling": "bike ride"}.get(verb, "trip")
        place = place or "home"
        now = clock.now().astimezone(self.jobs.zone())
        try:
            arrive = at_time(by, now.date(), now)
            leave = at_time(leaving, now.date(), now) if leaving else None
            trip = self.make(child, place, arrive, leave_at=leave, how=how)
        except ValueError:
            return "When will you be there? Say it like 'there by 4'."
        where = "home" if trip.place == "home" else f"at {trip.place}"
        return f"Okay. Tap “I'm here” when you're {where}, by {_clock(arrive)}."

    # ----- her tap -------------------------------------------------------------------------

    def here(self, trip_id: int) -> None:
        self.db.execute(
            "UPDATE child_trips SET here_at = ? WHERE id = ? AND here_at IS NULL",
            (to_utc_iso(clock.now()), trip_id),
        )

    # ----- late ----------------------------------------------------------------------------

    def _who(self, child: Child, trip: Trip) -> Member | None:
        """The parent to tell: the trip's maker if they're home, else a parent with nowhere
        else on their calendar right now, else the first of them."""
        parents = [p for p in self.jobs.children.guardians(child.id) if p.reachable]
        if not parents:
            return None
        parents.sort(key=lambda p: (p.id != trip.made_by, p.id))
        reader = self.services.maybe(keys.calendars)
        now = clock.now()
        for parent in parents:
            out = reader is not None and any(
                e.location and not e.video and not e.all_day
                for e in reader.entries(parent, now, now + timedelta(seconds=1))
            )
            if not out:
                return parent
        return parents[0]

    async def check_late(self) -> None:
        """The job: one note for a trip with no "I'm here" past its time and the grace."""
        self.tidy()
        now = clock.now()
        cutoff = to_utc_iso(now - self.grace())
        rows = self.db.query(
            "SELECT * FROM child_trips WHERE here_at IS NULL AND late_sent_at IS NULL "
            "AND arrive_by <= ?",
            (cutoff,),
        )
        for row in rows:
            trip = self._of(row)
            try:
                child = self.jobs.children.get(trip.child_id)
            except NotFound:
                continue
            self.db.execute(
                "UPDATE child_trips SET late_sent_at = ? WHERE id = ?", (to_utc_iso(now), trip.id)
            )
            parent = self._who(child, trip)
            if parent is None:
                continue
            by = _clock(trip.arrive_by.astimezone(self.jobs.zone()))
            place = "home" if trip.place == "home" else "there"
            await self.services.outbox.send(
                parent,
                f"No “I'm here” yet from {child.called}'s {trip.words}. "
                + child.spoken(f"She planned to be {place} by {by}."),
                priority=Priority.URGENT,
                kind=LATE_KIND,
                dedupe_key=f"trip-late:{trip.id}",
                buttons=[Button(child.spoken(FINE), BUTTON, {"trip": trip.id})],
            )
            privacy = self.jobs.privacy
            if privacy is not None:  # her page's log: which, and when, never more
                privacy.log_safety(child.id, f"A {trip.words} was late", parent.name)

    async def on_button(self, event: InboundEvent) -> None:
        """[She's fine]: the parent heard from her; the trip is closed."""
        assert event.button is not None
        trip = self.get(int(event.button.payload.get("trip", 0)))
        if trip is None or not self.jobs.children.can_act_for(event.member.id, trip.child_id):
            return
        self.here(trip.id)
        if event.button.message_id is not None:
            await self.services.outbox.edit(
                event.member,
                event.button.message_id,
                self.jobs.children.get(trip.child_id).spoken("Okay. Glad she's fine."),
            )

    def tidy(self) -> None:
        self.db.execute(
            "DELETE FROM child_trips WHERE arrive_by < ?",
            (to_utc_iso(clock.now() - KEEP_FOR),),
        )


@tool(
    "child_trip",
    "A walk or ride she's making on her own (Tween and up): Themi tells a parent only if her "
    "\"I'm here\" tap is late. child: her name or ''. place: where she's going ('Priya's', or "
    "'home'). arrive_by: HH:MM, 24-hour, today. leave_at: HH:MM or ''. No location tracking.",
    {
        "child": {"type": "string"},
        "place": {"type": "string"},
        "arrive_by": {"type": "string"},
        "leave_at": {"type": "string"},
    },
)
async def child_trip(ctx: ToolContext, args: dict[str, Any]) -> str:
    jobs: SchoolJobs | None = ctx.services.maybe(keys.school_jobs)
    trips = getattr(jobs, "trips", None) if jobs is not None else None
    if jobs is None or trips is None:
        raise ToolFailed("The Tween module isn't on.")
    mine = [
        c for c in jobs.school_age()
        if jobs.children.can_act_for(ctx.member.id, c.id) and jobs.children.in_stage(c.id, "tween")
    ]  # fmt: skip
    said = " ".join(str(args.get("child", "")).split()).casefold()
    if said and said not in ("she", "her", "he", "him", "they", "them"):
        mine = [c for c in mine if said in (c.name.casefold(), c.called.casefold())]
    if not mine:
        raise ToolFailed("No child of theirs by that name is in the Tween stage.")
    if len(mine) > 1:
        names = " or ".join(c.called for c in mine)
        raise ToolAsks(f"Ask which child ({names}).", f"Which one: {names}?")
    child = mine[0]
    zone = jobs.zone()
    today = jobs.today()
    try:
        arrive = datetime.combine(today, time.fromisoformat(str(args["arrive_by"])), zone)
        leave_raw = str(args.get("leave_at") or "").strip()
        leave = datetime.combine(today, time.fromisoformat(leave_raw), zone) if leave_raw else None
        trip = trips.make(child, str(args.get("place", "")), arrive, leave_at=leave,
                          made_by=ctx.member)  # fmt: skip
    except ValueError as exc:
        raise ToolFailed(f"arrive_by and leave_at are HH:MM today ({exc}).") from exc
    grace = int(trips.grace().total_seconds() // 60)
    return (
        f"Kept: {child.called}'s {trip.words}, there by {_clock(arrive)}. You'll hear only if "
        f"{child.their} “I'm here” is more than {grace} minutes late."
    )
