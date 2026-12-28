"""KB7: the baby card in the wall's Together column (the baby is everyone's job).

Only the current state and the last of each kind: asleep or awake and for how long, the last
feed and the last diaper. Never a day's totals or a chart. An initial, no photo. By day it's
two short rows with icons for buttons (F93), as quiet as the column's other rows, and isn't
there until something is logged (F88). At night the wall dims and the card is what stays lit:
a few white words, and who's on (F96). A tap logs it now (KB2).

KB11: by day a tap anywhere else on it opens more below: when it happened, for what was
forgotten. Closed it's as it was, and it closes by itself (`data-hold-for`)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from themi import clock
from themi.accounts import Child, Member
from themi.localtime import to_utc_iso
from themi_home.baby import (
    ON_CARD,
    PLACES,
    SIDES,
    BabyLogs,
    ChildLog,
    Slider,
    at_words,
    slid,
    undo_label,
    what_words,
)
from themi_home.baby_away import MOST, told_from
from themi_home.baby_doses import ChildMedicines, Medicine
from themi_home.baby_nights import BabyShifts

NONE_YET = "none yet"
STEP = timedelta(minutes=5)  # KB11: earlier and later
JUMPS = ((15, "15 min"), (30, "30 min"), (60, "1 hr"), (120, "2 hr"))
OLDEST = timedelta(hours=24)  # the furthest back a card logs; chat takes any time


@dataclass(frozen=True)
class Asked:
    """What a tap on the card asked of it, for the one drawing that answers it."""

    child_id: int = 0
    question: str = ""  # F91: the kind whose question is up
    open: bool = False  # KB11
    at: datetime | None = None  # KB11: the time picked; None is now
    medicine: int = 0  # KB12: the one picked, for the question "dose"


@dataclass(frozen=True)
class TimePick:
    """KB11: when it happened, on the opened card. Every button carries the time it picks, so
    what's logged is the time that was read."""

    at: str  # what's picked, as a tap sends it; "" is now
    words: str  # "Now", "2:10 pm"
    ago: str  # "50 min ago"
    earlier: str
    later: str
    jumps: tuple[tuple[str, str, bool], ...]  # ("15 min", its time, whether it's picked)


def picked_time(sent: str, now: datetime) -> datetime | None:
    """KB11: the time a tap sent, or None for now. Raises ValueError for one that isn't a
    time, is still to come or is over a day old (a page left open)."""
    if not sent:
        return None
    at = datetime.fromisoformat(sent)
    if at.tzinfo is None or not now - OLDEST - STEP <= at <= now:
        raise ValueError(sent)
    return at


def time_pick(at: datetime | None, now: datetime, zone: object) -> TimePick:
    def sent(moment: datetime) -> str:
        moment = max(moment, now - OLDEST).replace(second=0, microsecond=0)
        return "" if moment >= now else to_utc_iso(moment)

    now = now.replace(second=0, microsecond=0)
    here = at or now
    chosen = sent(here)
    ago = round((now - here).total_seconds() / 60)
    return TimePick(
        chosen,
        wall_time(here, zone) if chosen else "Now",
        f"{short_length(ago)} ago" if chosen else "when it happened",
        sent(here - STEP),
        sent(here + STEP),
        tuple(
            (words, sent(now - timedelta(minutes=minutes)), bool(chosen) and ago == minutes)
            for minutes, words in JUMPS
        ),
    )


@dataclass(frozen=True)
class Med:
    """KB12: a saved medicine to pick. Its name is on the wall only once Meds is tapped."""

    id: int
    words: str  # "Tylenol, 2.5ml", as saved
    last: str  # "last at 1:00"


@dataclass(frozen=True)
class Rough:
    """KB13: a line of "Welcome back": baby-slider.js counts it up and down."""

    name: str  # the form's: "slept"
    label: str
    step: int
    most: int


TOLD = (
    Rough("slept", "Slept about", 30, MOST["slept"]),
    Rough("fed", "Fed", 1, MOST["fed"]),
    Rough("wet", "Wet diapers", 1, MOST["wet"]),
    Rough("dirty", "Dirty diapers", 1, MOST["dirty"]),
)


