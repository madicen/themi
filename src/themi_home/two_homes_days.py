"""HH18 (Themi Two Homes Plan, "The schedule between homes"): whose day is whose.

Each day belongs to one home, from the handover on the day it changes. A pattern says which, by
naming homes ("mine and theirs" would leave no room for a third). One parent suggests it and the
other agrees; so with a swap, for a day or a stretch. Until then the last agreed days stand, and
a swap nobody answered lapses, with no reminder. With no link they're a parent's own to set.

What counts for a day: a swap both agreed, then a holiday (HH21), then the pattern; of two of a
kind, the one agreed last.

Themi never says who has more days, or doesn't answer one: there's nothing here that counts.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock, region
from themi.accounts import Child, Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.localtime import to_utc_iso
from themi_home.two_homes import DAYS, NOT_YOURS, Link, TwoHomes
from themi_home.two_homes_settings import TwoHomesPreferences
from themi_home.two_homes_wire import HomesError, plain

OTHER = "other"  # the other home's id while there's no link
THIRD = "third"
HAND = "hand"
# Each cycle, by the homes' places in the pattern: 0 is whoever starts.
CYCLES: dict[str, str] = {
    "weeks": "0" * 7 + "1" * 7,
    "2-2-3": "0011000" + "1100111",
    "2-2-5-5": "0011000" + "0011111",
    "school": "0000011",
}
PATTERNS = {
    "weeks": "Alternating weeks",
    "2-2-3": "2-2-3",
    "2-2-5-5": "2-2-5-5",
    "school": "School days and weekends",
    HAND: "Days picked by hand",
}
MONDAYS = ("school",)  # its days are the week's own
ASKED = "two-homes-days:"
MOST_DAYS = 60  # in one swap


@dataclass(frozen=True)
class Days:
    """A pattern, a swap or a holiday."""

    id: int
    child_id: int
    link_id: int | None
    uid: str
    kind: str
    body: dict[str, Any]
    by_us: bool
    state: str
    made_at: datetime
    settled_at: datetime | None


@dataclass(frozen=True)
class Handover:
    at: datetime
    leaves: str  # the homes' ids
    goes_to: str
    place: str


def day_words(day: date) -> str:
    return f"{day:%a %b} {day.day}"


class WhoseDays:
    """HH18 (`TwoHomes.days`)."""

    def __init__(self, homes: TwoHomes) -> None:
        self.homes = homes
        self.record = homes.record
        self.services = homes.services
        self.store = homes.store
        self.db = homes.db
        # What's asked once the changes are taken in (HH18's entries ask here too)
        self.asks: list[Callable[[], Awaitable[None]]] = []
        # Said to a kind of its own (HH21's holidays), by kind: what it says for a day
        self.words: dict[str, Callable[[Days], str]] = {
            "pattern": self._pattern_words, "swap": self._swap_words,
            "holiday": self._holiday_words,
        }  # fmt: skip

    def install(self) -> None:
        self.record.kinds["days"] = self._suggested
        self.record.kinds["days_yes"] = self._agreed
        self.record.kinds["days_no"] = self._declined
        self.record.after_taking_in.append(self._ask)
        self.homes.on_ended.append(self._ours_now)
        self.services.outbox.refreshers[DAYS] = self._as_it_stands

    # ----- the homes --------------------------------------------------------------------

    @property
    def here(self) -> str:
        return _home(self.homes.pairing.identity().sign_public)

    def there(self, child_id: int) -> str:
        link = self.homes.of(child_id)
        return _home(link.sign) if link is not None and link.linked_at else OTHER

    def called(self, home: str, names: dict[str, str]) -> str:
        """'here', 'at the other home', "at Grandma's"."""
        if home == self.here:
            return "here"
        return f"at {names[home]}" if names.get(home) else "at the other home"

    def zone(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    # ----- keeping them -----------------------------------------------------------------

    def _from(self, row: dict[str, Any]) -> Days:
        return Days(
            row["id"], row["child_id"], row["link_id"], row["uid"], row["kind"],
            json.loads(self.store.cipher.decrypt(row["body"]).reveal()), bool(row["by_us"]),
            row["state"], datetime.fromisoformat(row["made_at"]),
            datetime.fromisoformat(row["settled_at"]) if row["settled_at"] else None,
        )  # fmt: skip

    def _where(self, sql: str, *values: Any) -> list[Days]:
        rows = self.db.query(f"SELECT * FROM two_homes_days WHERE {sql}", values)
        return [self._from(r) for r in rows]

    def agreed(self, child_id: int, kind: str) -> list[Days]:
        """The latest agreed first."""
        return self._where(
            "child_id = ? AND kind = ? AND state = 'agreed' ORDER BY settled_at DESC, uid DESC",
            child_id, kind,
        )  # fmt: skip

    def waiting(self, child_id: int) -> list[Days]:
        """Suggestions still to be answered, ours and theirs."""
        found = self._where("child_id = ? AND state = 'suggested' ORDER BY id", child_id)
        now = clock.now()
        return [d for d in found if now < self.lapses(d)]

    def lapses(self, found: Days) -> datetime:
        """A swap lapses with its first day; a pattern or a holiday waits."""
        if found.kind != "swap":
            return datetime.max.replace(tzinfo=self.zone())
        first = date.fromisoformat(found.body["first"])
        return datetime.combine(first + timedelta(days=1), time(), self.zone_of(found.body))

    def zone_of(self, body: dict[str, Any]) -> ZoneInfo:
        try:
            return ZoneInfo(str(body.get("zone") or ""))
        except (KeyError, OSError, ValueError):
            return self.zone()

    def suggest(self, actor: Member, child_id: int, kind: str, body: dict[str, Any]) -> Days:
        """To the other home for its yes; with no link, set at once."""
        if not self.homes.children.can_act_for(actor.id, child_id):
            raise PermissionError(NOT_YOURS)
        usual = self.pattern(child_id, clock.now().astimezone(self.zone()).date())
        kept = {k: usual.body[k] for k in ("at", "place")} if usual else {}
        given = {k: v for k, v in body.items() if v or k not in kept}
        body = checked_body(kind, {**kept, **given, "zone": self.zone().key})
        link, now, uid = self.homes.linked(child_id), clock.now(), secrets.token_hex(12)
        state = "suggested" if link is not None else "agreed"
        self._keep(child_id, link, uid, kind, body, True, state, now)
        if link is not None:
            self.record.note(link, "days", {"uid": uid, "kind": kind, "body": body}, now)
        found = self._where("uid = ?", uid)[0]
        if state == "agreed" and kind == "holiday":
            self._one_holiday(found)
        return found

    def _one_holiday(self, kept: Days) -> None:
        """HH21: one with the same name takes the old one's place."""
        name = kept.body["title"].casefold()
        for old in self.agreed(kept.child_id, "holiday"):
            if old.id != kept.id and old.body["title"].casefold() == name:
                self.db.execute("UPDATE two_homes_days SET state = 'ended' WHERE id = ?", (old.id,))

    def _keep(
        self, child_id: int, link: Link | None, uid: str, kind: str, body: dict[str, Any],
        by_us: bool, state: str, at: datetime,
    ) -> None:  # fmt: skip
        self.db.execute(
            "INSERT OR IGNORE INTO two_homes_days (child_id, link_id, uid, kind, body, by_us, "
            "state, made_at, settled_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (child_id, link.id if link else None, uid, kind,
             self.store.cipher.encrypt(json.dumps(body)), int(by_us), state, to_utc_iso(at),
             to_utc_iso(at) if state == "agreed" else None),
        )  # fmt: skip

    def _settle(self, found: Days, state: str, at: datetime) -> None:
        self.db.execute(
            "UPDATE two_homes_days SET state = ?, settled_at = ? WHERE id = ?",
            (state, to_utc_iso(at), found.id),
        )
        if state == "agreed" and found.kind == "holiday":
            self._one_holiday(found)

    def answer(self, actor: Member, days_id: int, yes: bool) -> str:
        """A guardian here answers the other home's suggestion."""
        found = next(iter(self._where("id = ?", days_id)), None)
        if found is None:
            raise HomesError("That isn't here any more.")
        if not self.homes.children.can_act_for(actor.id, found.child_id):
            raise PermissionError(NOT_YOURS)
        link, now = self.homes.linked(found.child_id), clock.now()
        if found.by_us or link is None or link.id != found.link_id:
            raise HomesError("That isn't waiting for an answer here.")
        if found.state != "suggested":
            raise HomesError("That one's been answered.")
        if now >= self.lapses(found):
            raise HomesError("That one has passed.")
        self._settle(found, "agreed" if yes else "declined", now)
        self.record.note(link, "days_yes" if yes else "days_no", {"uid": found.uid}, now)
        return f"Agreed: {self.said(found)}" if yes else "Okay, not this time."

    def withdraw(self, actor: Member, days_id: int) -> None:
        """Take back a suggestion of ours, or, with no link, days that are only ours."""
        found = next(iter(self._where("id = ?", days_id)), None)
        if found is None or not self.homes.children.can_act_for(actor.id, found.child_id):
            raise PermissionError(NOT_YOURS)
        link = self.homes.linked(found.child_id)
        if link is not None and not (found.by_us and found.state == "suggested"):
            raise HomesError("Both homes agreed to that: suggest another in its place.")
        self._settle(found, "ended", clock.now())
        if link is not None:
            self.record.note(link, "days_no", {"uid": found.uid})

    async def _ours_now(self, link: Link) -> None:
        """The link ended: what was agreed stays, as this home's own, and what wasn't goes."""
        self.db.execute(
            "UPDATE two_homes_days SET state = 'ended' WHERE child_id = ? AND state = 'suggested'",
            (link.child_id,),
        )

    # ----- from the other home ----------------------------------------------------------

    def _suggested(self, link: Link, body: dict[str, Any], at: str) -> str:
        kind, uid = str(body["kind"]), str(body["uid"])
        days, made = checked_body(kind, body["body"]), datetime.fromisoformat(at)
        self._keep(link.child_id, link, uid, kind, days, False, "suggested", made)
        (found,) = self._where("uid = ? AND link_id = ?", uid, link.id)
        if clock.now() < self.lapses(found):
            self.asks.append(lambda: self._ask_about(link, found))
        return ""

    async def _ask(self) -> None:
        asks, self.asks = self.asks, []
        for ask in asks:
            await ask()

    def _as_it_stands(
        self, member: Member, row: dict[str, Any]
    ) -> str | tuple[str, list[Button]] | None:
        """One that waited for a good moment isn't sent once it's been answered."""
        key = str(row["dedupe_key"] or "")
        if not key.startswith(ASKED):
            return str(row["text"])
        (found,) = self._where("id = ?", int(key.split(":")[1])) or (None,)
        if found is None or found.state != "suggested":
            return None
        return str(row["text"]), self._buttons(found)

    def _buttons(self, found: Days) -> list[Button]:
        return [
            Button("Yes", DAYS, {"days": found.id, "yes": True}),
            Button("Not this time", DAYS, {"days": found.id, "yes": False}),
        ]

    async def _ask_about(self, link: Link, found: Days) -> None:
        child = self.homes.children.get(link.child_id)
        text = f"{child.called}'s other home suggests: {self.said(found)}"
        lapses = self.lapses(found)
        for guardian in self.homes.children.guardians(link.child_id):
            await self.services.outbox.send(
                guardian, text, priority=Priority.LOW, kind=DAYS,
                dedupe_key=f"{ASKED}{found.id}:{guardian.id}",
                expires=lapses if lapses.year < 9999 else None,
                buttons=self._buttons(found),
            )  # fmt: skip

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        try:
            said = self.answer(event.member, int(payload["days"]), bool(payload["yes"]))
        except (HomesError, PermissionError) as exc:
            said = str(exc)
        await self.services.outbox.send(event.member, said, priority=Priority.REPLY, kind=DAYS)

    def _ours(self, link: Link, body: dict[str, Any]) -> Days | None:
        found = self._where("uid = ? AND link_id = ?", str(body["uid"]), link.id)
        return found[0] if found else None

    def _agreed(self, link: Link, body: dict[str, Any], at: str) -> str:
        found, when = self._ours(link, body), datetime.fromisoformat(at)
        # said in time counts, though it's only heard of now
        if found is None or not found.by_us or found.state != "suggested":
            return ""
        if when >= self.lapses(found):
            return ""
        self._settle(found, "agreed", when)
        return f"Agreed: {self.said(found)}"

    def _declined(self, link: Link, body: dict[str, Any], at: str) -> str:
        found = self._ours(link, body)
        if found is None or found.state != "suggested":
            return ""
        self._settle(found, "declined", datetime.fromisoformat(at))
        return f"Not this time: {self.said(found)}" if found.by_us else ""

    # ----- whose day --------------------------------------------------------------------

    def owner(self, child_id: int, day: date) -> str | None:
        """The home the day belongs to, from its handover on; None with nothing agreed."""
        found = self._owner(child_id, day)
        return found[0] if found is not None else None

    def _owner(self, child_id: int, day: date) -> tuple[str, dict[str, Any]] | None:
        for swap in self.agreed(child_id, "swap"):
            if swap.body["first"] <= day.isoformat() <= swap.body["last"]:
                return swap.body["home"], swap.body
        for holiday in self.agreed(child_id, "holiday"):
            if (home := holiday_home(holiday.body, day)) is not None:
                return home, holiday.body
        pattern = self.pattern(child_id, day)
        if pattern is None:
            return None
        cycle, starts = pattern.body["cycle"], date.fromisoformat(pattern.body["starts"])
        return cycle[(day - starts).days % len(cycle)], pattern.body

    def pattern(self, child_id: int, day: date) -> Days | None:
        """The pattern that day goes by: the last agreed that had started."""
        found = self.agreed(child_id, "pattern")
        return next((p for p in found if p.body["starts"] <= day.isoformat()), None)

    def handover_on(self, child_id: int, day: date) -> Handover | None:
        """The day's change of home, if there is one."""
        now, before = self._owner(child_id, day), self._owner(child_id, day - timedelta(days=1))
        if now is None or before is None or now[0] == before[0]:
            return None
        body = now[1]
        at = datetime.combine(day, time.fromisoformat(body["at"]), self.zone_of(body))
        return Handover(at, before[0], now[0], body.get("place", ""))

    def next_handover(self, child_id: int, after: datetime | None = None) -> Handover | None:
        after = after or clock.now()
        today = after.astimezone(self.zone()).date()
        for ahead in range(-1, 70):
            found = self.handover_on(child_id, today + timedelta(days=ahead))
            if found is not None and found.at > after:
                return found
        return None

    def home_at(self, child_id: int, moment: datetime | None = None) -> str | None:
        """Where the child is by what's agreed."""
        moment = moment or clock.now()
        pattern = self.pattern(child_id, moment.astimezone(self.zone()).date())
        zone = self.zone_of(pattern.body) if pattern else self.zone()
        day = moment.astimezone(zone).date()
        change = self.handover_on(child_id, day)
        if change is not None and moment < change.at:
            return change.leaves
        return self.owner(child_id, day)

    def is_here(self, child_id: int, moment: datetime | None = None) -> bool:
        """Here, or nobody has said: only days both agreed (or this parent set) say away."""
        home = self.home_at(child_id, moment)
        return home is None or home == self.here

    def away_spans(
        self, child_id: int, start: datetime, end: datetime
    ) -> list[tuple[datetime, datetime]]:
        """HH19: the stretches of [start, end) at another home."""
        if not self.agreed(child_id, "pattern") and not self.agreed(child_id, "swap"):
            return []
        moments, day = [start], start.astimezone(self.zone()).date() - timedelta(days=1)
        while day <= end.astimezone(self.zone()).date() + timedelta(days=1):
            change = self.handover_on(child_id, day)
            if change is not None and start < change.at < end:
                moments.append(change.at)
            day += timedelta(days=1)
        ends = [*moments[1:], end]
        return [(a, b) for a, b in zip(moments, ends, strict=True) if not self.is_here(child_id, a)]

    def reminded_there(self, child_id: int, moment: datetime) -> bool:
        """HH19: whether a medicine reminder can be left to the other home: the child is there,
        and that home has been heard from since the days were last changed, so it knows."""
        if self.is_here(child_id, moment):
            return False
        link = self.homes.linked(child_id)
        if link is None:
            return True
        row = self.db.one(
            "SELECT max(settled_at) AS at FROM two_homes_days WHERE child_id = ? AND "
            "state IN ('agreed', 'ended')",
            (child_id,),
        )
        changed = datetime.fromisoformat(row["at"]) if row and row["at"] else None
        return changed is None or (link.heard_at is not None and link.heard_at >= changed)

    def names(self, child_id: int, day: date) -> dict[str, str]:
        pattern = self.pattern(child_id, day)
        return pattern.body.get("names", {}) if pattern else {}

    def child_here(self, member: Member, day: date) -> bool:
        """The energy model's condition: a day of theirs, for who turned it on."""
        if not self.store.preferences(member.id, TwoHomesPreferences).child_here:
            return False
        kids = self.homes.children.children_of(member.id)
        return any(self.owner(c.id, day) == self.here for c in kids)

    def morning_block(self, member: Member, day: date) -> str | None:
        """Where a child is, for who asked their morning message to say, on days away."""
        if not self.store.preferences(member.id, TwoHomesPreferences).morning:
            return None
        lines = [
            f"{c.called}: {words[:1].lower()}{words[1:]}"
            for c in self.homes.children.children_of(member.id)
            if not self.is_here(c.id) and (words := self.now_words(c))
        ]
        return "\n".join(lines) or None

    # ----- in words ---------------------------------------------------------------------

    def said(self, found: Days) -> str:
        return self.words[found.kind](found)

    def _pattern_words(self, found: Days) -> str:
        body = found.body
        starts = date.fromisoformat(body["starts"])
        first = self.called(body["cycle"][0], body.get("names", {}))
        words = f"{PATTERNS[body['pattern']]}, from {day_words(starts)}, starting {first}. "
        if body["pattern"] == HAND:
            here = [
                day_words(starts + timedelta(days=n))
                for n, home in enumerate(body["cycle"])
                if home == self.here
            ]
            words += f"Here on {', '.join(here) or 'no day'}, and the same again after that. "
        at = region.clock(time.fromisoformat(body["at"]), minutes=True)
        place = f", {body['place']}" if body.get("place") else ""
        return f"{words}Handover at {at}{place}."

    def _swap_words(self, found: Days) -> str:
        first, last = (date.fromisoformat(found.body[k]) for k in ("first", "last"))
        days = day_words(first) if first == last else f"{day_words(first)} to {day_words(last)}"
        where = self.called(found.body["home"], self.names(found.child_id, first))
        return f"{days} {where}."

    def _holiday_words(self, found: Days) -> str:
        body, year = found.body, clock.now().astimezone(self.zone()).year
        when, names = holiday_starts(body, year), self.names(found.child_id, clock.now().date())
        length = "" if body["days"] == 1 else f", {body['days']} days"
        said = f"{body['title']}, {holiday_when(body, when)}{length}: "
        homes = body["homes"]
        if len(homes) == 1:
            return f"{said}each year {self.called(homes[0], names)}."
        turns = [
            f"{year + n} {self.called(homes[(year + n - body['since']) % len(homes)], names)}"
            for n in range(len(homes))
        ]
        return f"{said}by turns, {', '.join(turns)}."

    def now_words(self, child: Child) -> str:
        """'Here until Fri Jan 8, 5:00 pm.', or '' with nothing agreed."""
        home = self.home_at(child.id)
        if home is None:
            return ""
        now, change = clock.now(), self.next_handover(child.id)
        where = self.called(home, self.names(child.id, now.astimezone(self.zone()).date()))
        where = where[:1].upper() + where[1:]
        if change is None:
            return f"{where}."
        at = change.at.astimezone(self.zone())
        return f"{where} until {day_words(at.date())}, {region.clock(at)}."


