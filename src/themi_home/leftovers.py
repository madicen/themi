"""FR1: leftovers and use-soon food in the household's fridges and freezers.

"We put a serving of ramen in the fridge that we should eat in the next 2 days", "there's a
half block of tofu we should use soon", "the avocados will be perfect tomorrow": each is one
row in `fridge_items`, with its place, the day it's ready (when it isn't yet) and the day
it's best by. The pantry keeps stock levels (plenty, low, out) and use-by dates for things
outside the fridge and freezer; this keeps one particular thing until it's eaten.

Places are the household's own (Michael, 2026-12-07: "we have 3 total fridges"): a
household setting, one line each, `Name (kind): words, words`, the first the default. A
kind is `fridge`, `freezer` (never mentioned unprompted) or `aging` (food meant to wait,
like vegan cheese: its ready day only). The longest of a place's words found in what they
said picks it; "in the fridge" with no place named is the default; a word in two places'
names and nothing longer ("the garage") asks which one.

Days are household days (`themi.localtime.household_day`), as the wall counts them, and
come from the words they used ("in 2 days", "Thursday", "tomorrow"), worked out here so a
late-night "next 2 days" still counts from the day it is for them.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from themi import clock
from themi.accounts import Member
from themi.accounts.household import HouseholdSettings
from themi.accounts.preferences import Preferences
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, tool
from themi.core.wording import names_title
from themi.localtime import household_day, to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi_home import home_groups, keys
from themi_home.groups import FRIDGE

Kind = Literal["leftover", "use_soon", "ripening"]
KINDS: tuple[Kind, ...] = ("leftover", "use_soon", "ripening")
PlaceKind = Literal["fridge", "freezer", "aging"]
PLACE_KINDS: tuple[PlaceKind, ...] = ("fridge", "freezer", "aging")
Status = Literal["in", "eaten", "tossed", "gone"]
SOURCES = ("said", "cooking", "takeout")

DEFAULT_PLACES = (
    "Kitchen fridge (fridge): fridge, refrigerator, icebox, kitchen fridge",
    "Kitchen freezer (freezer): freezer, deep freeze, kitchen freezer",
    "Flex drawer (fridge): flex drawer, convertible drawer, drawer",
    "Garage fridge (fridge): garage fridge, the fridge in the garage",
    "Garage freezer (freezer): garage freezer, the freezer in the garage",
    "Cheese fridge (aging): cheese fridge, aging fridge, cheese cave",
)
PLACE_LINE = re.compile(
    r"^(?P<name>[^():]+?)\s*\(\s*(?P<kind>[a-z]+)\s*\)\s*(?::\s*(?P<words>.*))?$", re.I
)
# "What's in the fridge?" asks about every fridge, not the default one.
EVERY_FRIDGE = frozenset({"fridge", "fridges", "refrigerator", "icebox", "the fridge"})
# Words that name no particular place: "the garage" is a place's own word, "fridge" isn't.
COMMON = frozenset({"the", "a", "fridge", "freezer", "drawer", "refrigerator", "in", "kitchen"})
# FR2: plain household guesses when they give no day, said back so they can correct them
GUESS_DAYS = {"leftover": 3, "use_soon": 3, "ripening": 2}
RIPE_FOR = timedelta(days=2)  # a ripening item, once ready, is best this long
FREEZER_KEEPS = timedelta(days=90)  # moved to a freezer: about 3 months
SAY_IT_BACK = (
    " That day is a guess: say it back so they can correct it ('I'll call it {day}'), as a "
    "household guess, never as food-safety advice."
)
CHECK_KIND = "fridge_check"  # FR5: the one question after an item's best-by day
CHECK_EVERY = timedelta(hours=1)
GONE_AFTER = timedelta(days=7)  # unanswered past its day this long: marked gone, quietly
CHECK_DAYS = ((1, "Tomorrow"), (2, "2 more days"), (3, "3 more days"))
MAX_WHAT = 60
MAX_AMOUNT = 40
NUMBERS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "couple of": 2,
    "a couple of": 2,
    "few": 3,
    "a few": 3,
}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


# ----- places --------------------------------------------------------------------------


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    kind: PlaceKind
    words: tuple[str, ...]

    @property
    def phrases(self) -> tuple[str, ...]:
        return (self.name.lower(), *self.words)

    @property
    def own_words(self) -> set[str]:
        """The words of its name that say which place it is ("garage", "cheese")."""
        return {w for w in re.findall(r"[a-z]+", self.name.lower()) if w not in COMMON}


def place_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def parse_place(line: str) -> Place:
    found = PLACE_LINE.match(" ".join(line.split()))
    if found is None:
        raise ValueError(
            f"'{line}' isn't a place like 'Garage fridge (fridge): garage fridge, the garage'"
        )
    name, kind = found.group("name").strip(), found.group("kind").lower()
    if kind not in PLACE_KINDS:
        raise ValueError(f"'{name}' is a {kind}; a place is a fridge, freezer or aging")
    words = (" ".join(w.split()).lower() for w in (found.group("words") or "").split(","))
    return Place(place_id(name), name, kind, tuple(dict.fromkeys(w for w in words if w)))  # type: ignore[arg-type]


def parse_places(lines: Sequence[str]) -> list[Place]:
    places = [parse_place(line) for line in lines if line.strip()]
    if not places:
        raise ValueError("at least one place (the first is where 'the fridge' goes)")
    seen: set[str] = set()
    for place in places:
        if place.id in seen:
            raise ValueError(f"two places called '{place.name}'")
        seen.add(place.id)
        if not any(re.search(home_groups.FRIDGE.words, p) for p in place.phrases):
            raise ValueError(
                f"Themi may not notice '{place.name}' in a message: give it a word with "
                "fridge, freezer, drawer or cheese in it"
            )
    return places


class LeftoversSettings(HouseholdSettings):
    """FR1: the places the household keeps food, the first the default."""

    module: ClassVar[str] = "leftovers"
    row_title: ClassVar[str] = "Where food is kept"
    places: tuple[str, ...] = Field(
        default=DEFAULT_PLACES,
        title="Places",
        description=(
            "One per line: its name, its kind (fridge, freezer or aging) and the words that "
            "mean it, like 'Garage fridge (fridge): garage fridge, the fridge in the garage'. "
            "The first is where 'the fridge' goes. Freezers are only mentioned when asked; "
            "an aging place only on the day something in it is ready."
        ),
    )

    @field_validator("places")
    @classmethod
    def _places(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        lines = tuple(" ".join(line.split()) for line in value if line.strip())
        parse_places(lines)
        return lines

    def said(self) -> str:
        names = [place.name for place in parse_places(self.places)]
        return f"{len(names)} places" if len(names) > 1 else names[0]


class LeftoversPreferences(Preferences):
    """FR4: each person's own say in what the fridge list adds to their messages."""

    module: ClassVar[str] = "leftovers"
    fridge_in_morning: bool = Field(
        default=True,
        title="Fridge in my morning message",
        description="A line when something I put in the fridge is best today or ready today.",
        json_schema_extra={"row": "day-summary"},
    )