@dataclass(frozen=True)
class DoseAsk:
    """KB12: the second tap a dose always takes: it has no Undo."""

    medicine: int
    line: str  # when it's logged for and the last one, or the guard's words
    soon: bool
    seen: str  # the dose too close to it that this says, so a double tap can't log two


@dataclass(frozen=True)
class CardButton:
    label: str  # what a tap does, for a screen reader ("Log a feed"); an answer's own words
    child_id: int
    kind: str  # its icon too
    amount: str = ""
    diaper: str = ""
    side: str = ""  # KB14
    place: str = ""  # KB13
    ask: bool = False  # F91, F92: asks how much, or which, first


@dataclass(frozen=True)
class BabyCard:
    child_id: int
    initial: str  # the avatar: never a photo
    name: str  # "Allie"
    state: str  # "Asleep", "Awake", "Away" (KB13), or "" before any sleep log
    length: str  # "35 min", "1h 40m" ("1 hr 40 min" at night)
    since: str  # by day, asleep: "since 2:25"; away: "at grandparents'"
    fed: str  # "2:10 · 4oz" ("12:40 am, 4oz" at night), "none yet"
    diaper: str  # "1:50", "none yet"
    on: str  # at night: "Erin"
    buttons: tuple[CardButton, ...]
    undo: tuple[str, str, str] | None = None  # F91: (key, "Undo 5oz feed", "5oz feed")
    question: str = ""  # F91, F92: "How much?" is showing, its answers in the buttons' place
    answers: tuple[CardButton, ...] = ()
    slider: Slider | None = None  # F95: how much, beside its one answer, "No amount"
    pick: TimePick | None = None  # KB11: opened, and when what's logged next happened
    note: str = ""  # KB11: "Last dirty diaper yesterday at 1:40."
    meds: tuple[Med, ...] | None = None  # KB12: "Which one?" is showing
    dose: DoseAsk | None = None  # KB12: one is picked
    last_med: str = ""  # KB12: under Meds: "last 1:00"
    last_bath: str = ""  # KB13
    told: tuple[Rough, ...] = ()  # KB13: back home: what they were told, roughly

    @property
    def long_question(self) -> bool:
        """KB12, KB13: it's read whole, on two lines if it has to be."""
        return bool(self.dose or self.told)

    @property
    def sides(self) -> tuple[CardButton, ...]:
        """KB14: under the slider, for who does both."""
        return self.answers if self.slider is not None and len(self.answers) > 1 else ()

    @property
    def sends(self) -> dict[str, str]:
        """KB11: what every tap on the card carries along: that it's open, and the time."""
        if self.pick is None:
            return {}
        return {"open": "1", **({"at": self.pick.at} if self.pick.at else {})}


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
    def __init__(self, logs: BabyLogs, shifts: BabyShifts, medicines: ChildMedicines) -> None:
        self.logs = logs
        self.shifts = shifts
        self.medicines = medicines

    def cards(
        self, now: datetime | None = None, asked: Asked | None = None
    ) -> tuple[BabyCard, ...]:
        """F88: by day, only once something it shows is logged (never an empty box); at night
        also when someone's on. `asked`: what a tap asked of one of them (F91, KB11)."""
        now = now or clock.now()
        asked = asked or Asked()
        found = (
            self.card(baby, now, asked if asked.child_id == baby.id else Asked())
            for baby in self.logs.babies()
            if self.logs.last(baby.id, *ON_CARD) is not None
            or (self.shifts.night_of(now) is not None and self.on(now))
        )
        return tuple(found)

    def on(self, now: datetime) -> str:
        on = self.shifts.on_shift(self.shifts.tonight(now))
        return on.called if on is not None else ""

    def card(self, baby: Child, now: datetime, asked: Asked | None = None) -> BabyCard:
        asked = asked or Asked()
        asking, at = asked.question, asked.at
        night = self.shifts.night_of(now) is not None
        state = length = since = ""
        asleep = self.logs.asleep(baby.id)
        gone = self.logs.away(baby.id)
        if gone is not None and asleep is None:
            minutes = round((now - gone.at).total_seconds() / 60)
            state = "Away"  # by day only the hours: beside "at grandparents'"
            by_day = f"{minutes // 60}h" if minutes >= 60 else f"{minutes}m"
            length = short_length(minutes) if night else by_day
            since = f"at {place}" if (place := gone.details.get("place", "")) else ""
        if asleep is not None:
            down, since_when = asleep
            minutes = round((now - since_when).total_seconds() / 60)
            state = "Asleep" if down else "Awake"
            length = short_length(minutes) if night else tight_length(minutes)
            if down:
                since = f"since {self.day_time(since_when, now)}"
        fed, diaper = self.logs.last(baby.id, "feed"), self.logs.last(baby.id, "diaper")
        away = self.logs.away(baby.id, at) is not None
        third = "home" if away else self.logs.sleep_kind(baby.id, at)
        kinds = ("feed", "diaper", third)
        answers = tuple(
            CardButton(
                words,
                baby.id,
                asking,
                amount=details.get("amount", ""),
                diaper=details.get("diaper", ""),
                side=details.get("side", ""),
                place=details.get("place", ""),
            )
            for words, details in self.logs.card_choices(baby.id, asking)
        )
        meds = dose = None
        told: tuple[Rough, ...] = ()
        question = self.logs.question(baby.id, asking) if answers else ""
        if asked.open and asking == "meds":
            meds, question = self.meds(baby, now), "Which one?"
        elif asked.open and asking == "dose" and (given := self.given(baby.id, asked.medicine)):
            dose, question = self.dose_ask(baby, given, at, now), given.says()
        elif asking == "home" and away and not night:
            told, question = TOLD, "Welcome back"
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
                    ask=bool(self.logs.card_choices(baby.id, kind))
                    or (kind == "home" and not night),
                )
                for kind in kinds
            ),
            (last.key, label, self.undo_said(last, label, asked.open))
            if last is not None
            else None,
            question,
            answers,
            self.logs.slider(baby.id) if asking == "feed" else None,
            time_pick(at, now, self.logs.tz()) if asked.open else None,
            self.note(baby, now) if asked.open else "",
            meds,
            dose,
            self.last_time(baby.id, "dose", now) if asked.open else "",
            self.last_time(baby.id, "bath", now) if asked.open else "",
            told,
        )

    # ----- KB12: her medicines ------------------------------------------------------

    def given(self, child_id: int, medicine_id: int) -> Medicine | None:
        """A medicine the card may log: one of hers, not stopped or finished."""
        return next((m for m in self.medicines.active(child_id) if m.id == medicine_id), None)

    def meds(self, baby: Child, now: datetime) -> tuple[Med, ...]:
        found = []
        for medicine in self.medicines.active(baby.id):
            last = self.medicines.last_dose(baby.id, medicine.name, now)
            when = f"last {self.at_time(last.at, now)}" if last is not None else "none lately"
            found.append(Med(medicine.id, medicine.says(), when))
        return tuple(found)

    def last_time(self, child_id: int, kind: str, now: datetime) -> str:
        last = self.logs.last(child_id, kind, before=now)
        return f"last {self.day_time(last.at, now)}" if last is not None else ""

    def dose_ask(
        self, baby: Child, medicine: Medicine, at: datetime | None, now: datetime
    ) -> DoseAsk:
        when = at or now
        near = self.medicines.near_dose(baby.id, medicine.name, when)
        if near is not None:
            words = self.medicines.near_words(baby, medicine.name, when, near)
            return DoseAsk(medicine.id, words, True, near.key)
        line = f"This logs it as given {self.at_time(at, now) if at else 'now'}."
        last = self.medicines.last_dose(baby.id, medicine.name, now)
        if last is not None:
            by = f", given by {last.by_name}" if last.by_name else ""
            line += f" The last one was {self.at_time(last.at, now)}{by}."
        return DoseAsk(medicine.id, line, False, "")

    def give(self, form: dict[str, str], by: Member | None) -> bool:
        """KB12: "Log it". False when it has to be asked again: a dose too close to it was
        logged since the question was drawn (a second tap, or the other parent). Raises
        ValueError for one the card can't log."""
        child_id, picked = int(form.get("child", "0") or 0), form.get("medicine", "")
        medicine = self.given(child_id, int(picked)) if picked.isdigit() else None
        if medicine is None or child_id not in {b.id for b in self.logs.babies()}:
            raise ValueError("not one of her medicines")
        if by is not None and not self.logs.children.can_act_for(by.id, child_id):
            raise ValueError("not theirs to log")
        at = picked_time(form.get("at", ""), clock.now())
        near = self.medicines.near_dose(child_id, medicine.name, at or clock.now())
        if near is not None and near.key != form.get("seen", ""):
            return False
        details = {"medicine": medicine.name, "dose": medicine.dose}
        self.logs.log(child_id, "dose", details, at=at, by=by or self.up_with_her())
        return True

    def up_with_her(self) -> Member | None:
        """On a frame: the parent on shift at night; by day nobody in particular."""
        night = self.shifts.night_of(clock.now())
        return self.shifts.on_shift(night) if night is not None else None

    def undo_said(self, last: ChildLog, label: str, opened: bool) -> str:
        """'5oz feed', or on the opened card 'Asleep at 1:00' for one filled in later (KB11)."""
        said = undo_words(label)
        if not opened or datetime.fromisoformat(last.made) - last.at < timedelta(minutes=2):
            return said
        return f"{said} at {self.day_time(last.at, clock.now())}"

    def note(self, baby: Child, now: datetime) -> str:
        """KB11: the last dirty diaper, a plain fact; "" when none was ever logged."""
        dirty = self.logs.last_dirty(baby.id, now)
        if dirty is None:
            return ""
        if dirty.kind == "home":  # KB13: she had one there, nobody knows when
            return baby.spoken("The last dirty diaper was while she was away.")
        return f"Last dirty diaper {self.at_time(dirty.at, now)}."

    def at_time(self, moment: datetime, now: datetime) -> str:
        """'at 1:40', 'yesterday at 1:40'."""
        return at_words(moment, now, self.logs.tz())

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
        what = fed.details.get("amount", "") or what.removesuffix("s").removesuffix(" side")
        return f"{when} · {what}" if what and not when[0].isalpha() else when

    def tap(self, form: dict[str, str], by: Member | None) -> bool:
        """A button on the card: logs it now, or at the time picked (KB11). `by`: who's signed
        in on a phone; on a frame at night, the parent on shift; otherwise nobody in
        particular."""
        child_id = int(form.get("child", "0") or 0)
        kind = form.get("kind", "")
        if child_id not in {b.id for b in self.logs.babies()}:
            return False
        if undo := form.get("undo"):  # F91: only the one the card offers
            last = self.logs.undoable(child_id)
            return (
                last is not None and last.key == undo and self.logs.undo(child_id, undo) is not None
            )
        if kind not in ON_CARD:
            return False
        try:
            at = picked_time(form.get("at", ""), clock.now())
        except ValueError:
            return False
        by = by or self.up_with_her()
        if self.logs.already(child_id, kind, at) is not None:  # F89: a second tap changes nothing
            return True
        details = {k: form.get(k, "") for k in ("amount", "diaper")}
        if kind == "away":  # KB13
            known = form.get("place") in {place for _, place in PLACES}
            details = {"place": form["place"]} if known else {}
        elif kind == "home":
            details = {k: str(n) for k, n in told_from(form).items()}
        if form.get("side") in SIDES:  # KB14
            details["side"] = form["side"]
        if form.get("ounces") or form.get("ml"):  # F95: the slider
            details["amount"] = slid(form)
        self.logs.log(child_id, kind, details, at=at, by=by)
        return True