def _home(sign: str) -> str:
    return "h" + hashlib.sha256(sign.encode()).hexdigest()[:12]


def cycle_of(pattern: str, homes: list[str], picked: list[str] | None = None) -> list[str]:
    """The homes, day by day, once round. Alternating weeks takes as many homes as there are."""
    if pattern == HAND:
        return list(picked or [])
    if pattern == "weeks":
        return [home for home in homes for _ in range(7)]
    return [homes[int(place)] for place in CYCLES[pattern]]


def checked_body(kind: str, body: Any) -> dict[str, Any]:
    """What a home sent, or a page posted, as only what these hold; HomesError for days that
    make no sense."""
    try:
        zone = ZoneInfo(str(body["zone"])).key
        if kind == "swap":
            first, last = date.fromisoformat(body["first"]), date.fromisoformat(body["last"])
            if not 0 <= (last - first).days < MOST_DAYS:
                raise HomesError("A swap is for a day or a stretch, first to last.")
            return {
                "first": first.isoformat(), "last": last.isoformat(), "home": _id(body["home"]),
                "at": _time(body.get("at") or "17:00"), "place": plain(body.get("place"), 80),
                "zone": zone,
            }  # fmt: skip
        if kind == "holiday":
            return {**_holiday(body), "zone": zone, "place": plain(body.get("place"), 80),
                    "at": _time(body.get("at") or "17:00")}  # fmt: skip
        starts, cycle = date.fromisoformat(body["starts"]), [_id(h) for h in body["cycle"]]
        if body["pattern"] not in PATTERNS or not 7 <= len(cycle) <= 28 or len(cycle) % 7:
            raise ValueError
        if len(set(cycle)) < 2:
            raise HomesError("Every day is at one home: there's no pattern in that.")
        if body["pattern"] in MONDAYS and starts.weekday() != 0:
            raise HomesError("School days and weekends start on a Monday.")
        names = {_id(k): plain(v, 40) for k, v in dict(body.get("names") or {}).items()}
        return {
            "pattern": body["pattern"], "starts": starts.isoformat(), "cycle": cycle,
            "at": _time(body["at"]), "place": plain(body.get("place"), 80), "zone": zone,
            "names": names,
        }  # fmt: skip
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        raise HomesError("Those days can't be read. Check the dates and the time.") from exc


