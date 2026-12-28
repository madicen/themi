"""KB16: a baby's day, and her week for the pediatrician, as pictures. Drawn in code from
KB15's numbers (`baby_stats`), never by a model, and sent to whoever asked; in words where a
picture can't go. Her called name and the dates are all that's on them: no birth date, no photo.

Energy: none. Both are answers to what they asked for (`baby_picture`, "neither")."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from themi.accounts import Child, Member
from themi.channels.outbox import Priority
from themi.core.services import Services
from themi.core.tools import ToolContext, tool
from themi.core.wording import and_list
from themi.drawing.svg import write_svg
from themi.drawing.text import fit, text_width, wrap
from themi.standard.day_card import THEMES
from themi.standard.drawings import DrawingsPreferences
from themi_home import keys
from themi_home.baby import which_baby
from themi_home.baby_stats import Day, Shown, Week, wall_time

TEMPLATES = Path(__file__).parent / "drawing_templates"
KIND = "baby_picture"
WIDTH, PNG_WIDTH = 540, 1080
PAD = 28.0
RIGHT = WIDTH - PAD
DAY_ROOM, WEEK_ROOM = (84.0, RIGHT), (90.0, RIGHT - 62)  # where a midnight-to-midnight goes
AVERAGE_X = 226
FROM = "From what's been logged. Her pediatrician can say what's usual for her."


@dataclass
class Sheet:
    """What's drawn, from the top down: `y` is where the next thing goes."""

    colors: dict[str, str]
    y: float = 0.0

    def __post_init__(self) -> None:
        self.shapes: list[dict[str, Any]] = []

    def text(
        self, x: float, y: float, words: str, size: float = 14, *, bold: bool = False,
        color: str = "ink", anchor: str = "start",
    ) -> None:  # fmt: skip
        self.shapes.append(
            {"is": "text", "x": x, "y": y, "words": words, "size": size, "bold": bold,
             "fill": self.colors[color], "anchor": anchor}
        )  # fmt: skip

    def rect(self, x: float, y: float, width: float, height: float, fill: str, rx: float) -> None:
        paint = "url(#away)" if fill == "away" else self.colors[fill]
        self.shapes.append(
            {"is": "rect", "x": x, "y": y, "width": width, "height": height, "fill": paint,
             "rx": rx}
        )  # fmt: skip

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str = "grid") -> None:
        self.shapes.append(
            {"is": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "stroke": self.colors[color]}
        )

    def dot(self, x: float, y: float, full: bool) -> None:
        fill = self.colors["ink" if full else "bg"]
        self.shapes.append(
            {"is": "dot", "x": x, "y": y, "fill": fill, "stroke": self.colors["ink"]}
        )

    def words(self, said: str, size: float = 14, color: str = "ink", lines: int = 6) -> None:
        """A paragraph across the picture."""
        for line in wrap(said, size, RIGHT - PAD, lines):
            self.y += size * 1.4
            self.text(PAD, self.y, line, size, color=color)

    def key(self, *marks: tuple[str, str]) -> None:
        """What the marks mean, on a line: ("full" or "hollow" or a fill, its words)."""
        self.y += 20
        x = PAD
        for mark, words in marks:
            if mark in ("full", "hollow"):
                self.dot(x + 5, self.y - 4, mark == "full")
                x += 16
            elif mark:
                self.rect(x, self.y - 10, 22, 11, mark, 3)
                x += 28
            self.text(x, self.y, words, 12, color="muted")
            x += text_width(words, 12) + 18

    def svg(self) -> str:
        return write_svg(
            "baby_card.svg", [TEMPLATES], width=WIDTH, height=round(self.y + PAD),
            c=self.colors, shapes=self.shapes,
        )  # fmt: skip


def _titled(title: str, under: str, theme: str) -> Sheet:
    sheet = Sheet(THEMES[theme], 72)
    sheet.text(PAD, 48, fit(title, 24, RIGHT - PAD, bold=True), 24, bold=True)
    sheet.text(PAD, 72, under, 14, color="muted")
    return sheet


def _across(percent: float, room: tuple[float, float]) -> float:
    return room[0] + (room[1] - room[0]) * percent / 100