class WhichPlace(Exception):
    """Their words fit more than one place equally."""

    def __init__(self, places: list[Place]) -> None:
        super().__init__(", ".join(p.name for p in places))
        self.places = places


def match_place(places: Sequence[Place], said: str) -> Place:
    """The place their words name: the longest of a place's words found in them; none
    found, a place's own name word ("cheese", "garage"); nothing, the default (the first).
    Raises WhichPlace when two places fit equally."""
    text = f" {' '.join(re.findall(r'[a-z0-9]+', said.lower()))} "
    if not text.strip():
        return places[0]
    best, found = 0, []
    for place in places:
        size = max((len(p) for p in place.phrases if f" {' '.join(p.split())} " in text), default=0)
        if size > best:
            best, found = size, [place]
        elif size and size == best:
            found.append(place)
    if not found:
        words = set(text.split())
        found = [p for p in places if p.own_words & words]
    if len(found) > 1:
        raise WhichPlace(found)
    return found[0] if found else places[0]


# ----- days ----------------------------------------------------------------------------


def day_from(said: str, today: date) -> date | None:
    """The day their words name, counted from the household's day: '' is none; 'today',
    'tonight', 'tomorrow', 'in 2 days', 'the next two days', 'Thursday', 'next Monday',
    'a week', '3 weeks', or a date as 2026-12-10. Raises ValueError for anything else."""
    text = " ".join(said.lower().replace("-", " ").split()) if not _iso(said) else said.strip()
    if not text:
        return None
    if iso := _iso(text):
        return iso
    if text in ("today", "tonight", "this evening", "now"):
        return today
    if text in ("tomorrow", "tomorrow night"):
        return today + timedelta(days=1)
    if re.fullmatch(r"(?:the )?day after tomorrow", text):
        return today + timedelta(days=2)
    for n, name in enumerate(WEEKDAYS):
        found = re.fullmatch(rf"(?:by |on |this |(next) )?{name}", text)
        if found:
            ahead = (n - today.weekday()) % 7
            return today + timedelta(days=ahead + (7 if found.group(1) and ahead == 0 else 0))
    number = (
        r"(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten"
        r"|a couple of|couple of|a few|few)"
    )
    found = re.fullmatch(
        rf"(?:in |within |by |for )?(?:the )?(?:next )?{number} (day|week|month)s?", text
    )
    if found:
        count = int(found.group(1)) if found.group(1).isdigit() else NUMBERS[found.group(1)]
        days = {"day": 1, "week": 7, "month": 30}[found.group(2)] * count
        return today + timedelta(days=days)
    raise ValueError(f"'{said}' isn't a day Themi can work out")


