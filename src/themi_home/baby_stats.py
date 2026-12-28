"""KB15: a baby's day and week, worked out from her logs in code: never by a model. The page
(`web/baby_day_pages.py`), the pictures and chat (KB16) all say what's worked out here.

Averages come from full days only: not today, nor a day she was partly away, nor one with
nothing logged; each says which were left out. Plain numbers, and never "too little", "late"
or "normal": what's usual for her is her pediatrician's to say.

Energy: none. It reads her logs and pushes nothing."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import TypedDict
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Child
from themi.core.wording import and_list
from themi_home.baby import (
    ML_PER_OZ,
    BabyLogs,
    ChildLog,
    at_words,
    measured,
    slider_from,
    what_words,
)
from themi_home.baby_away import Away, hours_in, spans, told_words
from themi_home.baby_nights import BabyShifts

WEEK = 7  # the days shown, today the last
FEWEST = 3  # full days for an average
# A sleep longer than this is one whose waking wasn't logged: nobody knows when it ended.
LONGEST_SLEEP = timedelta(hours=16)
GREW = timedelta(minutes=30)  # "Worth knowing": the week's end differs from its start
BEDTIME_WITHIN = 20  # minutes, every evening
LABEL_APART, PHONE_APART = 9.0, 20.0  # percent of a day between two feeds' labels
EVENING = (time(17, 0), time(23, 59))  # when "down for the night" can be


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


def minutes(span: timedelta) -> int:
    return round(span.total_seconds() / 60)


def last_dirty_line(logs: BabyLogs, baby: Child, now: datetime) -> str:
    """'Last dirty diaper yesterday at 1:40.'; "" when none was ever logged."""
    dirty = logs.last_dirty(baby.id, now)
    if dirty is None:
        return ""
    if dirty.kind == "home":  # KB13: she had one there, nobody knows when
        return baby.spoken("The last dirty diaper was while she was away.")
    return f"Last dirty diaper {at_words(dirty.at, now, logs.tz())}."


# ----- a day --------------------------------------------------------------------------


@dataclass(frozen=True)
class Stretch:
    """A sleep. `end` is now for one that's going on; `cut`: she was away by its end, so
    nobody knows how long it really was."""

    start: datetime
    end: datetime
    going: bool = False
    cut: bool = False

    @property
    def length(self) -> timedelta:
        return self.end - self.start


@dataclass(frozen=True)
class Feed:
    at: datetime
    words: str  # "4oz", "left side", "a feed"
    size: float | None  # in the household's unit; None for a side, or no amount
    nursed: bool


@dataclass(frozen=True)
class Diaper:
    at: datetime
    which: str  # "wet", "dirty", "both", or ""

    @property
    def wet(self) -> bool:
        return self.which in ("wet", "both")

    @property
    def dirty(self) -> bool:
        return self.which in ("dirty", "both")


@dataclass(frozen=True)
class Day:
    day: date
    start: datetime
    end: datetime  # the next midnight: a day can be 23 or 25 hours
    now: datetime
    sleeps: tuple[Stretch, ...]  # whole, so one over midnight is in both days
    feeds: tuple[Feed, ...]
    diapers: tuple[Diaper, ...]
    away: tuple[Away, ...]
    unit: str
    lost: bool = False  # a sleep's end wasn't logged
    gap: int | None = None  # minutes, the longest from one of its feeds to the next
    doses: tuple[str, ...] = ()  # "Tylenol 2.5ml"

    @property
    def until(self) -> datetime:
        return min(self.end, self.now)

    @property
    def today(self) -> bool:
        return self.start <= self.now < self.end

    @property
    def empty(self) -> bool:
        return not (self.sleeps or self.feeds or self.diapers or self.away)

    @property
    def slept(self) -> timedelta:
        cut = (min(s.end, self.until) - max(s.start, self.start) for s in self.sleeps)
        return sum((max(timedelta(), c) for c in cut), timedelta())

    @property
    def milk(self) -> float:
        return sum(f.size or 0 for f in self.feeds)

    @property
    def bottles(self) -> tuple[Feed, ...]:
        return tuple(f for f in self.feeds if not f.nursed)

    @property
    def nursed(self) -> tuple[Feed, ...]:
        return tuple(f for f in self.feeds if f.nursed)

    @property
    def wet(self) -> int:
        return sum(d.wet for d in self.diapers)

    @property
    def dirty(self) -> int:
        return sum(d.dirty for d in self.diapers)

    def across(self, moment: datetime) -> float:
        """How far through the day it is, in percent, for drawing it."""
        whole = (self.end - self.start).total_seconds()
        part = (min(max(moment, self.start), self.end) - self.start).total_seconds()
        return round(100 * part / whole, 2)


def amount_words(size: float, unit: str) -> str:
    """'28oz', '4.2oz', '840ml'."""
    return f"{round(size, 1):g}oz" if unit == "oz" else f"{round(size):d}ml"


def in_unit(amount: str, unit: str) -> float | None:
    """'4oz' in ml: 120. None for one it can't read."""
    size = measured(amount)
    if size is None:
        return None
    value, had = size
    if had == unit:
        return value
    return value * ML_PER_OZ if unit == "ml" else value / ML_PER_OZ


