"""KB7: the baby card in the wall's Together column (the baby is everyone's job).

Only the current state and the last of each kind: asleep or awake and for how long, the last
feed and the last diaper. Never a day's totals or a chart. An initial, no photo. By day it's
two short rows with icons for buttons (F93), as quiet as the column's other rows, and isn't
there until something is logged (F88). At night the wall dims and the card is what stays lit:
a few white words, and who's on (F96). A tap logs it now (KB2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from themi import clock
from themi.accounts import Child, Member
from themi_home.baby import (
    QUESTIONS,
    TAPPABLE,
    BabyLogs,
    ChildLog,
    Slider,
    slid,
    undo_label,
    what_words,
)
from themi_home.baby_nights import BabyShifts

NONE_YET = "none yet"


@dataclass(frozen=True)
class CardButton:
    label: str  # what a tap does, for a screen reader ("Log a feed"); an answer's own words
    child_id: int
    kind: str  # its icon too
    amount: str = ""
    diaper: str = ""
    ask: bool = False  # F91, F92: asks how much, or which, first


@dataclass(frozen=True)
class BabyCard:
    child_id: int
    initial: str  # the avatar: never a photo
    name: str  # "Allie"
    state: str  # "Asleep", "Awake", or "" before any sleep log
    length: str  # "35 min", "1h 40m" ("1 hr 40 min" at night)
    since: str  # by day, asleep: "since 2:25"
    fed: str  # "2:10 · 4oz" ("12:40 am, 4oz" at night), "none yet"
    diaper: str  # "1:50", "none yet"
    on: str  # at night: "Erin"
    buttons: tuple[CardButton, ...]
    undo: tuple[str, str, str] | None = None  # F91: (key, "Undo 5oz feed", "5oz feed")
    question: str = ""  # F91, F92: "How much?" is showing, its answers in the buttons' place
    answers: tuple[CardButton, ...] = ()
    slider: Slider | None = None  # F95: how much, beside its one answer, "No amount"


def wall_time(moment: datetime, zone: object) -> str:
    """'2:25 pm'."""
    local = moment.astimezone(zone)  # type: ignore[arg-type]
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'am' if local.hour < 12 else 'pm'}"


def short_length(span_minutes: int) -> str:
    """'35 min', '1 hr 10 min', '3 hr'."""
    hours, minutes = divmod(max(0, span_minutes), 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} hr" + (f" {minutes} min" if minutes else "")


def tight_length(span_minutes: int) -> str:
    """F93: '35 min', '1h 10m', '3h'."""
    hours, minutes = divmod(max(0, span_minutes), 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours}h" + (f" {minutes}m" if minutes else "")


def feed_words(fed: ChildLog) -> str:
    """'4oz, left side', 'right side', or '' when it was just a feed."""
    what = what_words("feed", fed.details)
    return "" if what == "a feed" else what


def undo_words(label: str) -> str:
    """What the Undo strip says was logged: 'Undo 5oz feed' -> '5oz feed', 'Asleep'."""
    said = label.removeprefix("Undo ")
    return said[:1].upper() + said[1:]


class BabyWall:
    def __init__(self, logs: BabyLogs, shifts: BabyShifts) -> None:
        self.logs = logs
        self.shifts = shifts

    def cards(
        self, now: datetime | None = None, asking: tuple[int, str] = (0, "")
    ) -> tuple[BabyCard, ...]:
        """F88: by day, only once something it shows is logged (never an empty box); at night
        also when someone's on. `asking`: the child and kind whose question is up (F91)."""
        now = now or clock.now()
        found = (
            self.card(baby, now, asking[1] if asking[0] == baby.id else "")
            for baby in self.logs.babies()
            if self.logs.last(baby.id, *TAPPABLE) is not None
            or (self.shifts.night_of(now) is not None and self.on(now))
        )
        return tuple(found)

    def on(self, now: datetime) -> str:
        on = self.shifts.on_shift(self.shifts.tonight(now))
        return on.called if on is not None else ""

    def card(self, baby: Child, now: datetime, asking: str = "") -> BabyCard:
        night = self.shifts.night_of(now) is not None
        state = length = since = ""
        asleep = self.logs.asleep(baby.id)
        if asleep is not None:
            down, at = asleep
            minutes = round((now - at).total_seconds() / 60)
            state = "Asleep" if down else "Awake"
            length = short_length(minutes) if night else tight_length(minutes)
            if down:
                since = f"since {self.day_time(at, now)}"
        fed, diaper = self.logs.last(baby.id, "feed"), self.logs.last(baby.id, "diaper")
        kinds = ("feed", "diaper", self.logs.sleep_kind(baby.id))
        answers = tuple(
            CardButton(
                words,
                baby.id,
                asking,
                amount=details.get("amount", ""),
                diaper=details.get("diaper", ""),
            )
            for words, details in self.logs.card_choices(baby.id, asking)
        )
        last = self.logs.undoable(baby.id)
        label = undo_label(last) if last is not None else ""
        return BabyCard(
            baby.id,
            baby.called[:1].upper(),
            baby.called,
            state,
            length,
            since,
            self.fed(fed, now, night),
            self.day_time(diaper.at, now) if diaper is not None else NONE_YET,
            self.on(now) if night else "",
            tuple(
                CardButton(
                    self.logs.label(baby, kind),
                    baby.id,
                    kind,
                    ask=bool(self.logs.card_choices(baby.id, kind)),
                )
                for kind in kinds
            ),
            (last.key, label, undo_words(label)) if last is not None else None,
            QUESTIONS[asking] if answers else "",
            answers,
            self.logs.slider(baby.id) if asking == "feed" else None,
        )

    def day_time(self, moment: datetime, now: datetime) -> str:
        """F93: '2:10', or 'Sat 2:10' once half a day has gone by, when it could be read as
        today's."""
        local = moment.astimezone(self.logs.tz())
        words = f"{local.hour % 12 or 12}:{local.minute:02d}"
        return words if now - moment < timedelta(hours=12) else f"{local:%a} {words}"

    def fed(self, fed: ChildLog | None, now: datetime, night: bool) -> str:
        if fed is None:
            return NONE_YET
        what = feed_words(fed)
        if night:
            return wall_time(fed.at, self.logs.tz()) + (f", {what}" if what else "")
        when = self.day_time(fed.at, now)
        # one short line: the amount, or with none the side; another day's, only when
        what = fed.details.get("amount", "") or what.removesuffix(" side")
        return f"{when} · {what}" if what and not when[0].isalpha() else when

    def tap(self, form: dict[str, str], by: Member | None) -> bool:
        """A button on the card: logs it now. `by`: who's signed in on a phone; on a frame
        at night, the parent on shift; otherwise nobody in particular."""
        child_id = int(form.get("child", "0") or 0)
        kind = form.get("kind", "")
        if child_id not in {b.id for b in self.logs.babies()}:
            return False
        if undo := form.get("undo"):  # F91: only the one the card offers
            last = self.logs.undoable(child_id)
            return (
                last is not None and last.key == undo and self.logs.undo(child_id, undo) is not None
            )
        if kind not in TAPPABLE:
            return False
        if by is None:
            night = self.shifts.night_of(clock.now())
            by = self.shifts.on_shift(night) if night is not None else None
        if self.logs.already(child_id, kind) is not None:  # F89: a second tap changes nothing
            return True
        details = {k: form.get(k, "") for k in ("amount", "diaper")}
        if ounces := form.get("ounces"):  # F95: the slider
            details["amount"] = slid(ounces)
        self.logs.log(child_id, kind, details, by=by)
        return True