def _iso(text: str) -> date | None:
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        return None


def day_words(day: date, today: date) -> str:
    if day == today:
        return "today"
    if day == today + timedelta(days=1):
        return "tomorrow"
    if day == today - timedelta(days=1):
        return "yesterday"
    if today < day < today + timedelta(days=7):
        return f"{day:%A}"
    return f"{day:%a %-d %b}"


# ----- items ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Item:
    id: int
    what: str
    kind: Kind
    amount: str
    servings: int | None
    place: str
    ready_on: date | None
    best_by: date | None
    guessed: bool
    for_member: int | None
    status: Status
    added_by: int | None
    added_at: datetime
    source: str

    def ready(self, today: date) -> bool:
        return self.ready_on is None or self.ready_on <= today


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _item(row: dict[str, Any]) -> Item:
    return Item(
        id=row["id"],
        what=row["what"],
        kind=row["kind"],
        amount=row["amount"],
        servings=row["servings"],
        place=row["place"],
        ready_on=_day(row["ready_on"]),
        best_by=_day(row["best_by"]),
        guessed=bool(row["guessed"]),
        for_member=row["for_member"],
        status=row["status"],
        added_by=row["added_by"],
        added_at=datetime.fromisoformat(row["added_at"]),
        source=row["source"],
    )


def clean_what(what: str) -> str:
    text = " ".join(what.split()).strip(" .")
    text = re.sub(r"^(?:the|a|an|some|our|my)\s+", "", text, flags=re.I)
    if not text:
        raise ToolFailed("Not saved: what is it?")
    return text[:MAX_WHAT]


def plural_verb(what: str) -> str:
    """'are' for the avocados, 'is' for the ramen and the hummus (a plain guess)."""
    last = what.split()[-1].lower() if what.split() else ""
    return "are" if last.endswith("s") and not last.endswith(("ss", "us")) else "is"


def check_text(item: Item) -> str:
    """FR5: "The ramen's past the day you gave it. Still there?" A guessed day was Themi's,
    so it's "its best-by day" then."""
    day = "its best-by day" if item.guessed else "the day you gave it"
    if plural_verb(item.what) == "are":
        day = "their best-by day" if item.guessed else "the day you gave them"
        return f"The {item.what} are past {day}. Still there?"
    return f"The {item.what}'s past {day}. Still there?"


def _and(parts: Sequence[str]) -> str:
    if len(parts) < 3:
        return ", and ".join(parts)
    return ", ".join(parts[:-1]) + f", and {parts[-1]}"


def soonest(item: Item) -> tuple[date, str]:
    return (item.best_by or date.max, item.what.lower())


