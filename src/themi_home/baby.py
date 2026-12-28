"""KB1: the Baby stage's logs. Feeds, sleep, diapers, doses, growth and notes, said in a few
words ("fed 4oz", "down for a nap", "wet diaper") and read back ("when did she last eat?").

The baby is a profile the parents log for, not a user. Replies are one short line, with no
totals or judgments unless asked. The details are encrypted; a question about a stretch of
days ("how did she sleep this week?") gives the model a summary, never the rows."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, ClassVar, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from themi import clock
from themi.accounts import Child, Member
from themi.accounts.household import HouseholdSettings
from themi.accounts.setting import setting
from themi.channels.events import Button, InboundEvent
from themi.channels.kinds import MessageKind
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, ToolGroup, tool
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import ModuleContext, Said, icons
from themi_home import keys
from themi_home.children import Children, StageModule

KINDS = ("feed", "sleep", "wake", "diaper", "dose", "growth", "note", "bath", "away", "home")
SIDES = ("left", "right", "both")
DIAPERS = ("wet", "dirty", "both")
DIRTY = ("dirty", "both")
BUTTON = "baby_log"  # KB2: the one-tap log buttons' kind
NIGHT_STARTS = time(20, 0)  # a night runs from 8pm...
NIGHT_ENDS = time(7, 0)  # ...to 7am
# Kinds a button may log in one tap: a dose never (KB5 asks before a second one), nor growth
# or a note, which need their words.
TAPPABLE = ("feed", "sleep", "wake", "diaper")
# KB13: what the wall's card logs: from the opened card, a bath and time away.
ON_CARD = (*TAPPABLE, "bath", "away", "home")
# F91: what Undo may remove. Never a dose: with it gone, the double-dose guard wouldn't know.
UNDOABLE = tuple(k for k in KINDS if k != "dose")
LOGGED = tuple(k for k in KINDS if k not in ("away", "home"))  # log_child's (KB13: child_away)
UNDO_FOR = timedelta(minutes=10)  # how long the wall and the sitter card offer it
RECENT_AMOUNTS = 3  # the picker: the last few amounts used, and a step either side
QUESTIONS = {"feed": "How much?", "diaper": "What kind?", "away": "Where to?"}
# KB14: a feed's, by how she's fed
FEED_QUESTIONS = {"nursing": "Which side?", "both": "Bottle or side?"}
FED = {"": "As her log shows", "bottles": "Bottles", "nursing": "Nursing", "both": "Both"}
PLACES = (("Grandparents'", "grandparents'"), ("Daycare", "daycare"), ("Somewhere else", ""))
NO_AMOUNT = "No amount"
CHAT_QUESTIONS = {"feed": "How much did she have?", "diaper": "Wet, dirty or both?"}
# F93: a button's one word, and its picture in chat. At most eight characters in chat, so the
# three sit on one row (`channels.buttons.SHORT_LABEL`).
WORDS = {"feed": "Feed", "diaper": "Diaper", "sleep": "Nap", "wake": "She's up"}
CHAT_LABELS = {
    **{"feed": "🍼 Feed", "diaper": "🧷 Diaper", "sleep": "🌙 Nap", "wake": "☀️ Up"},
    "home": "🏠 Home",  # KB13: in the nap's place while she's away
}
CHAT_UNDO = "↩️ Undo"
# What each kind's details may hold (anything else is dropped).
SAID = ("amount", "side", "diaper", "medicine", "dose", "weight", "length")  # log_child's
FIELDS = (*SAID, "text", "place", "slept", "fed", "wet", "dirty")  # KB13: from "place" on


@dataclass(frozen=True)
class ChildLog:
    id: int
    child_id: int
    kind: str
    details: dict[str, str]
    at: datetime
    logged_by: int | None
    by_name: str  # who logged it, as they're called (a sitter has no member, KB9)
    made: str = ""  # when it was written down (`at` may be earlier), as stored

    @property
    def key(self) -> str:
        """F91: names this log to Undo. Its time too: SQLite gives a deleted log's number to
        the next one."""
        return f"{self.id}@{self.made}"


def _lines(value: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(" ".join(v.split()) for v in value if v.strip())


class BabySettings(HouseholdSettings):
    """KB9: what the sitter card shows, as the parents wrote it."""

    module: ClassVar[str] = "children_baby"
    row_order: ClassVar[int] = 20
    fed: Literal["", "bottles", "nursing", "both"] = setting(  # KB14
        "",
        "How she's fed",
        "What the feed button asks: how much, which side, or either.",
        choices=FED,
    )
    sitter_routine: tuple[str, ...] = Field(
        default=(),
        title="Her routine, for a sitter",
        description="A line each, with its time: '7:00 Bottle, 4 to 5oz, warmed'.",
    )
    allergies: str = Field(
        default="",
        title="Allergies",
        description="As her doctor told you. Empty: the card says to ask before any food.",
    )
    good_to_know: tuple[str, ...] = Field(
        default=(), title="Good to know", description="'Spare pacifier in the blue bag'."
    )
    contacts: tuple[str, ...] = Field(
        default=(),
        title="Who to call",
        description="A line each: 'Erin (555) 010-2231', 'Pediatrician after hours ...'.",
    )

    @field_validator("sitter_routine", "good_to_know", "contacts")
    @classmethod
    def _tidy(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _lines(value)


# ----- times in words ---------------------------------------------------------------------

_AGO = re.compile(
    r"^(?:about |around )?(?P<n>\d+(?:\.\d+)?|an?|half an?|a half)\s*"
    r"(?P<unit>m|mins?|minutes?|h|hrs?|hours?)\s+ago$"
)
_CLOCK = re.compile(
    r"^(?:at\s+|around\s+|about\s+)?(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[ap])?\.?m?\.?$"
)


def when_from_words(words: str, now: datetime, zone: ZoneInfo) -> datetime:
    """The moment they meant: '' or 'now', '20 minutes ago', 'an hour ago', '3:10', '3pm'.
    A clock time is the latest one not after now (a 3:10 said at 1am is yesterday's
    afternoon). Raises ValueError for words it can't place, or a time still to come."""
    said = " ".join(words.lower().replace("just now", "now").split())
    if said in ("", "now", "right now"):
        return now
    if match := _AGO.match(said):
        n = match["n"]
        amount = 1.0 if n in ("a", "an") else 0.5 if n.startswith(("half", "a half")) else float(n)
        unit = timedelta(hours=1) if match["unit"].startswith("h") else timedelta(minutes=1)
        return now - amount * unit
    if match := _CLOCK.match(said):
        hour, minute = int(match["h"]), int(match["m"] or 0)
        if hour > 23 or minute > 59 or (match["ap"] and not 1 <= hour <= 12):
            raise ValueError(words)
        if match["ap"]:
            hours = [hour % 12 + (12 if match["ap"] == "p" else 0)]
        elif hour <= 12:
            hours = [hour % 12, hour % 12 + 12]
        else:
            hours = [hour]
        local = now.astimezone(zone)
        moments = [
            datetime.combine(local.date() - timedelta(days=back), time(h, minute), zone)
            for back in (0, 1)
            for h in hours
        ]
        past = [m for m in moments if m <= local + timedelta(minutes=1)]
        return max(past).astimezone(now.tzinfo)
    raise ValueError(words)