def _holiday(body: Any) -> dict[str, Any]:
    """HH21: a day of the year (or its nth weekday, -1 for the last), and whose it is: one home
    each year, or by turns from the year `since`."""
    title, homes = plain(body["title"], 60), [_id(h) for h in body["homes"]]
    month, days = int(body["month"]), int(body["days"])
    nth, day = int(body.get("nth") or 0), int(body["day"])  # with `nth`, the weekday: 0 Monday
    if not title:
        raise HomesError("Which holiday?")
    good_day = 0 <= day <= 6 if nth else 1 <= day <= 31
    if not good_day or nth not in range(-1, 5) or not 1 <= month <= 12 or not 1 <= days <= 31:
        raise ValueError
    if not nth:
        date(2028, month, day)  # there's such a day
    if not 1 <= len(homes) <= 6:
        raise ValueError
    return {"title": title, "month": month, "day": day, "nth": nth, "days": days,
            "homes": homes, "since": int(body["since"])}  # fmt: skip


def holiday_starts(body: dict[str, Any], year: int) -> date:
    month, day, nth = body["month"], body["day"], body["nth"]
    if nth > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(day - first.weekday()) % 7 + 7 * (nth - 1))
    if nth < 0:
        last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
        return last - timedelta(days=(last.weekday() - day) % 7)
    if (month, day) == (2, 29) and (year % 4 or (year % 100 == 0 and year % 400)):
        day = 28
    return date(year, month, day)


def holiday_when(body: dict[str, Any], starts: date) -> str:
    if not body["nth"]:
        return f"{starts:%B} {starts.day}"
    nth = {1: "first", 2: "second", 3: "third", 4: "fourth", -1: "last"}[body["nth"]]
    return f"the {nth} {starts:%A} of {starts:%B}"


def holiday_home(body: dict[str, Any], day: date) -> str | None:
    """The home a holiday gives the day to; None when it isn't that holiday."""
    for year in (day.year, day.year - 1):  # one that runs over the new year
        starts = holiday_starts(body, year)
        if starts <= day < starts + timedelta(days=body["days"]):
            return body["homes"][(year - body["since"]) % len(body["homes"])]
    return None


def _id(home: Any) -> str:
    home = str(home)
    if not home.isalnum() or len(home) > 20:
        raise ValueError("not a home")
    return home


def _time(at: Any) -> str:
    return f"{time.fromisoformat(str(at)):%H:%M}"