class Leftovers:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db

    def install(self) -> None:
        s = self.services
        s.provide(keys.leftovers, self)
        s.tools.register(add_to_fridge)
        s.tools.register(fridge_update)
        s.tools.register(show_fridge)
        s.text_group_sources.append(self.named_groups)  # EV3
        s.button_handlers[CHECK_KIND] = self.on_button

    # ----- FR5: one check after the best-by day ------------------------------------------

    async def check(self) -> None:
        """FR5, hourly: an item past its best-by day is asked about once, to whoever added
        it, the morning after; 7 days past it, it's marked gone without a word. Never a
        freezer's or an aging place's."""
        today = self.today()
        members = {m.id: m for m in self.store.list_members()}
        rows = self.db.query(
            "SELECT * FROM fridge_items WHERE status = 'in' AND best_by IS NOT NULL "
            "AND best_by < ? ORDER BY best_by, id",
            (today.isoformat(),),
        )
        for row in rows:
            item = _item(row)
            assert item.best_by is not None
            if self.place(item.place).kind != "fridge":
                continue
            if today >= item.best_by + GONE_AFTER:
                self.done(item, "gone", None)
                continue
            member = members.get(item.added_by or 0)
            if row["checked_at"] is not None or member is None:
                continue
            self.db.execute(
                "UPDATE fridge_items SET checked_at = ? WHERE id = ?",
                (to_utc_iso(clock.now()), item.id),
            )
            tap = {"item": item.id}
            end = datetime.combine(today + timedelta(days=1), datetime.min.time(), self.tz())
            await self.services.outbox.send(
                member,
                check_text(item),
                priority=Priority.LOW,  # waits for a good moment that day
                kind=CHECK_KIND,
                buttons=[
                    Button("Eaten", CHECK_KIND, {**tap, "choice": "eaten"}),
                    Button("Tossed", CHECK_KIND, {**tap, "choice": "tossed"}),
                    Button("Still good", CHECK_KIND, {**tap, "choice": "good"}),
                ],
                dedupe_key=f"fridge-check-{item.id}",
                expires=end,  # none came that day: dropped, not stacked
            )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        item = self.get(int(payload["item"]))
        choice = payload.get("choice")
        buttons: list[Button] = []
        if item is None or item.status != "in":
            text = "That one's already off the list."
        elif choice == "eaten":
            self.done(item, "eaten", event.member)
            text = f"Marked the {item.what} eaten."
        elif choice == "tossed":
            self.done(item, "tossed", event.member)
            text = f"Took the {item.what} off the list."
        elif choice == "good":
            text = f"Good to know. Best by when, for the {item.what}? Or tell me a day."
            buttons = [
                Button(label, CHECK_KIND, {"item": item.id, "choice": "days", "days": n})
                for n, label in CHECK_DAYS
            ]
        elif choice == "days":
            day = self.today() + timedelta(days=max(1, int(payload.get("days") or 1)))
            self.change(item, best_by=day, guessed=False)
            text = f"Okay, the {item.what} is best by {day_words(day, self.today())}."
        else:
            return
        message_id = event.button.message_id
        if message_id is not None:
            await self.services.outbox.edit(event.member, message_id, text, buttons)

    # ----- the household's day and places ------------------------------------------------

    def tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def today(self, now: datetime | None = None) -> date:
        return household_day(self.store.list_members(), now or clock.now(), self.tz())

    def places(self) -> list[Place]:
        return parse_places(self.store.household(LeftoversSettings).places)

    def place(self, place_id: str) -> Place:
        """The place an item is in; one no longer there is the default."""
        places = self.places()
        return next((p for p in places if p.id == place_id), places[0])

    def find_place(self, said: str) -> Place:
        return match_place(self.places(), said)

    def best_by_for(
        self,
        place: Place,
        kind: Kind,
        today: date,
        *,
        ready_on: date | None,
        best_by: date | None,
        guessed: bool,
    ) -> tuple[date | None, bool]:
        """FR2: the day it's best by, and whether Themi chose it. A day they gave is kept; an
        aging place keeps only its ready day; a freezer is about 3 months on; a ripening item
        is best 2 days after it's ready; anything else gets the kind's household guess."""
        if best_by is not None:
            return best_by, guessed
        if place.kind == "aging":
            return None, False
        if place.kind == "freezer":
            return today + FREEZER_KEEPS, True
        if kind == "ripening" and ready_on is not None:
            return ready_on + RIPE_FOR, True
        return today + timedelta(days=GUESS_DAYS[kind]), True

    # ----- items -----------------------------------------------------------------------------

    def add(
        self,
        by: Member | None,
        what: str,
        *,
        kind: Kind = "leftover",
        place: Place | None = None,
        amount: str = "",
        servings: int | None = None,
        ready_on: date | None = None,
        best_by: date | None = None,
        guessed: bool = False,
        for_member: Member | None = None,
        source: str = "said",
    ) -> Item:
        if kind not in KINDS:
            raise ValueError(f"an item is a leftover, use_soon or ripening, not {kind!r}")
        if source not in SOURCES:
            raise ValueError(f"an item comes from one of {', '.join(SOURCES)}")
        place = place or self.places()[0]
        item_id = self.db.execute(
            "INSERT INTO fridge_items (what, kind, amount, servings, place, ready_on, best_by, "
            "guessed, for_member, added_by, added_at, source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_what(what),
                kind,
                " ".join(amount.split())[:MAX_AMOUNT],
                servings if servings and servings > 0 else None,
                place.id,
                ready_on.isoformat() if ready_on else None,
                best_by.isoformat() if best_by else None,
                int(guessed),
                for_member.id if for_member else None,
                by.id if by else None,
                to_utc_iso(clock.now()),
                source,
            ),
        )
        item = self.get(item_id)
        assert item is not None
        return item

    def get(self, item_id: int) -> Item | None:
        row = self.db.one("SELECT * FROM fridge_items WHERE id = ?", (item_id,))
        return _item(row) if row else None

    def items(self) -> list[Item]:
        """What's in, soonest best-by first."""
        rows = self.db.query("SELECT * FROM fridge_items WHERE status = 'in'")
        return sorted(map(_item, rows), key=soonest)

    def named_groups(self, member: Member, text: str) -> set[str]:
        """EV3: "we finished the lasagna" names what's in the fridge, so its tools come."""
        named = any(names_title(text, item.what) for item in self.items())
        return {home_groups.FRIDGE.name} if named else set()

    def in_place(self, place: Place) -> list[Item]:
        return [i for i in self.items() if self.place(i.place).id == place.id]

    def find(self, said: str) -> list[Item]:
        """The items in that their words name: every word of the item's name in them, or
        theirs in its name ("the ramen" for "leftover ramen")."""
        words = set(re.findall(r"[a-z0-9]+", said.lower())) - {"the", "a", "an", "some", "of"}
        if not words:
            return []
        found = []
        for item in self.items():
            name = set(re.findall(r"[a-z0-9]+", item.what.lower())) - {"the", "a", "an", "of"}
            if name and (name <= words or words <= name):
                found.append(item)
        return found

    def done(self, item: Item, status: Status, by: Member | None) -> Item:
        self.db.execute(
            "UPDATE fridge_items SET status = ?, done_by = ?, done_at = ? WHERE id = ?",
            (status, by.id if by else None, to_utc_iso(clock.now()), item.id),
        )
        changed = self.get(item.id)
        assert changed is not None
        return changed

    def use_some(self, item: Item, servings: int, by: Member | None) -> Item:
        """Some of it eaten: fewer servings left, and at none it's eaten."""
        left = (item.servings or 0) - max(1, servings)
        if item.servings is None or left <= 0:
            return self.done(item, "eaten", by)
        self.db.execute("UPDATE fridge_items SET servings = ? WHERE id = ?", (left, item.id))
        changed = self.get(item.id)
        assert changed is not None
        return changed

    def change(self, item: Item, **values: Any) -> Item:
        """Its place, days, name or amount, as given."""
        allowed = {"place", "ready_on", "best_by", "what", "amount", "guessed", "servings"}
        sets = {k: v for k, v in values.items() if k in allowed}
        if not sets:
            return item
        stored = {
            k: (v.isoformat() if isinstance(v, date) else int(v) if isinstance(v, bool) else v)
            for k, v in sets.items()
        }
        assignments = ", ".join(f"{k} = ?" for k in stored)
        self.db.execute(
            f"UPDATE fridge_items SET {assignments} WHERE id = ?", (*stored.values(), item.id)
        )
        changed = self.get(item.id)
        assert changed is not None
        return changed

    def for_meals(self, member: Member | None, today: date) -> list[Item]:
        """FR3: what a meal could use, soonest first: ready (a ripening item from its ready
        day), not in a freezer, and the household's or this person's own."""
        return [
            i
            for i in self.items()
            if i.ready(today)
            and self.place(i.place).kind != "freezer"
            and (i.for_member is None or (member is not None and i.for_member == member.id))
        ]

    def where(self, item: Item) -> str:
        """'the fridge' for the default place, else 'the garage fridge'."""
        return self.where_place(self.place(item.place))

    def where_place(self, place: Place) -> str:
        return "the fridge" if place.id == self.places()[0].id else f"the {place.name.lower()}"

    def meal_lines(self, member: Member | None, today: date) -> list[str]:
        return [
            f"- {self.describe(i, today)} ({self.where(i)})" for i in self.for_meals(member, today)
        ]

    def reminder_line(self, member: Member, today: date) -> str | None:
        """FR3: one line for a meal reminder that's going anyway: the soonest item."""
        items = self.for_meals(member, today)
        if not items:
            return None
        return f"There's {items[0].what} in {self.where(items[0])} if you want something quick."

    def due_today(self, item: Item, day: date) -> str | None:
        """FR4: "best" or "ready" when the item is best by or ready that day, else None.
        Never a freezer's; an aging place's only on its ready day."""
        kind = self.place(item.place).kind
        if kind == "freezer":
            return None
        if kind != "aging" and item.best_by == day:
            return "best"
        if item.ready_on == day:
            return "ready"
        return None

    def morning_line(self, member: Member, day: date) -> str | None:
        """FR4: "In the fridge: the ramen is best today, and the avocados are ready." What
        this person added that's best or ready that day, a sentence for each place (Michael:
        only the person who added it). None with nothing to say or the preference off."""
        if not self.store.preferences(member.id, LeftoversPreferences).fridge_in_morning:
            return None
        by_place: dict[str, list[str]] = {p.id: [] for p in self.places()}
        for item in self.items():
            if item.added_by != member.id:
                continue
            due = self.due_today(item, day)
            if due is None:
                continue
            verb = plural_verb(item.what)
            words = "is best today" if due == "best" else "is ready"
            if verb == "are":
                words = words.replace("is ", "are ", 1)
            by_place[self.place(item.place).id].append(f"the {item.what} {words}")
        sentences = [
            f"In {self.where_place(self.place(place))}: {_and(parts)}."
            for place, parts in by_place.items()
            if parts
        ]
        return " ".join(sentences) if sentences else None

    def wall_items(self, day: date) -> list[tuple[Item, str]]:
        """FR4: the household's own items best or ready that day, soonest first: the wall is
        shared, so never someone's own."""
        out = []
        for item in self.items():
            due = self.due_today(item, day) if item.for_member is None else None
            if due is not None:
                out.append((item, due))
        return out

    # ----- words -----------------------------------------------------------------------------

    def describe(self, item: Item, today: date) -> str:
        amount = item.amount or (
            f"{item.servings} serving{'s' if item.servings != 1 else ''}" if item.servings else ""
        )
        parts = [f"{item.what}" + (f" ({amount})" if amount else "")]
        if item.ready_on is not None and item.ready_on > today:
            parts.append(f"ready {day_words(item.ready_on, today)}")
        if item.best_by is not None:
            guess = ", a guess" if item.guessed else ""
            parts.append(f"best by {day_words(item.best_by, today)}{guess}")
        if item.for_member is not None:
            owner = next((m for m in self.store.list_members() if m.id == item.for_member), None)
            if owner is not None:
                parts.append(f"{owner.name}'s")
        return ", ".join(parts)

    def listing(self, place: Place | None, *, quiet_too: bool) -> str:
        """`show_fridge`: by place, soonest first; freezers only when asked or named."""
        today = self.today()
        places = [place] if place else self.places()
        lines = []
        for p in places:
            if place is None and p.kind == "freezer" and not quiet_too:
                continue
            items = self.in_place(p)
            if not items:
                if place is not None:
                    lines.append(f"{p.name}: nothing noted.")
                continue
            lines.append(f"{p.name}:")
            lines += [f"- {self.describe(i, today)}" for i in items]
        if not lines:
            return "Nothing noted in the fridge to get to."
        return "\n".join(lines)