def stretches(entries: Sequence[ChildLog], now: datetime) -> tuple[list[Stretch], list[datetime]]:
    """Her sleeps, from logs in order, and when each began whose waking was never logged."""
    found: list[Stretch] = []
    lost: list[datetime] = []
    down: datetime | None = None

    def close(end: datetime, *, going: bool = False, cut: bool = False) -> None:
        assert down is not None
        if end - down > LONGEST_SLEEP:
            lost.append(down)
        elif end > down:
            found.append(Stretch(down, end, going, cut))

    for entry in entries:
        if entry.kind == "sleep" and down is None:
            down = entry.at
        elif entry.kind in ("wake", "away", "home") and down is not None:
            close(entry.at, cut=entry.kind != "wake")
            down = None
    if down is not None:
        close(now, going=True)
    return found, lost


def _feed(entry: ChildLog, unit: str) -> Feed:
    amount, side = entry.details.get("amount", ""), entry.details.get("side", "")
    words = amount or what_words("feed", entry.details)
    return Feed(entry.at, words, in_unit(amount, unit), bool(side) and not amount)


# ----- a week -------------------------------------------------------------------------


@dataclass(frozen=True)
class Stat:
    label: str
    average: str
    span: str  # "24oz to 31oz", "the same every day"


@dataclass(frozen=True)
class Week:
    child: Child
    days: tuple[Day, ...]  # the oldest first, today last
    fed_by: str  # KB14: "bottles", "nursing", "both", ""
    unit: str
    stats: tuple[Stat, ...]
    full: int  # how many full days they're from
    left_out: str  # "Left out: Friday, away for part of it."
    medicine: str
    weight: str
    knowing: tuple[str, ...]  # at most three plain facts
    zone: ZoneInfo = field(repr=False)

    @property
    def basis(self) -> str:
        """What the averages are over, or why there are none."""
        if not self.stats:
            return f"Averages come after {FEWEST} full days of logs."
        return f"Averages over the last {self.full} full days."

    def of(self, day: date) -> Day:
        """That day, or today's for one that isn't shown."""
        return next((d for d in self.days if d.day == day), self.days[-1])

    def stat_words(self, stat: Stat) -> str:
        """'Milk in a day: 21oz on average (20oz to 26oz).'"""
        return f"{stat.label}: {stat.average} on average ({stat.span})."

    # ----- in words (the page's top, the pictures, chat) ------------------------------

    def day_words(self, day: Day) -> str:
        """'Slept 14 hr 20 min. Fed 7 times, 29oz in all. 6 diapers, 1 dirty.'"""
        if not (day.sleeps or day.feeds or day.diapers):
            return "Nothing is logged for this day."
        parts = [f"Slept {short_length(minutes(day.slept))}."] if day.sleeps else []
        parts += [self.fed_words(day)] if day.feeds else []
        if day.diapers:
            count = len(day.diapers)
            dirty = f", {day.dirty} dirty" if day.dirty else ""
            parts.append(f"{count} diaper{'' if count == 1 else 's'}{dirty}.")
        return " ".join(parts)

    def fed_words(self, day: Day) -> str:
        milk = f", {amount_words(day.milk, self.unit)}" if day.milk else ""
        if self.fed_by == "both" or (day.bottles and day.nursed):
            parts = []
            if day.bottles:
                parts.append(f"{_times(len(day.bottles), 'bottle')}{milk}")
            if day.nursed:
                parts.append(f"nursed {_often(len(day.nursed))}")
            said = ", and ".join(parts)
            return f"{said[:1].upper()}{said[1:]}."
        if day.nursed:
            return f"Nursed {_often(len(day.nursed))}."
        return f"Fed {_often(len(day.feeds))}{f'{milk} in all' if milk else ''}."

    def away_words(self, day: Day) -> tuple[str, ...]:
        """'Away at grandparents', 9:00 am to 3:30 pm. They said: slept about 1 hour.'"""
        out = []
        for away in day.away:
            place = f" at {away.place}" if away.place else ""
            left = wall_time(away.left, self.zone) if away.left >= day.start else "the day before"
            back = "now"
            if away.back is not None:
                back = wall_time(away.back, self.zone) if away.back < day.end else "the next day"
            told = f" They said: {told_words(away.told)}." if away.told else ""
            out.append(f"Away{place}, from {left} to {back}; those hours aren't counted.{told}")
        return tuple(out)

    def milk_words(self, day: Day) -> str:
        """Beside a day in the week: '29oz', '7 feeds' for who nurses, '' with none."""
        if day.milk:
            return amount_words(day.milk, self.unit)
        return _times(len(day.feeds), "feed") if day.feeds else ""

    def hours(self, day: Day) -> tuple[tuple[float, str], ...]:
        """Where the drawing's lines go, in percent, and their words."""
        named = ((0, "12 am"), (6, "6 am"), (12, "noon"), (18, "6 pm"))
        return tuple(
            (day.across(datetime.combine(day.day, time(hour), self.zone)), words)
            for hour, words in named
        )

    def labels(self, day: Day) -> tuple[tuple[float, str, bool], ...]:
        """Over each feed's mark: "4oz", "L", and whether a phone has no room for it; left out
        where it would run into the last one's (`events` has them all)."""
        out: list[tuple[float, str, bool]] = []
        narrow = -PHONE_APART
        for feed in day.feeds:
            x = day.across(feed.at)
            words = {"left side": "L", "right side": "R", "both sides": "L+R"}.get(feed.words, "")
            if feed.size is not None:
                words = amount_words(feed.size, self.unit)
            if words and (not out or x - out[-1][0] >= LABEL_APART):
                tight = x - narrow < PHONE_APART
                out.append((x, words, tight))
                narrow = narrow if tight else x
        return tuple(out)

    def events(self, day: Day) -> list[tuple[datetime, str]]:
        """The day in words, in order: what the drawing shows, for a screen reader."""
        zone, out = self.zone, []
        for s in day.sleeps:
            began, length = wall_time(s.start, zone), short_length(minutes(s.length))
            words = f"Asleep {began} to {wall_time(s.end, zone)}, {length}"
            out.append((s.start, f"Asleep since {began}, {length} so far" if s.going else words))
        out += [(f.at, f"{_cap(f.words)} at {wall_time(f.at, zone)}") for f in day.feeds]
        out += [
            (d.at, f"{_cap(what_words('diaper', {'diaper': d.which}))} at {wall_time(d.at, zone)}")
            for d in day.diapers
        ]
        return sorted(out)