def clock_words(moment: datetime, now: datetime, zone: ZoneInfo) -> str:
    """'3:10', or 'yesterday at 11:40' when it wasn't today."""
    local, today = moment.astimezone(zone), now.astimezone(zone).date()
    words = f"{local.hour % 12 or 12}:{local.minute:02d}"
    if local.date() == today:
        return words
    if local.date() == today - timedelta(days=1):
        return f"yesterday at {words}"
    return f"{local:%a} at {words}"


def at_words(moment: datetime, now: datetime, zone: ZoneInfo) -> str:
    """'at 3:10', 'yesterday at 11:40'."""
    words = clock_words(moment, now, zone)
    return words if " at " in words else f"at {words}"


def length_words(span: timedelta) -> str:
    """'45 minutes', '1 hour 20 minutes', '3 hours'."""
    minutes = max(0, round(span.total_seconds() / 60))
    hours, minutes = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes or not hours:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    return " ".join(parts)


def button_label(kind: str, *, night: bool = False) -> str:
    """F89: what a tap does, never read as how she is now: 'Log a feed', 'Log a diaper',
    'Down for a nap' ('Down to sleep' at night), 'She's up'."""
    if kind == "sleep":
        return "Down to sleep" if night else "Down for a nap"
    if kind == "wake":
        return "She's up"
    if kind == "home":
        return "She's back home"
    return f"Log a {kind}"  # F91, F92: how much, or which, is asked next


_AMOUNT = re.compile(r"^(\d+(?:\.\d+)?)\s*(oz|ounces?|mls?)\.?$", re.IGNORECASE)


def measured(amount: str) -> tuple[float, str] | None:
    """'4 ounces' -> (4.0, 'oz'); None for what isn't a plain amount."""
    found = _AMOUNT.match(amount.strip())
    if found is None:
        return None
    return float(found[1]), "ml" if found[2].lower().startswith("ml") else "oz"


@dataclass(frozen=True)
class Slider:
    """F95: how much she had, on a card, from the last feed's amount: ounces by the half, or
    ml by the ten for who logs ml (KB14)."""

    at: float  # where it starts
    least: float = 1.0
    most: float = 8.0
    step: float = 0.5
    unit: str = "oz"

    @property
    def name(self) -> str:
        """What a form sends it as: which says the unit too."""
        return "ounces" if self.unit == "oz" else "ml"

    @property
    def unit_word(self) -> str:
        return "ounces" if self.unit == "oz" else "milliliters"

    @property
    def marks(self) -> range:
        return range(int(self.least), int(self.most) + 1, 1 if self.unit == "oz" else 30)

    def mark(self, amount: int) -> str:
        """A stop's number; every other one's in ml, which has no room for them all."""
        return str(amount) if self.unit == "oz" or amount % 60 == 0 else ""

    def holds(self, amount: float) -> bool:
        return self.least <= amount <= self.most and amount % self.step == 0


START = {"oz": Slider(4.0), "ml": Slider(120.0, 30.0, 240.0, 10.0, "ml")}
ML_PER_OZ = 30  # near enough, as a bottle's own marks have it


def slider_from(recent: list[str]) -> Slider:
    """F95: from the latest amount it can read (`recent`, latest first), to the nearest step;
    4oz, or 120ml, with none."""
    found = next((size for a in recent if (size := measured(a))), None)
    if found is None:
        return START["oz"]
    value, unit = found
    whole = START[unit]
    nearest = round(value / whole.step) * whole.step
    return replace(whole, at=min(max(nearest, whole.least), whole.most))


def slid(form: Mapping[str, str]) -> str:
    """What a card's slider logs: {'ounces': '4.5'} -> '4.5oz', {'ml': '120'} -> '120ml'; ''
    for what it can't have said."""
    for slider in START.values():
        if said := str(form.get(slider.name, "")):
            try:
                value = float(said)
            except ValueError:
                return ""
            return f"{value:g}{slider.unit}" if slider.holds(value) else ""
    return ""


def feeding(feeds: list[dict[str, str]]) -> str:
    """KB14: how she's fed, from her feeds' details: "bottles" (one with an amount), "nursing"
    (a side and no amount), "both", or "" when none says."""
    bottles = any(f.get("amount") for f in feeds)
    nursed = any(f.get("side") and not f.get("amount") for f in feeds)
    return "both" if bottles and nursed else "bottles" if bottles else "nursing" if nursed else ""