# ----- tools ---------------------------------------------------------------------------

ADD_DESCRIPTION = (
    "Note one particular thing in a fridge or freezer to eat by a day: leftovers ('a serving "
    "of soup, eat in the next 2 days'), something opened to use soon ('half a block of tofu'), "
    "or fruit ripening ('the pears will be ripe Saturday'). Not stock levels (that's "
    "update_pantry, which also keeps use-by dates for things outside the fridge and freezer, "
    "like bread or a jar on the shelf). When they give no day ('use it soon', or nothing), "
    "pick a plain household guess and set guessed: cooked leftovers 3 days, opened tofu 3 "
    "days, cut fruit 2 days, ripe avocados 2 days; never ask them by when. Leftovers from "
    "takeout or a delivery ('half the pad thai is left') go here too, source takeout; "
    "don't ask about leftovers after an order."
)
ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "what": {"type": "string", "description": "The food, plainly: 'ramen', 'tofu'."},
        "kind": {
            "type": "string",
            "enum": list(KINDS),
            "description": "leftover (cooked or takeout), use_soon (opened or perishable), "
            "ripening (not ready yet).",
        },
        "amount": {"type": "string", "description": "Their words ('half a block'), or ''."},
        "servings": {"type": "integer", "description": "How many servings, 0 if not said."},
        "place": {
            "type": "string",
            "description": "Their words for where ('garage fridge', 'freezer'), or '' for the "
            "fridge.",
        },
        "ready_on": {
            "type": "string",
            "description": "When it's ready, in their words ('tomorrow', 'Saturday'), or ''.",
        },
        "best_by": {
            "type": "string",
            "description": "When to eat it by, in their words ('in the next 2 days', "
            "'Thursday', 'tonight'), or ''.",
        },
        "guessed": {
            "type": "boolean",
            "description": "True when they gave no day and best_by is your guess.",
        },
        "for_me": {
            "type": "boolean",
            "description": "True only when they said it's theirs ('that's mine for lunch').",
        },
        "source": {
            "type": "string",
            "enum": list(SOURCES),
            "description": "said, or cooking (left from something they just cooked), or "
            "takeout (left from a takeout or delivery order).",
        },
    },
    "required": [
        "what",
        "kind",
        "amount",
        "servings",
        "place",
        "ready_on",
        "best_by",
        "guessed",
        "for_me",
        "source",
    ],
    "additionalProperties": False,
}


