"""HH18 (Themi Two Homes Plan, "What's shared"): a child's own schedule, the same in both homes:
daycare days, activities, appointments, and what a guardian adds here. Its title, time and place;
the place is left out when it's either home.

Only what's about the child: the checkups Baby finds on the guardians' calendars, the activities
listed for them, and their daycare week. Never a calendar as it is, and nobody's name beside it.
The home that made an entry changes it. The other can suggest another time, with a button to
answer and nowhere to write.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from typing import Any

from themi import clock, region
from themi.accounts import Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.core.calendar_view import Entry
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.two_homes import NOT_YOURS, SCHEDULE, Link, TwoHomes
from themi_home.two_homes_days import WhoseDays, day_words
from themi_home.two_homes_wire import HomesError, plain

AHEAD = timedelta(days=60)
DAYCARE_AHEAD = 14  # days: a week in, a week to look at
KEPT = timedelta(days=30)
SCHOOL = "school"  # every weekday's: shown on the child's page, not in anyone's day
LONGEST = timedelta(days=31)


@dataclass(frozen=True)
class Scheduled:
    uid: str
    title: str
    place: str
    starts_at: datetime
    ends_at: datetime
    all_day: bool = False
    kind: str = ""  # SCHOOL, or ""
    ours: bool = True
    source: str = ""  # "" when a guardian typed it
    id: int = 0

    @property
    def key(self) -> tuple[str, datetime]:
        """The same event, however each home came by it."""
        return self.title.casefold(), self.starts_at


def same_place(place: str, home: str) -> bool:
    """Whether a place is a home, however its street was written: by its number and the name
    after it, or all of it."""
    said, address = (" ".join(re.findall(r"\w+", p.casefold())) for p in (place, home))
    if not said or not address:
        return False
    start = re.match(r"\d+\w* \w+", address)
    whole = f" {said} "
    return f" {address} " in whole or (start is not None and f" {start[0]} " in whole)


class Schedule:
    """HH18 (`TwoHomes.schedule`)."""

    def __init__(self, homes: TwoHomes, days: WhoseDays) -> None:
        self.homes = homes
        self.days = days
        self.record = homes.record
        self.services = homes.services
        self.db = homes.db
        self.cipher = homes.store.cipher

    def install(self) -> None:
        self.record.kinds["entry"] = self._their_entry
        self.record.kinds["entry_gone"] = self._their_gone
        self.record.kinds["entry_ask"] = self._their_ask
        self.record.kinds["entry_no"] = self._their_no
        self.homes.on_linked.append(self._start)

    async def _start(self, link: Link) -> None:
        """Everything still to come, to a home that has none of it."""
        for row in self.db.query(
            "SELECT * FROM two_homes_entries WHERE child_id = ? AND ours = 1 AND ends_at > ?",
            (link.child_id, to_utc_iso(clock.now())),
        ):
            self._keep(link, self._from(row))
        self.gather(link)

    # ----- reading ----------------------------------------------------------------------

    def _from(self, row: dict[str, Any]) -> Scheduled:
        said = json.loads(self.cipher.decrypt(row["body"]).reveal())
        return Scheduled(
            row["uid"], said["title"], said["place"], datetime.fromisoformat(row["starts_at"]),
            datetime.fromisoformat(row["ends_at"]), bool(row["all_day"]), said.get("kind", ""),
            bool(row["ours"]), row["source"], row["id"],
        )  # fmt: skip

    def between(self, child_id: int, start: datetime, end: datetime) -> list[Scheduled]:
        """Both homes', each event once: this home's own where both have it."""
        rows = self.db.query(
            "SELECT * FROM two_homes_entries WHERE child_id = ? AND ends_at > ? AND starts_at < ? "
            "ORDER BY starts_at, ours DESC, id",
            (child_id, to_utc_iso(start), to_utc_iso(end)),
        )
        found: dict[tuple[str, datetime], Scheduled] = {}
        for entry in map(self._from, rows):
            found.setdefault(entry.key, entry)
        return list(found.values())

    def get(self, uid: str) -> Scheduled | None:
        row = self.db.one("SELECT * FROM two_homes_entries WHERE uid = ?", (uid,))
        return self._from(row) if row else None

    def for_day(self, member: Member, start: datetime, end: datetime) -> list[tuple[Entry, str]]:
        """The other home's entries for a day of a guardian's (the day summary's `more`), and on
        the wall when everyone here may see them. This home's own are on its calendars."""
        found = []
        for child in self.homes.children.children():
            link = self.homes.of(child.id)
            if link is None or not self.homes.sees(member, link):
                continue
            on_wall = self.homes.shown_at_home(link)
            for e in self.between(child.id, start, end):
                if e.kind == SCHOOL or (e.ours and e.source):
                    continue
                entry = Entry(
                    member.id, e.title, e.place, e.starts_at, e.ends_at, e.all_day, False, None,
                    event_id=f"two-homes:{e.uid}", on_wall=on_wall,
                )  # fmt: skip
                found.append((entry, f" ({child.called}'s)"))
        return found

    # ----- this home's own --------------------------------------------------------------

    def gather(self, link: Link) -> None:
        """What's here about the child, as it is now: what's new or changed is sent, and what's
        gone is taken away there too."""
        now, seen = clock.now(), set()
        for entry in self._sources(link.child_id, now):
            entry = replace(entry, place=self._place(entry.place))
            seen.add(entry.uid)
            kept = self.get(entry.uid)
            if kept is None or replace(kept, id=0) != entry:
                self._keep(link, entry)
        for row in self.db.query(
            "SELECT * FROM two_homes_entries WHERE link_id = ? AND ours = 1 AND source != '' AND "
            "starts_at > ?",
            (link.id, to_utc_iso(now)),
        ):
            if row["uid"] not in seen:
                self._gone(link, row["uid"])

    async def gather_all(self) -> None:
        """The periodic job."""
        for link in self.homes.all_linked():
            self.gather(link)
        self.db.execute(
            "DELETE FROM two_homes_entries WHERE ends_at < ?", (to_utc_iso(clock.now() - KEPT),)
        )

    def _sources(self, child_id: int, now: datetime) -> list[Scheduled]:
        child, services, found = self.homes.children.get(child_id), self.services, []

        def add(what: str, title: str, place: str, starts: datetime, ends: datetime, **more: Any):
            # the same id each time, so a changed one is changed there: which event, never when
            uid = hashlib.sha256(f"{self.days.here}:{child_id}:{what}".encode()).hexdigest()[:24]
            found.append(
                Scheduled(uid, plain(title, 120), plain(place, 120), starts, ends, source=what,
                          **more)
            )  # fmt: skip

        visits, jobs = services.maybe(keys.baby_visits), services.maybe(keys.school_jobs)
        counts: dict[str, int] = {}

        def nth(key: str) -> str:
            counts[key] = counts.get(key, 0) + 1
            return f"{key}:{counts[key]}"

        for visit in visits.visits(child, now) if visits is not None else []:
            day = visit.starts_at.astimezone(self.days.zone()).date().isoformat()
            add(nth(f"visit:{visit.title}:{day}"), visit.title, visit.location, visit.starts_at,
                visit.ends_at)  # fmt: skip
        reader = services.maybe(keys.calendars)
        if jobs is not None and jobs.activities is not None and reader is not None:
            seen = set()
            for adult in self.homes.children.guardians(child_id):
                for e in sorted(reader.entries(adult, now, now + AHEAD), key=lambda e: e.starts_at):
                    activity = jobs.activities.activity_for(e.title)
                    if activity is None or activity.child_id != child_id or e.all_day:
                        continue
                    if (activity.id, e.starts_at) in seen:
                        continue
                    seen.add((activity.id, e.starts_at))
                    day = e.starts_at.astimezone(self.days.zone()).date().isoformat()
                    name = activity.name[:1].upper() + activity.name[1:]
                    add(nth(f"activity:{activity.id}:{day}"), name, e.location, e.starts_at,
                        e.ends_at)  # fmt: skip
        daycare = services.maybe(keys.daycare)
        if daycare is not None and self.homes.children.in_stage(child_id, "little"):
            today = now.astimezone(self.days.zone()).date()
            for day in (today + timedelta(days=n) for n in range(DAYCARE_AHEAD)):
                planned = daycare.plan(child_id, day)
                if planned is None or planned[1]:
                    continue
                starts, ends = (
                    datetime.combine(day, at, daycare.zone())
                    for at in (planned[0].drop_at, planned[0].pick_at)
                )
                if ends > now:
                    add(f"daycare:{day.isoformat()}", "Daycare", daycare.settings().daycare_place,
                        starts, ends, kind=SCHOOL)  # fmt: skip
        return found

    def own(self, child_id: int) -> list[Scheduled]:
        """What this home has about the child from now on, linked or not, in order (HH22)."""
        found = [
            replace(e, place=self._place(e.place)) for e in self._sources(child_id, clock.now())
        ]
        return sorted(found, key=lambda e: e.starts_at)

    def _place(self, place: str) -> str:
        """Without this home's address, whoever wrote it into the event."""
        travel = self.services.maybe(keys.travel)
        home = travel.home() if travel is not None else None
        return "" if home is not None and same_place(place, home[0]) else place

    def _keep(self, link: Link, entry: Scheduled) -> None:
        self._write(link, entry)
        self.record.note(
            link, "entry",
            {
                "uid": entry.uid, "title": entry.title, "place": entry.place, "kind": entry.kind,
                "starts": to_utc_iso(entry.starts_at), "ends": to_utc_iso(entry.ends_at),
                "all_day": entry.all_day, "typed": not entry.source,
            },
        )  # fmt: skip

    def _write(self, link: Link, entry: Scheduled) -> None:
        body = {"title": entry.title, "place": entry.place, "kind": entry.kind}
        self.db.execute(
            "INSERT INTO two_homes_entries (child_id, link_id, uid, ours, source, body, starts_at, "
            "ends_at, all_day) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (uid) DO UPDATE SET "
            "link_id = excluded.link_id, body = excluded.body, starts_at = excluded.starts_at, "
            "ends_at = excluded.ends_at, all_day = excluded.all_day",
            (link.child_id, link.id, entry.uid, int(entry.ours), entry.source,
             self.cipher.encrypt(json.dumps(body)), to_utc_iso(entry.starts_at),
             to_utc_iso(entry.ends_at), int(entry.all_day)),
        )  # fmt: skip

    def _gone(self, link: Link, uid: str) -> None:
        self.db.execute("DELETE FROM two_homes_entries WHERE uid = ?", (uid,))
        self.record.note(link, "entry_gone", {"uid": uid})

    # ----- what a guardian adds ---------------------------------------------------------

    def _link(self, actor: Member, child_id: int) -> Link:
        if not self.homes.children.can_act_for(actor.id, child_id):
            raise PermissionError(NOT_YOURS)
        link = self.homes.linked(child_id)
        if link is None:
            raise HomesError("There's no other home linked to share it with.")
        return link

    def add(
        self, actor: Member, child_id: int, title: str, place: str, starts: datetime,
        ends: datetime | None = None,
    ) -> Scheduled:  # fmt: skip
        link = self._link(actor, child_id)
        title, ends = plain(title, 120), ends or starts + timedelta(hours=1)
        if not title:
            raise HomesError("What is it?")
        if not timedelta(0) < ends - starts < LONGEST:
            raise HomesError("It ends after it starts.")
        place = self._place(plain(place, 120))
        entry = Scheduled(secrets.token_hex(12), title, place, starts, ends)
        self._keep(link, entry)
        return entry

    def remove(self, actor: Member, child_id: int, uid: str) -> None:
        link, entry = self._link(actor, child_id), self.get(uid)
        if entry is None or not entry.ours or entry.source:
            raise HomesError("Only the home that added it changes it.")
        self._gone(link, uid)

    def suggest(self, actor: Member, child_id: int, uid: str, starts: datetime) -> None:
        """Another time for one the other home made."""
        link, entry = self._link(actor, child_id), self.get(uid)
        if entry is None or entry.ours:
            raise HomesError("That isn't one of the other home's.")
        if starts <= clock.now():
            raise HomesError("That time has passed.")
        self.record.note(link, "entry_ask", {"uid": uid, "starts": to_utc_iso(starts)})

    # ----- from the other home ----------------------------------------------------------

    def when(self, entry: Scheduled) -> str:
        at = entry.starts_at.astimezone(self.days.zone())
        return day_words(at.date()) + ("" if entry.all_day else f", {region.clock(at)}")

    def _their_entry(self, link: Link, body: dict[str, Any], at: str) -> str:
        starts, ends = (datetime.fromisoformat(body[k]) for k in ("starts", "ends"))
        if not timedelta(0) <= ends - starts < LONGEST or starts.tzinfo is None:
            raise ValueError("an entry needs its times")
        kept = self.get(str(body["uid"]))
        if kept is not None and kept.ours:
            return ""  # only its own home changes it
        entry = Scheduled(
            str(body["uid"]), plain(body["title"], 120), self._place(plain(body["place"], 120)),
            starts, ends, bool(body["all_day"]), SCHOOL if body.get("kind") == SCHOOL else "",
            False,
        )  # fmt: skip
        self._write(link, entry)
        if not body.get("typed") or (kept is not None and replace(kept, id=0) == entry):
            return ""
        return f"{entry.title}: {self.when(entry)}"

    def _theirs(self, link: Link, uid: str, *, ours: bool) -> Scheduled | None:
        row = self.db.one(
            "SELECT * FROM two_homes_entries WHERE uid = ? AND link_id = ? AND ours = ?",
            (uid, link.id, int(ours)),
        )
        return self._from(row) if row else None

    def _their_gone(self, link: Link, body: dict[str, Any], at: str) -> str:
        entry = self._theirs(link, str(body["uid"]), ours=False)
        if entry is not None:
            self.db.execute("DELETE FROM two_homes_entries WHERE id = ?", (entry.id,))
        return ""

    def _their_ask(self, link: Link, body: dict[str, Any], at: str) -> str:
        entry = self._theirs(link, str(body["uid"]), ours=True)
        starts = datetime.fromisoformat(body["starts"])
        if entry is not None and starts > clock.now():
            self.days.asks.append(lambda: self._ask_about(link, entry, starts))
        return ""

    async def _ask_about(self, link: Link, entry: Scheduled, starts: datetime) -> None:
        child = self.homes.children.get(link.child_id)
        moved = self.when(replace(entry, starts_at=starts))
        for guardian in self.homes.children.guardians(link.child_id):
            payload = {"entry": entry.uid, "starts": to_utc_iso(starts)}
            await self.services.outbox.send(
                guardian,
                f"{child.called}'s other home suggests another time for {entry.title}: {moved}. "
                f"It's {self.when(entry)} now.",
                priority=Priority.LOW, kind=SCHEDULE, expires=starts,
                buttons=[
                    Button("Yes", SCHEDULE, {**payload, "yes": True}),
                    Button("Not this time", SCHEDULE, {**payload, "yes": False}),
                ],
            )  # fmt: skip

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload, me = event.button.payload, event.member
        entry = self.get(str(payload["entry"]))
        said = "That isn't there any more."
        if entry is not None and entry.ours:
            row = self.db.one("SELECT child_id FROM two_homes_entries WHERE id = ?", (entry.id,))
            assert row is not None
            try:
                link = self._link(me, row["child_id"])
                said = self._answer(link, entry, str(payload["starts"]), bool(payload["yes"]))
            except (HomesError, PermissionError) as exc:
                said = str(exc)
        await self.services.outbox.send(me, said, priority=Priority.REPLY, kind=SCHEDULE)

    def _answer(self, link: Link, entry: Scheduled, starts: str, yes: bool) -> str:
        if not yes:
            self.record.note(link, "entry_no", {"uid": entry.uid})
            return "Okay, not this time."
        if entry.source:
            return (
                f"Change {entry.title} on your own calendar, and it changes at the other home too."
            )
        at = datetime.fromisoformat(starts)
        moved = replace(entry, starts_at=at, ends_at=at + (entry.ends_at - entry.starts_at))
        self._keep(link, moved)
        return f"Moved: {moved.title}, {self.when(moved)}."

    def _their_no(self, link: Link, body: dict[str, Any], at: str) -> str:
        entry = self._theirs(link, str(body["uid"]), ours=False)
        return f"Not this time: another time for {entry.title}" if entry is not None else ""


def at_time(day: str, at: str, zone: Any) -> datetime:
    """A page's date and time, here."""
    return datetime.combine(datetime.fromisoformat(day).date(), time.fromisoformat(at), zone)


__all__ = ["Schedule", "Scheduled", "at_time", "same_place"]