def feed_amounts(recent: list[str], most: int = 5) -> list[str]:
    """F91: the amounts to pick from in chat, smallest first: the last few different ones
    (`recent`, latest first), and a step up and down from the latest while there's room
    (`most`)."""
    sizes: list[tuple[float, str]] = []
    other: list[str] = []
    for amount in recent:
        size = measured(amount)
        if len(sizes) + len(other) < RECENT_AMOUNTS:
            if size is None and amount not in other:
                other.append(amount)
            elif size is not None and size not in sizes:
                sizes.append(size)
    latest = measured(recent[0]) if recent else None
    if latest is not None:
        value, unit = latest
        step = (30.0 if value > 60 else 10.0) if unit == "ml" else (1.0 if value > 2 else 0.5)
        for size in ((value + step, unit), (value - step, unit)):
            room = len(sizes) + len(other) < most
            if room and size[0] > 0 and size not in sizes:
                sizes.append(size)
    sizes.sort(key=lambda s: s[0] * (30 if s[1] == "oz" else 1))
    return [f"{value:g}{unit}" for value, unit in sizes] + other


def undo_label(entry: ChildLog) -> str:
    """'Undo 4oz feed', 'Undo wet diaper', 'Undo asleep': which log it takes back."""
    if entry.kind == "feed":
        what = entry.details.get("amount", "") or what_words("feed", entry.details)
        return "Undo feed" if what == "a feed" else f"Undo {what} feed"
    words = {"sleep": "asleep", "wake": "awake", "bath": "bath", "away": "away"}
    return f"Undo {words.get(entry.kind) or what_words(entry.kind, entry.details)}"


def what_words(kind: str, details: dict[str, str]) -> str:
    """What a log says, short: '4oz, left side', 'down', 'wet diaper', 'Tylenol 2.5ml'."""
    if kind == "feed":
        side = details.get("side", "")
        sides = {"left": "left side", "right": "right side", "both": "both sides"}
        parts = [details.get("amount", ""), sides.get(side, side)]
        return ", ".join(p for p in parts if p) or "a feed"
    if kind == "sleep":
        return "down"
    if kind == "wake":
        return "up"
    if kind == "diaper":
        which = details.get("diaper", "")
        return {"both": "wet and dirty diaper"}.get(which, f"{which} diaper".strip())
    if kind == "dose":
        return " ".join(p for p in (details.get("medicine", ""), details.get("dose", "")) if p) or (
            "a dose"
        )
    if kind == "growth":
        parts = [details.get("weight", ""), details.get("length", "")]
        return ", ".join(p for p in parts if p) or "growth"
    if kind == "bath":
        return "a bath"
    if kind == "away":
        return f"away ({details['place']})" if details.get("place") else "away"
    if kind == "home":
        return "home"
    return details.get("text", "") or "a note"


# ----- the logs ---------------------------------------------------------------------------