def _leftovers(ctx: ToolContext) -> Leftovers:
    found = ctx.services.maybe(keys.leftovers)
    assert found is not None
    return found


def _place(leftovers: Leftovers, said: str) -> Place:
    try:
        return leftovers.find_place(said)
    except WhichPlace as exc:
        names = " or ".join(p.name for p in exc.places)
        raise ToolAsks(
            f"Not saved: '{said}' could be {names}. Ask which, then call again with its name.",
            f"Which one: {names}?",
        ) from exc


# EV9: "We finished the lasagna", "the bread on the counter": not things to note in a fridge
GONE = re.compile(
    r"\b(?:finished|ate|eaten|used up|polished off|threw (?:it |them )?out|tossed|"
    r"(?:is|are|it's) gone)\b",
    re.IGNORECASE,
)
OUTSIDE = re.compile(r"\b(?:counter|pantry|shelf|cupboard|cabinet|bread ?box|fruit bowl)\b", re.I)


def _not_for_the_fridge(ctx: ToolContext, leftovers: Leftovers, items: list[dict]) -> None:
    said = ctx.request_text
    for entry in items:
        what = str(entry.get("what") or "")
        if GONE.search(said) and what and leftovers.find(what):
            raise ToolFailed(
                f"Not saved: they said the {what} is finished, and it's on the fridge list "
                "already: fridge_update with action eaten (or tossed)."
            )
        where = OUTSIDE.search(f"{entry.get('place') or ''} {said}")
        if where and where[0].lower() not in " ".join(p.name.lower() for p in leftovers.places()):
            raise ToolFailed(
                f"Not saved: the {where[0].lower()} isn't a fridge or freezer. Food kept outside "
                "them, with its use-by day, is update_pantry's."
            )