class Shown(TypedDict):
    """What her page draws: the week, and the day of it that was picked."""

    week: Week
    day: Day
    baby: Child


def _cap(words: str) -> str:
    return words[:1].upper() + words[1:]


def _times(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"


def _often(count: int) -> str:
    return "once" if count == 1 else f"{count} times"


class BabyStats:
    def __init__(self, logs: BabyLogs, shifts: BabyShifts) -> None:
        self.logs = logs
        self.shifts = shifts

    def week(self, baby: Child, now: datetime | None = None, length: int = WEEK) -> Week:
        """The last `length` days: a week everywhere, unless chat was asked for more."""
        now, zone = (now or clock.now()).astimezone(UTC), self.logs.tz()
        today = now.astimezone(zone).date()
        first = today - timedelta(days=length - 1)
        start = datetime.combine(first, time(), zone)
        # from two days before: a sleep, or a night, that began before the first day
        entries = self.logs.between(
            baby.id, start - timedelta(days=2), now + timedelta(microseconds=1)
        )
        sleeps, lost = stretches(entries, now)
        amounts = [e.details.get("amount", "") for e in entries if e.kind == "feed"]
        unit = slider_from([a for a in reversed(amounts) if a]).unit
        away = spans(self.logs, baby.id, start - timedelta(days=2), now)
        days = tuple(
            self._day(first + timedelta(days=i), now, zone, entries, sleeps, lost, away, unit)
            for i in range(length)
        )
        full, left_out = self._full(baby, days)
        nights = self._nights(days, sleeps, lost, away, now)
        fed_by = self.logs.fed_by(baby.id)
        return Week(
            baby,
            days,
            fed_by,
            unit,
            self._stats(full, nights, fed_by, unit),
            len(full),
            left_out,
            self._medicine(entries, start),
            self._weight(baby, zone),
            self._knowing(baby, nights, now, zone),
            zone,
        )

    def _day(
        self, day: date, now: datetime, zone: ZoneInfo, entries: list[ChildLog],
        sleeps: list[Stretch], lost: list[datetime], away: list[Away], unit: str,
    ) -> Day:  # fmt: skip
        start = datetime.combine(day, time(), zone)
        end = datetime.combine(day + timedelta(days=1), time(), zone)
        mine = [e for e in entries if start <= e.at < end]
        return Day(
            day,
            # in UTC, so a length over a clock change is the real one
            start.astimezone(UTC),
            end.astimezone(UTC),
            now,
            tuple(s for s in sleeps if s.start < end and s.end > start),
            tuple(_feed(e, unit) for e in mine if e.kind == "feed"),
            tuple(Diaper(e.at, e.details.get("diaper", "")) for e in mine if e.kind == "diaper"),
            tuple(a for a in away if a.left < end and a.until(now) > start),
            unit,
            any(start - timedelta(days=1) <= at < end for at in lost),
            _longest_gap(start, end, entries, away),
            tuple(what_words("dose", e.details) for e in mine if e.kind == "dose"),
        )

    def for_chat(self, baby: Child, days: int) -> str:
        """KB16: what the model answers from: each day's sums and the averages, never the
        rows. The same numbers as the page's."""
        week = self.week(baby, length=max(days, WEEK))
        lines = [self._day_line(week, day) for day in week.days[-days:]]
        lines.append(" ".join(p for p in (week.basis, week.left_out) if p))
        lines += [week.stat_words(s) for s in week.stats]
        return "\n".join([*lines, *week.knowing])

    def _day_line(self, week: Week, day: Day) -> str:
        parts = [f"{day.day:%a %b} {day.day.day}{', so far' if day.today else ''}:"]
        parts.append(week.day_words(day))
        known = [s.length for s in day.sleeps if not s.cut]
        if known:
            parts.append(f"Longest sleep {short_length(minutes(max(known)))}.")
        if woke := sum(self._at_night(day, s) for s in day.sleeps):
            parts.append(f"Woke {_often(woke)} between 10 pm and 6 am.")
        if day.gap is not None:
            parts.append(f"Longest between feeds {short_length(day.gap)}.")
        if day.doses:
            parts.append(f"Medicine: {', '.join(day.doses)}.")
        return " ".join([*parts, *week.away_words(day)])

    def _at_night(self, day: Day, sleep: Stretch) -> bool:
        """Whether it ended in a waking that night, on that day."""
        if sleep.going or sleep.cut or not day.start <= sleep.end < day.end:
            return False
        return not 6 <= sleep.end.astimezone(self.logs.tz()).hour < 22

    def _full(self, baby: Child, days: tuple[Day, ...]) -> tuple[list[Day], str]:
        """The days an average may use, and which were left out and why."""
        first = self.logs.first(baby.id)
        full, away, nothing, partly = [], [], [], []
        for day in days[:-1]:  # never today
            name = f"{day.day:%A}"
            if first is None or day.end <= first.at:
                continue  # before the log began: nothing to say about it
            if day.away:
                away.append(name)
            elif day.empty:
                nothing.append(name)
            elif day.start < first.at or day.lost:
                partly.append(name)
            else:
                full.append(day)
        why = [
            f"{and_list(names)} ({words})"
            for names, words in (
                (away, "away for part of it"),
                (nothing, "nothing logged"),
                (partly, "only partly logged"),
            )
            if names
        ]
        return full, f"Left out: {', '.join(why)}." if why else ""

    def _nights(
        self, days: tuple[Day, ...], sleeps: list[Stretch], lost: list[datetime],
        away: list[Away], now: datetime,
    ) -> list[tuple[date, list[Stretch]]]:  # fmt: skip
        """Each night of the week that's over and was at home, with its sleeps: those mostly
        inside it."""
        out = []
        for day in days[:-1]:
            start, end = (t.astimezone(UTC) for t in self.shifts.window(day.day))
            if end > now or hours_in(away, start, end) or any(start <= at < end for at in lost):
                continue
            mine = [
                s for s in sleeps
                if min(s.end, end) - max(s.start, start) > s.length / 2 and not s.cut
            ]  # fmt: skip
            if mine:
                out.append((day.day, mine))
        return out

    def _stats(
        self, full: list[Day], nights: list[tuple[date, list[Stretch]]], fed_by: str, unit: str
    ) -> tuple[Stat, ...]:
        if len(full) < FEWEST:
            return ()
        stats: list[Stat | None] = []

        def milk(size: float) -> str:
            return amount_words(size, unit)

        fed = [d for d in full if d.feeds]
        both = fed_by == "both" or (any(d.bottles for d in fed) and any(d.nursed for d in fed))
        if any(f.size for d in fed for f in d.feeds):
            # a bottle whose amount nobody said would make its day look like less
            told = [d for d in fed if all(f.size is not None for f in d.bottles)]
            stats.append(
                _stat("From bottles in a day" if both else "Milk in a day",
                      [d.milk for d in told], milk)
            )  # fmt: skip
            if len(told) >= FEWEST:
                each = [f.size for d in told for f in d.bottles if f.size is not None]
                stats.append(_stat("At each bottle" if both else "Milk at each feed", each, milk))
        if both:
            stats.append(_stat("Bottles in a day", [len(d.bottles) for d in fed], _one))
            stats.append(_stat("Nursed in a day", [len(d.nursed) for d in fed], _one))
        else:
            stats.append(_stat("Feeds in a day", [len(d.feeds) for d in fed], _one))
        gaps = [d.gap for d in fed if d.gap is not None]
        stats.append(_stat("Longest between feeds", gaps, _five))
        changed = [d for d in full if d.diapers]
        stats.append(_stat("Wet diapers in a day", [d.wet for d in changed], _one))
        stats.append(_stat("Dirty diapers in a day", [d.dirty for d in changed], _one))
        slept = [minutes(d.slept) for d in full if d.sleeps]
        stats.append(_stat("Sleep in 24 hours", slept, _five))
        longest = [minutes(max(s.length for s in found)) for _, found in nights]
        stats.append(_stat("Longest sleep at night", longest, _five))
        return tuple(s for s in stats if s is not None)

    def _medicine(self, entries: list[ChildLog], start: datetime) -> str:
        """'Medicine this week: Vitamin D 7 times, Tylenol once.'"""
        names = [
            e.details.get("medicine") or "a dose"
            for e in entries if e.kind == "dose" and e.at >= start
        ]  # fmt: skip
        if not names:
            return ""
        said = (f"{name} {_often(count)}" for name, count in Counter(names).most_common())
        return f"Medicine this week: {', '.join(said)}."

    def _weight(self, baby: Child, zone: ZoneInfo) -> str:
        """'Last weighed 14 lb 2 oz, on December 14.'"""
        found = next(
            (e for e in self.logs.newest(baby.id, "growth", 30) if e.details.get("weight")), None
        )
        if found is None:
            return ""
        on = found.at.astimezone(zone)
        return f"Last weighed {found.details['weight']}, on {on:%B} {on.day}."

    def _knowing(
        self, baby: Child, nights: list[tuple[date, list[Stretch]]], now: datetime, zone: ZoneInfo
    ) -> tuple[str, ...]:
        """At most three plain facts, from fixed rules. No advice."""
        facts = [last_dirty_line(self.logs, baby, now)]
        if len(nights) >= FEWEST:
            (first, one), (last, other) = nights[0], nights[-1]
            was, came = (max(s.length for s in found) for found in (one, other))
            if abs(came - was) >= GREW:
                facts.append(
                    f"{baby.called}'s longest sleep at night was {_five(minutes(was))} on "
                    f"{first:%A} night and {_five(minutes(came))} on {last:%A} night."
                )
        if usual := _bedtime(nights, zone):
            facts.append(
                f"{baby.called} went down for the night within {BEDTIME_WITHIN} minutes of "
                f"{usual} every evening."
            )
        return tuple(f for f in facts if f)


def _stat(label: str, values: Sequence[float], show: Callable[[float], str]) -> Stat | None:
    """None with too few to average, or nothing but zeros (nobody logs it)."""
    if len(values) < FEWEST or not any(values):
        return None
    low, high = show(min(values)), show(max(values))
    span = "the same every time" if low == high else f"{low} to {high}"
    return Stat(label, show(sum(values) / len(values)), span)


def _one(count: float) -> str:
    return f"{round(count, 1):g}"


def _five(mins: float) -> str:
    """A length to the nearest five minutes: they're logged by hand."""
    return short_length(5 * round(mins / 5))


def _longest_gap(
    start: datetime, end: datetime, entries: list[ChildLog], away: list[Away]
) -> int | None:
    """The longest time from one of the day's feeds to the next, in minutes; one with time
    away in it isn't known."""
    fed = [e.at for e in entries if e.kind == "feed"]
    gaps = [
        minutes(after - at)
        for at, after in pairwise(fed)
        if start <= at < end and not hours_in(away, at, after)
    ]
    return max(gaps, default=None)


def _bedtime(nights: list[tuple[date, list[Stretch]]], zone: ZoneInfo) -> str:
    """'7:30', when every evening's down for the night was near it; '' otherwise."""
    starts = []
    for _, found in nights:
        local = min(s.start for s in found).astimezone(zone)
        if not EVENING[0] <= local.time() <= EVENING[1]:
            return ""
        starts.append(local.hour * 60 + local.minute)
    if len(starts) < FEWEST + 1:
        return ""
    usual = 5 * round(sorted(starts)[len(starts) // 2] / 5)
    if any(abs(s - usual) > BEDTIME_WITHIN for s in starts):
        return ""
    return f"{usual // 60 % 12 or 12}:{usual % 60:02d}"