class BabyLogs:
    """KB1: the logs of the children in the Baby stage."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db
        # F91: per child, when the last log undone was made: nothing older is offered, so a
        # double tap on Undo can't take two.
        self._undone: dict[int, str] = {}

    @property
    def children(self) -> Children:
        return self.services.get(keys.children)

    def tz(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def babies(self) -> list[Child]:
        return self.children.in_stage_now("baby")

    def babies_of(self, member: Member) -> list[Child]:
        return [c for c in self.babies() if self.children.can_act_for(member.id, c.id)]

    def logged_for(self, member: Member) -> list[Child]:
        """KL6: the children whose fever and doses they log: the Baby stage's, and the Little
        stage's (sick days)."""
        little = self.children.in_stage_now("little")
        return self.babies_of(member) + [
            c for c in little if self.children.can_act_for(member.id, c.id)
        ]

    def log(
        self,
        child_id: int,
        kind: str,
        details: dict[str, str] | None = None,
        *,
        at: datetime | None = None,
        by: Member | None = None,
        by_name: str = "",
        made: datetime | None = None,
    ) -> ChildLog:
        """`made`: when it was said, the same for logs said at once: Undo takes them all."""
        if kind not in KINDS:
            raise ValueError(f"not a log kind: {kind}")
        kept = {k: str(v).strip() for k, v in (details or {}).items() if k in FIELDS and v}
        now = made or clock.now()
        at = at or now
        name = by.called if by is not None else by_name
        log_id = self.db.execute(
            "INSERT INTO child_logs (child_id, kind, details, at, logged_by, by_name, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                child_id,
                kind,
                self.store.cipher.encrypt(json.dumps(kept)),
                to_utc_iso(at),
                by.id if by is not None else None,
                name,
                to_utc_iso(now),
            ),
        )
        return ChildLog(log_id, child_id, kind, kept, at, by and by.id, name, to_utc_iso(now))

    def from_row(self, row: dict[str, Any]) -> ChildLog:
        details = json.loads(self.store.cipher.decrypt(row["details"]).reveal())
        return ChildLog(
            row["id"],
            row["child_id"],
            row["kind"],
            details,
            datetime.fromisoformat(row["at"]),
            row["logged_by"],
            row["by_name"],
            row["created_at"],
        )

    def last(self, child_id: int, *kinds: str, before: datetime | None = None) -> ChildLog | None:
        """The latest log of these kinds (any kind when none are named)."""
        wanted = kinds or KINDS
        row = self.db.one(
            f"SELECT * FROM child_logs WHERE child_id = ? AND kind IN "
            f"({', '.join('?' * len(wanted))}) AND at <= ? ORDER BY at DESC, id DESC LIMIT 1",
            (child_id, *wanted, to_utc_iso(before or clock.now())),
        )
        return self.from_row(row) if row else None

    def first(self, child_id: int) -> ChildLog | None:
        """The first thing ever logged about her."""
        row = self.db.one(
            "SELECT * FROM child_logs WHERE child_id = ? ORDER BY at, id LIMIT 1", (child_id,)
        )
        return self.from_row(row) if row else None

    def newest(self, child_id: int, kind: str, most: int) -> list[ChildLog]:
        rows = self.db.query(
            "SELECT * FROM child_logs WHERE child_id = ? AND kind = ? AND at <= ? "
            "ORDER BY at DESC, id DESC LIMIT ?",
            (child_id, kind, to_utc_iso(clock.now()), most),
        )
        return [self.from_row(row) for row in rows]

    def between(self, child_id: int, start: datetime, end: datetime) -> list[ChildLog]:
        rows = self.db.query(
            "SELECT * FROM child_logs WHERE child_id = ? AND at >= ? AND at < ? ORDER BY at, id",
            (child_id, to_utc_iso(start), to_utc_iso(end)),
        )
        return [self.from_row(r) for r in rows]

    def first_after(self, child_id: int, kind: str, after: datetime) -> ChildLog | None:
        row = self.db.one(
            "SELECT * FROM child_logs WHERE child_id = ? AND kind = ? AND at >= ? AND at <= ? "
            "ORDER BY at, id LIMIT 1",
            (child_id, kind, to_utc_iso(after), to_utc_iso(clock.now())),
        )
        return self.from_row(row) if row else None

    def away(self, child_id: int, at: datetime | None = None) -> ChildLog | None:
        """KB13: her leaving, while she's away (at that time); None at home."""
        last = self.last(child_id, "away", "home", before=at)
        return last if last is not None and last.kind == "away" else None

    def last_dirty(self, child_id: int, before: datetime | None = None) -> ChildLog | None:
        """KB11: the last dirty diaper (or wet and dirty). Which it was is encrypted, so the
        rows are read back from the latest. KB13: or her coming home, when they said there was
        one while she was away."""
        rows = self.db.query(
            "SELECT * FROM child_logs WHERE child_id = ? AND kind IN ('diaper', 'home') "
            "AND at <= ? ORDER BY at DESC, id DESC LIMIT 300",
            (child_id, to_utc_iso(before or clock.now())),
        )
        found = (self.from_row(row) for row in rows)
        return next(
            (e for e in found if e.details.get("diaper") in DIRTY or e.details.get("dirty")), None
        )

    def asleep(self, child_id: int, at: datetime | None = None) -> tuple[bool, datetime] | None:
        """Whether she's down (at that time, KB11), and since when (None before any sleep or
        wake log). KB13: nobody knows while she's away, unless someone there logs it; home
        again, she's awake unless they say not."""
        last = self.last(child_id, "sleep", "wake", "away", "home", before=at)
        if last is None or last.kind == "away":
            return None
        return last.kind == "sleep", last.at

    def clock_words(self, moment: datetime) -> str:
        return clock_words(moment, clock.now(), self.tz())

    def buttons(self, child_id: int) -> list[Button]:
        """KB2: one-tap buttons for chat. F93: always the same three in the same places: a
        feed, a diaper, and the sleep that changes how she is now (F89). How much, or which
        diaper, is asked after the tap (F91, F92)."""
        out = []
        third = "home" if self.away(child_id) is not None else self.sleep_kind(child_id)
        for kind in ("feed", "diaper", third):
            payload: dict[str, Any] = {"child": child_id, "kind": kind, "details": {}}
            if self.choices(child_id, kind):
                payload["ask"] = True
            label = "🌙 Down" if kind == "sleep" and self.is_night() else CHAT_LABELS[kind]
            out.append(Button(label, BUTTON, payload))
        return out

    def choices(self, child_id: int, kind: str) -> list[tuple[str, dict[str, str]]]:
        """What a button in chat asks before it logs: each answer's words and the details it
        logs. Empty: it logs at once. The question is CHAT_QUESTIONS[kind]."""
        if kind == "diaper":  # F92
            return [(which.capitalize(), {"diaper": which}) for which in DIAPERS]
        if kind != "feed":
            return []
        how = self.fed_by(child_id)
        sides = self._sides(how)
        if how == "both":  # KB14: fewer amounts, to leave room for the sides
            amounts = feed_amounts(self._recent_amounts(child_id)[:1] or ["4oz"], most=3)
            return [*((a, {"amount": a}) for a in amounts), *sides]
        if how != "bottles":
            return sides
        amounts = self.amounts(child_id) or feed_amounts(["4oz"])
        return [*((a, {"amount": a}) for a in amounts), (NO_AMOUNT, {})]

    def _sides(self, how: str) -> list[tuple[str, dict[str, str]]]:
        if how not in FEED_QUESTIONS:
            return []
        both = "Both" if how == "nursing" else "Both sides"
        return [("Left", {"side": "left"}), ("Right", {"side": "right"}), (both, {"side": "both"})]

    def question(self, child_id: int, kind: str) -> str:
        """What a card asks before it logs: 'How much?', 'Which side?', 'Where to?'."""
        found = FEED_QUESTIONS.get(self.fed_by(child_id)) if kind == "feed" else None
        return found or QUESTIONS.get(kind, "")

    def fed_by(self, child_id: int) -> str:
        """KB14: "bottles", "nursing", "both", or "" while nobody knows: as the household set
        it, else from her recent feeds."""
        said = self.store.household(BabySettings).fed
        return said or feeding(self._recent_feeds(child_id))

    def card_choices(self, child_id: int, kind: str) -> list[tuple[str, dict[str, str]]]:
        """F95: the same on a card, where a feed's amount is a slider (`slider`)."""
        if kind == "feed":
            how = self.fed_by(child_id)
            return [(NO_AMOUNT, {})] if how == "bottles" else self._sides(how)
        if kind == "away":  # KB13
            return [(words, {"place": place}) for words, place in PLACES]
        return self.choices(child_id, kind)

    def slider(self, child_id: int) -> Slider | None:
        """F95: how much; None for who only nurses, or before anything says (KB14)."""
        if self.fed_by(child_id) not in ("bottles", "both"):
            return None
        return slider_from(self._recent_amounts(child_id))

    def offers(self, child_id: int, kind: str, details: dict[str, str]) -> bool:
        """Whether a card could have logged these details (a sitter's only, F91)."""
        if any(details == found for _, found in self.choices(child_id, kind)):
            return True
        slider, size = self.slider(child_id), measured(details.get("amount", ""))
        if kind != "feed" or set(details) != {"amount"} or slider is None or size is None:
            return False
        return size[1] == slider.unit and slider.holds(size[0])

    def amounts(self, child_id: int) -> list[str]:
        """F91: the amounts a feed's button offers in chat; none while no feed had one
        (nursing)."""
        return feed_amounts(self._recent_amounts(child_id))

    def _recent_amounts(self, child_id: int) -> list[str]:
        """The last feeds' amounts, latest first."""
        found = (feed.get("amount", "") for feed in self._recent_feeds(child_id))
        return [a for a in found if a and len(a) <= 20]

    def _recent_feeds(self, child_id: int) -> list[dict[str, str]]:
        """The last feeds' details, latest first."""
        rows = self.db.query(
            "SELECT * FROM child_logs WHERE child_id = ? AND kind = 'feed' "
            "ORDER BY at DESC, id DESC LIMIT 30",
            (child_id,),
        )
        return [self.from_row(row).details for row in rows]

    def undoable(self, child_id: int) -> ChildLog | None:
        """F91: the log Undo takes back on a card: the last one made, for ten minutes."""
        row = self.db.one(
            f"SELECT * FROM child_logs WHERE child_id = ? AND kind IN "
            f"({', '.join('?' * len(ON_CARD))}) AND created_at > ? AND created_at > ? "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (child_id, *ON_CARD, to_utc_iso(clock.now() - UNDO_FOR),
             self._undone.get(child_id, "")),
        )  # fmt: skip
        return self.from_row(row) if row else None

    def undo(self, child_id: int, key: str) -> ChildLog | None:
        """F91: take a log back, by its key. None when it's gone already, or a dose."""
        number, _, made = key.partition("@")
        row = self.db.one(
            "SELECT * FROM child_logs WHERE id = ? AND child_id = ? AND created_at = ?",
            (int(number) if number.isdigit() else 0, child_id, made),
        )
        if row is None or row["kind"] not in UNDOABLE:
            return None
        self.db.execute("DELETE FROM child_logs WHERE id = ?", (row["id"],))
        if row["kind"] in ("away", "home"):  # KB13: with what was said at once ("from 9 to 3:30")
            self.db.execute(
                "DELETE FROM child_logs WHERE child_id = ? AND created_at = ? "
                "AND kind IN ('away', 'home', 'sleep')",
                (child_id, made),
            )
        self._undone[child_id] = max(made, self._undone.get(child_id, ""))
        return self.from_row(row)

    def sleep_kind(self, child_id: int, at: datetime | None = None) -> str:
        """F89: what the one sleep button logs: a waking while she's down, else a sleep.
        KB11: as she was at the time picked."""
        asleep = self.asleep(child_id, at)
        return "wake" if asleep is not None and asleep[0] else "sleep"

    def label(self, child: Child, kind: str) -> str:
        """A log button's words, for now and in the child's pronouns."""
        return child.spoken(button_label(kind, night=self.is_night()))

    def word(self, child: Child, kind: str) -> str:
        """F93: the same in a word, beside the button's icon: 'Feed', 'Nap' ('Down' at
        night), 'She's up'."""
        return "Down" if kind == "sleep" and self.is_night() else child.spoken(WORDS[kind])

    def is_night(self) -> bool:
        local = clock.now().astimezone(self.tz()).time()
        return local >= NIGHT_STARTS or local < NIGHT_ENDS

    def already(self, child_id: int, kind: str, at: datetime | None = None) -> datetime | None:
        """F89: since when she's been down (or up), when a button says so again: a second tap,
        or an older message's button. Logging it would lose when the nap really began.
        KB13: the same for away and home, and for a bath a few minutes ago."""
        if kind in ("away", "home"):
            gone = self.away(child_id, at)
            if (gone is not None) == (kind == "home"):
                return None
            last = gone or self.last(child_id, "home", before=at)
            return last.at if last is not None else at or clock.now()
        if kind == "bath":
            last = self.last(child_id, "bath", before=at)
            return last.at if last and (at or clock.now()) - last.at < UNDO_FOR else None
        asleep = self.asleep(child_id, at)
        if asleep is None or kind not in ("sleep", "wake") or asleep[0] != (kind == "sleep"):
            return None
        return asleep[1]

    async def say_logged(self, member: Member, entry: ChildLog) -> str:
        """The one-line reply, with the buttons under it (KB2)."""
        now, zone = clock.now(), self.tz()
        what, when = what_words(entry.kind, entry.details), at_words(entry.at, now, zone)
        return await self.say(member, entry, f"Logged: {what} {when}.")

    async def say(self, member: Member, entry: ChildLog, line: str) -> str:
        buttons = self.buttons(entry.child_id)
        if entry.kind in UNDOABLE:  # F91
            payload = {"child": entry.child_id, "undo": entry.key}
            buttons.append(Button(CHAT_UNDO, BUTTON, payload))
        await self._reply(member, line, buttons)
        return line

    async def _reply(self, member: Member, text: str, buttons: list[Button]) -> None:
        await self.services.outbox.send(
            member, text, priority=Priority.REPLY, kind="baby_log", buttons=buttons
        )

    async def _ask(self, member: Member, child: Child, kind: str) -> None:
        """F91, F92: how much, or which, before it's logged."""
        log = {"child": child.id, "kind": kind}
        picks = [
            Button(words, BUTTON, {**log, "details": details})
            for words, details in self.choices(child.id, kind)
        ]
        picks.append(Button("Back", BUTTON, {**log, "back": True}))
        asks = CHAT_QUESTIONS[kind]
        if kind == "feed":  # KB14
            asks = FEED_QUESTIONS.get(self.fed_by(child.id), asks)
        await self._reply(member, child.spoken(asks), picks)

    async def _undo_tap(self, member: Member, child_id: int, key: str) -> None:
        gone = self.undo(child_id, key)
        text = "That one's already gone."
        if gone is not None:
            when = at_words(gone.at, clock.now(), self.tz())
            text = f"Removed: {what_words(gone.kind, gone.details)} {when}."
        await self._reply(member, text, self.buttons(child_id))

    async def on_button(self, event: InboundEvent) -> None:
        """KB2: a tap logs it now, as the tapper's. F91: a feed's asks how much first, and
        Undo takes a log back."""
        assert event.button is not None
        payload: dict[str, Any] = event.button.payload
        child_id, kind = int(payload["child"]), str(payload.get("kind", ""))
        member = event.member
        if (
            kind not in (*TAPPABLE, "home") and "undo" not in payload
        ) or not self.children.can_act_for(member.id, child_id):
            await self.services.outbox.send(
                member, "That button isn't yours to use.", priority=Priority.REPLY
            )
            return
        if "undo" in payload:
            await self._undo_tap(member, child_id, str(payload["undo"]))
            return
        if payload.get("ask"):
            await self._ask(member, self.store.get_child(child_id), kind)
            return
        if payload.get("back"):
            await self._reply(member, "Nothing logged.", self.buttons(child_id))
            return
        since = self.already(child_id, kind)
        if since is not None:
            name = self.store.get_child(child_id).called
            when = clock_words(since, clock.now(), self.tz())
            text = f"{name}'s already {what_words(kind, {})}, since {when}."
            await self._reply(member, text, self.buttons(child_id))
            return
        entry = self.log(child_id, kind, dict(payload.get("details") or {}), by=member)
        await self.say_logged(member, entry)

    def summary(self, child_id: int, days: int) -> str:
        """A few lines about the last `days` days, worked out here: the model words it from
        this, never from the rows. Plain counts and lengths; no judgment."""
        zone, now = self.tz(), clock.now()
        today = now.astimezone(zone).date()
        start = datetime.combine(today - timedelta(days=days - 1), time(), zone)
        logs = self.between(child_id, start - timedelta(hours=18), now)
        lines = []
        for offset in range(days):
            day = today - timedelta(days=days - 1 - offset)
            lines.append(self._day_line(day, logs, zone, now))
        return "\n".join(lines)

    def _day_line(self, day: date, logs: list[ChildLog], zone: ZoneInfo, now: datetime) -> str:
        start = datetime.combine(day, time(), zone)
        end = min(start + timedelta(days=1), now)
        mine = [log for log in logs if start <= log.at < end]
        slept, sleeps, wakings = _sleep_within(logs, start, end, zone)
        feeds = sum(1 for log in mine if log.kind == "feed")
        diapers = sum(1 for log in mine if log.kind == "diaper")
        doses = [what_words(log.kind, log.details) for log in mine if log.kind == "dose"]
        line = (
            f"{day:%a %b} {day.day}: slept {length_words(slept)} in {sleeps} stretch(es)"
            f" ({wakings} waking(s) between 10pm and 6am); {feeds} feed(s); {diapers} diaper(s)"
        )
        return line + (f"; doses: {', '.join(doses)}" if doses else "")