def _bars(sheet: Sheet, day: Day, room: tuple[float, float], y: float, height: float) -> None:
    """Her sleeps, and the hours she was away, along a day drawn across `room`."""
    for away in day.away:
        x = _across(day.across(away.left), room)
        width = _across(day.across(away.until(day.until)), room) - x
        sheet.rect(x, y - 4, width, height + 8, "away", 4)
    for sleep in day.sleeps:
        x = _across(day.across(sleep.start), room)
        width = _across(day.across(sleep.end), room) - x
        sheet.rect(x, y, max(width, 1.5), height, "event_edge", 3)


def day_title(baby: Child, day: Day) -> str:
    return f"{baby.called}'s {day.day:%A}"


def day_svg(week: Week, day: Day, theme: str = "light") -> str:
    until = f", up to {wall_time(day.now, week.zone)}" if day.today else ""
    sheet = _titled(
        day_title(week.child, day), f"{day.day:%B} {day.day.day}, {day.day.year}{until}", theme
    )
    sheet.y += 6
    sheet.words(week.day_words(day), 16)
    for line in week.away_words(day):
        sheet.words(line, 13, "muted")
    top = sheet.y + 34
    for percent, words in week.hours(day):
        x = _across(percent, DAY_ROOM)
        sheet.line(x, top - 10, x, top + 142)
        sheet.text(x + 4, top, words, 12, color="muted")
    for words, y in (("Asleep", 34), ("Fed", 90), ("Diaper", 128)):
        sheet.text(PAD, top + y, words, 13)
    _bars(sheet, day, DAY_ROOM, top + 18, 24)
    for percent, words, _ in week.labels(day):
        sheet.text(_across(percent, DAY_ROOM), top + 72, words, 12, anchor="middle")
    for feed in day.feeds:
        sheet.dot(_across(day.across(feed.at), DAY_ROOM), top + 86, not feed.nursed)
    for diaper in day.diapers:
        sheet.dot(_across(day.across(diaper.at), DAY_ROOM), top + 124, diaper.dirty)
    sheet.y = top + 150
    if day.away:
        sheet.key(("event_edge", "asleep"), ("away", "away"))
    if day.nursed:
        fed = (("full", "bottle"),) if day.bottles else ()
        sheet.key(("", "Fed:"), *fed, ("hollow", "nursed"))
    if day.diapers:
        sheet.key(("", "Diapers:"), ("hollow", "wet"), ("full", "dirty, or both"))
    return sheet.svg()


def week_dates(week: Week) -> str:
    """'December 7 to 13, 2026', 'December 28 to January 3, 2027'."""
    first, last = week.days[0].day, week.days[-1].day
    month = "" if first.month == last.month else f"{last:%B} "
    return f"{first:%B} {first.day} to {month}{last.day}, {last.year}"


def week_svg(week: Week, theme: str = "light") -> str:
    sheet = _titled(f"{week.child.called}'s week", week_dates(week), theme)
    top = sheet.y + 20
    foot = top + 32 * len(week.days)
    for percent, words, anchor in (
        (0, "12 am", "start"), (25, "6 am", "middle"), (50, "noon", "middle"),
        (75, "6 pm", "middle"), (100, "12 am", "end"),
    ):  # fmt: skip
        x = _across(percent, WEEK_ROOM)
        sheet.line(x, top, x, foot)
        sheet.text(x, foot + 14, words, 11, color="muted", anchor=anchor)
    for i, day in enumerate(week.days):
        y = top + 32 * i
        sheet.text(PAD, y + 21, f"{day.day:%a} {day.day.day}", 14, bold=True)
        _bars(sheet, day, WEEK_ROOM, y + 7, 18)
        note = "so far" if day.today else "at home" if day.away else ""
        sheet.text(RIGHT, y + (16 if note else 21), week.milk_words(day), 13, bold=True,
                   anchor="end")  # fmt: skip
        if note:
            sheet.text(RIGHT, y + 28, note, 10.5, color="muted", anchor="end")
    sheet.y = foot + 18
    away = (("away", "away"),) if any(d.away for d in week.days) else ()
    sheet.key(("event_edge", "asleep"), *away)
    sheet.y += 12
    sheet.words(" ".join(p for p in (week.basis, week.left_out) if p), 13, "muted")
    if week.stats:
        sheet.y += 24
        sheet.text(AVERAGE_X, sheet.y, "On average", 12, color="muted")
        sheet.text(RIGHT, sheet.y, "Lowest to highest", 12, color="muted", anchor="end")
    for stat in week.stats:
        sheet.line(PAD, sheet.y + 8, RIGHT, sheet.y + 8)
        sheet.y += 27
        sheet.text(PAD, sheet.y, stat.label, 14)
        sheet.text(AVERAGE_X, sheet.y, stat.average, 14, bold=True)
        sheet.text(RIGHT, sheet.y, stat.span, 12, color="muted", anchor="end")
    sheet.y += 8
    for line in (week.medicine, week.weight):
        if line:
            sheet.words(line, 13)
    sheet.y += 6
    sheet.words(week.child.spoken(FROM), 12, "muted")
    return sheet.svg()