@tool("add_to_fridge", ADD_DESCRIPTION, {"items": {"type": "array", "items": ITEM_SCHEMA}})
async def add_to_fridge(ctx: ToolContext, args: dict[str, Any]) -> str:
    leftovers = _leftovers(ctx)
    today = leftovers.today()
    _not_for_the_fridge(ctx, leftovers, list(args["items"]))
    lines = []
    places = [_place(leftovers, str(e.get("place") or "")) for e in args["items"]]  # all or none
    for entry, place in zip(args["items"], places, strict=True):
        try:
            ready_on = day_from(str(entry.get("ready_on") or ""), today)
            best_by = day_from(str(entry.get("best_by") or ""), today)
        except ValueError as exc:
            lines.append(f"{entry.get('what')}: not saved ({exc})")
            continue
        kind: Kind = entry.get("kind") if entry.get("kind") in KINDS else "leftover"
        best_by, guessed = leftovers.best_by_for(
            place,
            kind,
            today,
            ready_on=ready_on,
            best_by=best_by,
            guessed=bool(entry.get("guessed")),
        )
        item = leftovers.add(
            ctx.member,
            str(entry.get("what") or ""),
            kind=kind,
            place=place,
            amount=str(entry.get("amount") or ""),
            servings=int(entry.get("servings") or 0) or None,
            ready_on=ready_on,
            best_by=best_by,
            guessed=guessed,
            for_member=ctx.member if entry.get("for_me") else None,
            source=entry.get("source") if entry.get("source") in SOURCES else "said",
        )
        line = f"Noted in the {place.name.lower()}: {leftovers.describe(item, today)}."
        if item.guessed and item.best_by is not None and place.kind != "freezer":
            line += SAY_IT_BACK.format(day=day_words(item.best_by, today))
        lines.append(line)
    return "\n".join(lines)