def _sleep_within(
    logs: list[ChildLog], start: datetime, end: datetime, zone: ZoneInfo
) -> tuple[timedelta, int, int]:
    """Time asleep inside [start, end), the stretches that began in it, and the night
    wakings (a wake between 10pm and 6am local)."""
    slept, stretches, wakings = timedelta(), 0, 0
    down: datetime | None = None
    for log in logs:
        if log.kind in ("away", "home") and down is not None:
            # KB13: what we know of a sleep ends as she leaves; one begun there, as she's back
            slept += max(timedelta(), min(log.at, end) - max(down, start))
            down = None
        elif log.kind == "sleep" and down is None:
            down = log.at
            stretches += start <= log.at < end
        elif log.kind == "wake" and down is not None:
            slept += max(timedelta(), min(log.at, end) - max(down, start))
            down = None
            local = log.at.astimezone(zone)
            if start <= log.at < end and (local.hour >= 22 or local.hour < 6):
                wakings += 1
    if down is not None and down < end:
        slept += end - max(down, start)
    return slept, stretches, wakings


# ----- the tools --------------------------------------------------------------------------


def _logs(ctx: ToolContext) -> BabyLogs:
    logs = ctx.services.maybe(keys.baby_logs)
    if logs is None:
        raise ToolFailed("The Baby module isn't on.")
    return logs


