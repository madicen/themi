"""KB7: the baby card in the wall's Together column (the baby is everyone's job).

Only the current state and the last of each kind: asleep or awake and for how long, the last
feed and side, the last diaper, who's on. Never a day's totals or a chart. An initial, no
photo. KB2's buttons under it: a tap logs it now. By day it looks like the column's other rows
and isn't there until something is logged (F88). At night the wall dims and the card is
what stays lit, big enough to read across the room."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from themi import clock
from themi.accounts import Child, Member
from themi_home.baby import QUESTIONS, TAPPABLE, BabyLogs, ChildLog, undo_label, what_words
from themi_home.baby_nights import BabyShifts


@dataclass(frozen=True)
class CardButton:
    label: str
    child_id: int
    kind: str
    amount: str = ""
    diaper: str = ""
    ask: bool = False  # F91, F92: asks how much, or which, first
    undo: str = ""  # F91: takes this log back


@dataclass(frozen=True)
class BabyCard:
    child_id: int
    initial: str  # the avatar: never a photo
    name: str  # "Allie"
    state: str  # "Allie · asleep 35 min", or the name alone before any sleep log
    since: str  # "Nap from 2:25 pm", "Asleep since 1:05 am", or ""
    lines: tuple[str, ...]  # "Last fed 2:10 pm, 4oz", "Last diaper 1:50 pm"
    on: str  # "Erin is on tonight", or ""
    buttons: tuple[CardButton, ...]
    question: str = ""  # F91, F92: "How much?" is showing, its answers in the buttons' place
    answers: tuple[CardButton, ...] = ()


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
        night = self.shifts.night_of(now) is not None
        found = (
            self.card(baby, now, asking[1] if asking[0] == baby.id else "")
            for baby in self.logs.babies()
        )
        return tuple(c for c in found if c.buttons or (night and c.on))

    def card(self, baby: Child, now: datetime, asking: str = "") -> BabyCard:
        zone = self.logs.tz()
        night = self.shifts.night_of(now) is not None
        state, since = baby.called, ""
        asleep = self.logs.asleep(baby.id)
        if asleep is not None:
            down, at = asleep
            minutes = round((now - at).total_seconds() / 60)
            state = f"{baby.called} · {'asleep' if down else 'awake'} {short_length(minutes)}"
            if down:
                since = f"{'Asleep since' if night else 'Nap from'} {wall_time(at, zone)}"
        lines = []
        fed = self.logs.last(baby.id, "feed")
        if fed is not None:
            lines.append(self.fed_words(fed, zone))
        if not night:  # the night layout keeps to what matters at 3 am
            diaper = self.logs.last(baby.id, "diaper")
            if diaper is not None:
                lines.append(f"Last diaper {wall_time(diaper.at, zone)}")
        on = self.shifts.on_shift(self.shifts.tonight(now))
        buttons = [
            CardButton(
                b.label,
                baby.id,
                str(b.payload["kind"]),
                ask=bool(b.payload.get("ask")),
            )
            for b in self.logs.buttons(baby.id)
        ]
        last = self.logs.undoable(baby.id)
        if last is not None:
            buttons.append(CardButton(undo_label(last), baby.id, "", undo=last.key))
        answers = tuple(
            CardButton(
                words,
                baby.id,
                asking,
                amount=details.get("amount", ""),
                diaper=details.get("diaper", ""),
            )
            for words, details in self.logs.choices(baby.id, asking)
        )
        return BabyCard(
            baby.id,
            baby.called[:1].upper(),
            baby.called,
            state,
            since,
            tuple(lines),
            f"{on.called} is on tonight" if on is not None else "",
            tuple(buttons),
            QUESTIONS[asking] if answers else "",
            answers,
        )

    @staticmethod
    def fed_words(fed: ChildLog, zone: object) -> str:
        what = what_words("feed", fed.details)
        return f"Last fed {wall_time(fed.at, zone)}" + ("" if what == "a feed" else f", {what}")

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
        self.logs.log(child_id, kind, details, by=by)
        return True