@tool(
    "fridge_update",
    "Change one thing on the fridge list (add_to_fridge noted it): eaten, tossed, some of it "
    "eaten ('we had one of the two servings'), moved to another place or day ('put the soup "
    "in the freezer', 'good till Sunday'), not_ready ('the avocados need another day': days "
    "is how many more), or renamed.",
    {
        "item": {"type": "string", "description": "Their words for it: 'the ramen'."},
        "action": {
            "type": "string",
            "enum": ["eaten", "tossed", "some_eaten", "moved", "not_ready", "renamed"],
        },
        "days": {"type": "integer", "description": "For not_ready: how many more days; else 0."},
        "servings_eaten": {"type": "integer", "description": "For some_eaten; 0 otherwise."},
        "place": {"type": "string", "description": "For moved: the new place, or ''."},
        "ready_on": {"type": "string", "description": "For moved: the new ready day, or ''."},
        "best_by": {"type": "string", "description": "For moved: the new best-by day, or ''."},
        "new_name": {"type": "string", "description": "For renamed; '' otherwise."},
        "just_now": {
            "type": "boolean",
            "description": "For eaten or some_eaten: true when they're eating it now or just "
            "did (it counts as a meal).",
        },
    },
)
async def fridge_update(ctx: ToolContext, args: dict[str, Any]) -> str:
    leftovers = _leftovers(ctx)
    said = str(args.get("item") or "")
    found = leftovers.find(said)
    if not found:
        raise ToolFailed(f"Nothing on the fridge list matches '{said}'.")
    if len(found) > 1:
        names = " or ".join(i.what for i in found)
        raise ToolAsks(f"'{said}' could be {names}: ask which.", f"Which one: {names}?")
    item, action, today = found[0], str(args.get("action") or ""), leftovers.today()
    meals = ctx.services.maybe(keys.meals)
    if action in ("eaten", "some_eaten") and args.get("just_now") and meals is not None:
        meals.log_eaten(ctx.member, item.what)  # FR3: eating it now is a meal
    if action in ("eaten", "tossed"):
        leftovers.done(item, action, ctx.member)  # type: ignore[arg-type]
        return f"{item.what}: {action}, off the list."
    if action == "some_eaten":
        item = leftovers.use_some(item, int(args.get("servings_eaten") or 1), ctx.member)
        if item.status == "eaten":
            return f"{item.what}: all eaten, off the list."
        return f"{leftovers.describe(item, today)}: left."
    if action == "not_ready":
        more = timedelta(days=max(1, int(args.get("days") or 1)))
        item = leftovers.change(
            item,
            ready_on=max(item.ready_on or today, today) + more,
            **({"best_by": item.best_by + more} if item.best_by else {}),
        )
        return f"{leftovers.describe(item, today)}."
    if action == "renamed":
        item = leftovers.change(item, what=clean_what(str(args.get("new_name") or "")))
        return f"Now called {item.what}."
    if action == "moved":
        changes: dict[str, Any] = {}
        if str(args.get("place") or "").strip():
            place = _place(leftovers, str(args["place"]))
            changes["place"] = place.id
            if place.kind == "freezer":  # FR2: kept, about 3 months on
                changes["best_by"], changes["guessed"] = today + FREEZER_KEEPS, True
        try:
            if ready := day_from(str(args.get("ready_on") or ""), today):
                changes["ready_on"] = ready
            if best := day_from(str(args.get("best_by") or ""), today):
                changes["best_by"], changes["guessed"] = best, False
        except ValueError as exc:
            raise ToolFailed(f"Not changed: {exc}.") from exc
        if not changes:
            raise ToolFailed("Not changed: moved needs a place or a day.")
        item = leftovers.change(item, **changes)
        where = leftovers.place(item.place).name
        return f"{where}: {leftovers.describe(item, today)}."
    raise ToolFailed(f"Not changed: '{action}' isn't something fridge_update does.")


@tool(
    "show_fridge",
    "What's on the fridge list to get to, by place, soonest first. place: their words for one "
    "place ('garage fridge', 'freezer'), or '' for every place (freezers left out unless "
    "asked about).",
    {"place": {"type": "string"}},
)
async def show_fridge(ctx: ToolContext, args: dict[str, Any]) -> str:
    leftovers = _leftovers(ctx)
    said = " ".join(str(args.get("place") or "").lower().split())
    place = _place(leftovers, said) if said and said not in EVERY_FRIDGE else None
    return leftovers.listing(place, quiet_too=False)


class LeftoversModule(Module):
    """FR1: food in the fridges and freezers to get to, each with the day it's best by."""

    name = "leftovers"
    title = "Leftovers"
    group = FRIDGE
    icon = icons.PARCEL
    summary = "Keeps a list of food in the fridge to get to, and the day each is best by."
    outside = STAYS_HOME
    sample = (
        Said("there's half a lasagna in the fridge", me=True),
        Said("Noted. I'll call it best by Sunday, if that sounds right."),
        Said("The lasagna's past Sunday. Still there?"),
        Said("we ate it", me=True),
    )
    aliases = (
        "fridge",
        "refrigerator",
        "freezer",
        "deep freeze",
        "chest freezer",
        "icebox",
        "cooler",
        "leftovers",
    )
    tool_groups = (home_groups.FRIDGE,)
    household = LeftoversSettings
    preferences = LeftoversPreferences
    message_kinds = (
        MessageKind(CHECK_KIND, "receptivity", held_by=("trip",)),
    )  # FR5: low stakes, timing only
    migrations = Path(__file__).parent / "leftovers_schema"
    ownership = own.tables(  # MG1
        {
            "fridge_items": own.HOUSEHOLD,
        }
    )

    def install(self, ctx: ModuleContext) -> None:
        leftovers = ctx.provide(Leftovers(ctx.services))
        leftovers.install()
        ctx.periodic("leftovers.checks", CHECK_EVERY, leftovers.check)  # FR5