def which_baby(ctx: ToolContext, logs: BabyLogs, name: str, *, little: bool = False) -> Child:
    """The baby they mean: named, or the only one. With two and no name, it asks. KL6:
    `little` takes a child in the Little stage too (a fever, a dose)."""
    babies = logs.logged_for(ctx.member) if little else logs.babies_of(ctx.member)
    if not babies:
        raise ToolFailed(
            "No child of theirs is in the Baby stage. A guardian turns it on on the Children "
            "page (/children)."
        )
    name = " ".join(name.split()).casefold()
    if name and name not in ("she", "he", "her", "him", "they", "them", "the baby", "baby"):
        for baby in babies:
            if name in (baby.name.casefold(), baby.called.casefold()):
                return baby
        raise ToolFailed(f"None of their babies is called {name}.")
    if len(babies) == 1:
        return babies[0]
    names = " or ".join(b.called for b in babies)
    raise ToolAsks(f"Two babies: ask which one ({names}).", f"Which one: {names}?")


@tool(
    "log_child",
    "Log something about the baby, from a parent's few words: a feed ('fed 4oz', 'fed on the "
    "left'), sleep ('down for a nap', kind sleep), waking ('she's up', kind wake), a diaper "
    "('wet diaper'), a bath, a dose they gave ('gave her Tylenol 2.5ml': medicine and dose as they "
    "said them, never worked out), growth from a checkup (weight, length), or a note. "
    "child: her name, or '' when they have one baby. when: the time in their words ('3:10', "
    "'20 minutes ago'), or '' for now. Leave a field '' when they didn't say it. The reply is "
    "one short line; no totals or advice. again: false, unless they confirmed a second dose "
    "Themi asked about.",
    {
        "child": {"type": "string"},
        "kind": {"type": "string", "enum": list(LOGGED)},
        "when": {"type": "string"},
        "amount": {"type": "string"},
        "side": {"type": "string", "enum": ["", *SIDES]},
        "diaper": {"type": "string", "enum": ["", *DIAPERS]},
        "medicine": {"type": "string"},
        "dose": {"type": "string"},
        "weight": {"type": "string"},
        "length": {"type": "string"},
        "note": {"type": "string"},
        "again": {"type": "boolean"},
    },
)
async def log_child(ctx: ToolContext, args: dict[str, Any]) -> str:
    logs = _logs(ctx)
    baby = which_baby(ctx, logs, str(args.get("child") or ""), little=True)  # KL6
    zone, now = logs.tz(), clock.now()
    try:
        at = when_from_words(str(args.get("when") or ""), now, zone)
    except ValueError as exc:
        raise ToolAsks(
            f"Couldn't tell when '{args.get('when')}' was: ask them the time.", "What time was it?"
        ) from exc
    details = {k: str(args.get(k) or "") for k in SAID}
    details["text"] = str(args.get("note") or "")
    kind = args["kind"]
    medicines = ctx.services.maybe(keys.child_medicines)
    if kind == "dose" and medicines is not None and not args.get("again"):
        asks = medicines.too_soon(baby, details["medicine"], at)  # KB5: the double-dose guard
        if asks is not None:
            raise ToolAsks(
                f"Not logged. Ask them, in these words: {asks} Only if they say yes, call "
                "log_child again with again true.",
                asks,
            )
    return await logs_and_say(ctx, logs, baby, kind, details, at)