# ----- in words ---------------------------------------------------------------------------


def day_text(week: Week, day: Day) -> str:
    """Under the picture, and alone where a picture can't go."""
    when = f"{day_title(week.child, day)}{' so far' if day.today else ''}"
    return "\n".join([f"{when}: {week.day_words(day)}", *week.away_words(day)])


def week_caption(week: Week) -> str:
    return f"{week.child.called}'s week, {week_dates(week)}. {week.basis}"


def week_text(week: Week) -> str:
    """The week with no picture: its averages, a line each."""
    lines = [f"- {week.stat_words(s)}" for s in week.stats]
    under = [p for p in (week.left_out, week.medicine, week.weight) if p]
    return "\n".join([week_caption(week), *lines, *under])


# ----- sending ----------------------------------------------------------------------------


async def send_picture(services: Services, member: Member, week: Week, day: Day | None) -> bool:
    """That day, or the week with no `day`, to `member`: a picture, or its words where one
    can't go. True when a picture went."""
    theme = services.store.preferences(member.id, DrawingsPreferences).picture_theme
    caption = day_text(week, day) if day is not None else week_caption(week)
    drawings = services.maybe(keys.drawings)
    if drawings is not None:
        svg = day_svg(week, day, theme) if day is not None else week_svg(week, theme)
        png = await drawings.png(svg, PNG_WIDTH)
        if png is not None and await services.outbox.send_photo(member, png, caption, kind=KIND):
            return True
    words = caption if day is not None else week_text(week)
    await services.outbox.send(member, words, priority=Priority.REPLY, kind=KIND)
    return False


async def send_asked(services: Services, shown: Shown, which: str, member: Member | None) -> str:
    """The page's "Send me today as a picture": to whoever's signed in, or from a frame to
    her guardians. Says where it went."""
    week, day = shown["week"], shown["day"] if which == "day" else None
    to = [member] if member is not None else services.store.guardians(week.child.id)
    for one in to:
        await send_picture(services, one, week, day)
    return "Sent to you." if member is not None else f"Sent to {and_list([m.called for m in to])}."


@tool(
    "baby_picture",
    "Sends them a picture of the baby's day (when she slept, fed and was changed) or of her "
    "week with its averages. which day: 'how's her day been?', 'how was Allie's day "
    "yesterday?'. which week: 'how's her week been?', 'make me one for the pediatrician', "
    "'something to show her doctor'. day: today or yesterday, for a day. child: her name, or "
    "'' with one baby. It's sent with a line or two of words under it: don't say it again. "
    "One plain question with a number for its answer is child_days.",
    {
        "child": {"type": "string"},
        "which": {"type": "string", "enum": ["day", "week"]},
        "day": {"type": "string", "enum": ["today", "yesterday"]},
    },
)
async def baby_picture(ctx: ToolContext, args: dict[str, Any]) -> str:
    stats = ctx.services.get(keys.baby_stats)
    baby = which_baby(ctx, stats.logs, str(args.get("child") or ""))
    week = stats.week(baby)
    day = week.days[-2 if args.get("day") == "yesterday" else -1]
    pictured = await send_picture(
        ctx.services, ctx.member, week, None if args.get("which") == "week" else day
    )
    ctx.cards.append("baby_picture")  # its words went with it
    return "Sent as a picture, with its words." if pictured else "Sent, in words."