async def logs_and_say(
    ctx: ToolContext, logs: BabyLogs, baby: Child, kind: str, details: dict[str, str], at: datetime
) -> str:
    """Log it and answer in one short line ('Logged: 4oz at 3:10.'), sent with the log
    buttons under it (KB2), so no model words follow."""
    entry = logs.log(baby.id, kind, details, at=at, by=ctx.member)
    line = await logs.say_logged(ctx.member, entry)
    ctx.cards.append(line)
    return f"Sent them: {line}"


async def say_line(ctx: ToolContext, logs: BabyLogs, entry: ChildLog, line: str) -> str:
    """The same with a line of the tool's own (KB13)."""
    ctx.cards.append(await logs.say(ctx.member, entry, line))
    return f"Sent them: {line}"


ASKS = ("feed", "sleep", "diaper", "dose", "growth", "note", "bath", "away")


@tool(
    "child_last",
    "Answer 'when did she last eat?', 'which side?', 'how long has she been down?', 'when "
    "was her last dose?' from the baby's log. what: feed (also which side), sleep (asleep "
    "or awake, and for how long), diaper, dose, growth (every visit's weight and length, as "
    "plain numbers), note, bath, or away (since when "
    "she's been with someone else). child: her name, or '' with one baby. Answer in a line from "
    "the result; no advice. Themi doesn't work out percentiles: if asked, her pediatrician's "
    "growth chart has them.",
    {
        "child": {"type": "string"},
        "what": {"type": "string", "enum": list(ASKS)},
    },
)
async def child_last(ctx: ToolContext, args: dict[str, Any]) -> str:
    logs = _logs(ctx)
    baby = which_baby(ctx, logs, str(args.get("child") or ""), little=True)  # KL6
    zone, now, what = logs.tz(), clock.now(), args["what"]
    if what == "growth":  # KB6: plain numbers, every visit's
        from themi_home.baby_visits import growth_words

        return growth_words(logs, baby)
    gone = logs.away(baby.id)
    if what == "away" and gone is None:
        home = logs.last(baby.id, "home")
        return f"{baby.called}'s at home" + (
            f", since {logs.clock_words(home.at)}." if home else "."
        )
    if what == "sleep":
        state = logs.asleep(baby.id)
        if state is None and gone is not None:
            return (
                f"{baby.called} has been {what_words('away', gone.details)} since "
                f"{logs.clock_words(gone.at)}: nothing about {baby.their} sleep is known since."
            )
        if state is None:
            return f"Nothing about {baby.called}'s sleep is logged yet."
        down, since = state
        return (
            f"{baby.called} has been {'asleep' if down else 'awake'} since "
            f"{clock_words(since, now, zone)} ({length_words(now - since)})."
        )
    last = logs.last(baby.id, what)
    if last is None:
        return f"No {what} is logged for {baby.called} yet."
    ago = length_words(now - last.at)
    by = f", logged by {last.by_name}" if last.by_name else ""
    return (
        f"Last {what} for {baby.called}: {what_words(last.kind, last.details)} at "
        f"{clock_words(last.at, now, zone)} ({ago} ago{by})."
    )


@tool(
    "child_days",
    "A question about the baby over several days ('how did she sleep this week?', 'how many "
    "feeds yesterday?'): a day-by-day summary worked out from her log, to answer from. days: "
    "how many days back, today included (1 to 14). Say it plainly, without judging it; "
    "questions about her health or development go to her pediatrician.",
    {"child": {"type": "string"}, "days": {"type": "integer"}},
)
async def child_days(ctx: ToolContext, args: dict[str, Any]) -> str:
    logs = _logs(ctx)
    baby = which_baby(ctx, logs, str(args.get("child") or ""))
    days = max(1, min(14, int(args.get("days") or 7)))
    return (
        f"{baby.called}'s last {days} day(s), from {baby.their} log:\n{logs.summary(baby.id, days)}"
    )


BABY = ToolGroup(  # KB1
    name="baby",
    description="the baby's log: feeds, sleep, diapers, doses, growth; when she last ate",
    words=(
        "\\bbaby\\b|\\bfed\\b|\\bfeed(?:s|ing)?\\b|bottle|nursed|nursing|breast|\\boz\\b|\\d\\s?oz\\b|"
        "diaper|nappy|\\bpoop|\\bwet\\b|\\bnap\\b|down for|she'?s up|he'?s up|woke|asleep|"
        "last (?:ate|eat|fed|feed|dose|diaper|bath)|\\bbath\\b|"
        # KB13: time away
        "grandparents|daycare|at (?:my|his|her) (?:parents|mom|mum|dad|sister|brother)|"
        "(?:she|he)'?s (?:back|home|away)|picked (?:her|him) up|dropped (?:her|him)|"
        "which side|left side|right side|tylenol|"
        "motrin|\\bdose\\b|weigh|\\blength\\b|how (?:did|has) (?:she|he) (?:sleep|slept)|"
        # KB3: night shifts
        "on tonight|on tomorrow|who'?s on|alternate nights|alternating|night shift|"
        # KB5: her medicines
        "doctor said|amoxicillin|antibiotic|medicine|every \\d+ hours|as needed|gave her|"
        # KB6: checkups, vaccines and growth
        "check-?up|well[- ]?baby|pediatrician|vaccin|\\bshots\\b|ask (?:about|the doctor)|"
        "growth|percentile|how (?:big|tall|heavy)|"
        # KB9: the sitter card
        "sitter|babysitter|grandma|grandpa|watching her|looking after her"
    ),
    examples=(
        "Fed 4oz",
        "She had a bath",
        "She was at my parents' from 9 to 3:30",
        "She went down at 2",
        "Wet diaper",
        "She's up",
        "When did she last eat?",
        "Which side was last?",
        "How long has she been down?",
        "Gave her Tylenol at 3",
        "How did she sleep this week?",
        "I'm on tonight",
        "Who's on tonight?",
        "Let's alternate nights",
        "The doctor said amoxicillin 5ml twice a day for 10 days",
        "Gave her Tylenol",
        "Ask about her rash at the checkup",
        "When's her next checkup?",
        "She's 12 lb 4 oz and 23 inches",
        "Make a sitter card for Mom until 11",
    ),
    tools=(
        "log_child",
        "child_last",
        "child_days",
        "child_away",
        "baby_shift",
        "child_medicine",
        "child_checkup",
        "sitter_card",
    ),
    order=118,
)


class BabyModule(StageModule):
    """KB1: the first year, for the parents: quick logs and "when did she last…"."""

    name = "children_baby"
    stage = "baby"
    title = "Baby"
    icon = icons.BOTTLE
    summary = (
        "Quick logs for the first year: feeds, sleep, diapers and doses, and when she last ate."
    )
    sample = (
        Said("fed 4oz", me=True),
        Said("Logged: 4oz at 2:10 pm."),
        Said("when was the last nap?", me=True),
        Said("Down at 12:30 pm and up at 1:45 pm."),
    )
    aliases = ("baby", "infant", "newborn", "feeds", "diapers")
    migrations = Path(__file__).parent / "children_baby_schema"
    ownership = own.tables(  # MG1
        {
            "baby_handoffs": own.HOUSEHOLD,
            "baby_nights_pushed": own.HOUSEHOLD,
            "baby_shift_patterns": own.HOUSEHOLD,
            "baby_shifts": own.HOUSEHOLD,
            "child_dose_reminders": own.HOUSEHOLD,
            "child_logs": own.HOUSEHOLD,
            "child_medicines": own.HOUSEHOLD,
            "child_visit_questions": own.HOUSEHOLD,
            "sitter_links": own.HOUSEHOLD,
        }
    )
    tool_groups = (BABY,)
    household = BabySettings  # KB9: what the sitter card shows
    optional = ("day_summary", "pantry")  # the morning message's lines; supplies running low
    # KB1-KB3: the replies and taps are answers; what's about her goes to both parents.
    message_kinds = (
        MessageKind("baby_log", "neither"),
        MessageKind("baby_handoff", "neither"),
        MessageKind("baby_dose", "neither"),
    )

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.baby_nights import NIGHT_INPUT, SHIFT_INPUT, BabyShifts, baby_shift

        logs = ctx.provide(BabyLogs(ctx.services))
        children = ctx.services.maybe(keys.children)
        if children is not None:  # KS9
            children.keeps_if(
                "children_baby", "notes about eating, sleeping and medicine",
                "SELECT 1 FROM child_logs WHERE child_id = ? LIMIT 1",
            )  # fmt: skip
        ctx.button(BUTTON, logs.on_button)  # KB2
        from themi_home.baby_away import child_away

        for t in (log_child, child_last, child_days, child_away, baby_shift):
            ctx.tool(t)
        shifts = ctx.provide(BabyShifts(ctx.services, logs))  # KB3
        ctx.services.energy.declare_input(*NIGHT_INPUT)
        ctx.services.energy.declare_input(*SHIFT_INPUT)
        ctx.periodic("baby.nights", timedelta(minutes=15), shifts.push_ended_night)
        from themi.standard.morning import MorningMessage
        from themi_home.baby_handoff import Handoff

        morning = ctx.services.maybe(MorningMessage)
        handoff = ctx.provide(Handoff(logs, shifts, morning))  # KB4
        if morning is not None:
            morning.blocks.append(handoff.for_morning)
        ctx.periodic("baby.handoff", timedelta(minutes=15), handoff.send_due)
        from themi_home.baby_doses import KIND as DOSE
        from themi_home.baby_doses import ChildMedicines, child_medicine

        medicines = ctx.provide(ChildMedicines(logs, shifts))  # KB5
        ctx.tool(child_medicine)
        ctx.button(DOSE, medicines.on_button)
        handoff.next_due.append(medicines.next_due_line)
        ctx.periodic("baby.doses", timedelta(minutes=5), medicines.remind_due)
        from themi_home.baby_stats import BabyStats
        from themi_home.baby_visits import BabyVisits, child_checkup
        from themi_home.baby_wall import BabyWall
        from themi_home.web import baby_day_pages
        from themi_home.web.baby_wall_pages import wall_part

        stats = ctx.provide(BabyStats(logs, shifts))  # KB15: her day and week
        ctx.web(baby_day_pages.routes)
        if children is not None:
            children.links.append(lambda child: baby_day_pages.links(logs, child))
        # KB7: the wall's baby card
        ctx.wall(wall_part(ctx.provide(BabyWall(logs, shifts, medicines)), stats))
        from themi_home.baby_sitter import SitterLinks, sitter_card
        from themi_home.web import sitter_pages

        ctx.provide(SitterLinks(logs))  # KB9: the sitter card
        ctx.tool(sitter_card)
        ctx.web(sitter_pages.routes)
        pantry = ctx.services.maybe(keys.pantry)
        if pantry is not None:  # KB8: diapers, wipes and formula as staples
            from themi_home.baby_supplies import BabySupplies

            ctx.provide(BabySupplies(logs, pantry)).install()
        visits = ctx.provide(BabyVisits(logs))  # KB6
        ctx.tool(child_checkup)
        if morning is not None:
            morning.blocks.append(visits.morning_block)
