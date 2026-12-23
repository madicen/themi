"""WS2: Home, as the mock draws it. A greeting with the date and one line on the day, what
needs you on the left (questions answered on their card, the list with round ticks), what's
happening on the right (today in each calendar's colour, around the house, groceries).

Words only: nothing here is an energy score, or ranked by one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Member
from themi.core import keys
from themi.modules.groups import group_of

if TYPE_CHECKING:
    from themi.autonomy.engine import Action
    from themi.modules.base import Module


@dataclass(frozen=True)
class TodayRow:
    at: str  # "9:00", "All day"
    title: str
    tone: str  # the tone class ("p1", "family")
    sub: str = ""  # "Smile Dental · leave 1:20"
    house: bool = False


def greeting(member: Member, now: datetime) -> str:
    """ "Morning, Erin": by the time of day where they are."""
    part = "Morning" if now.hour < 12 else "Afternoon" if now.hour < 17 else "Evening"
    return f"{part}, {member.name}"


def day_words(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B}"


def day_line(services: Any, member: Member, asks: int, on_list: int) -> str:
    """ "2 things want a yes · 5 on your list today · rain likely from about 2 pm" """
    bits = []
    if asks:
        bits.append(f"{asks} thing{'' if asks == 1 else 's'} want{'s' if asks == 1 else ''} a yes")
    if on_list:
        bits.append(f"{on_list} on your list today")
    weather = services.maybe(keys.weather)
    line = weather.line(clock.now()) if weather is not None else None
    if line:
        first = line.split(",")[0].strip().rstrip(".")
        bits.append(first[:1].lower() + first[1:])
    return " · ".join(bits) if bits else "Nothing needs you right now."


def action_tile(modules: list[Module], category: str) -> tuple[str, str]:
    """The icon and tint of the module an action asks under (its module's group's colour);
    Themi's own for the core's."""
    from themi.modules import icons
    from themi.modules.groups import OWN_TINT

    for module in modules:
        if category in type(module).actions:
            group = group_of(type(module))
            return type(module).icon or group.icon, group.tint
    return icons.TIERS, OWN_TINT


def action_tiles(modules: list[Module], actions: list[Action]) -> dict[int, tuple[str, str]]:
    return {a.id: action_tile(modules, a.category) for a in actions}


def today_rows(services: Any, member: Member) -> tuple[list[TodayRow], list[tuple[str, str]]]:
    """Today's events as Home lists them, each in its calendar's colour, and the key (name,
    tone) of the calendars on it. The same events as the morning picture (DC14)."""
    drawings = services.maybe(keys.drawings)
    if drawings is None:
        return [], []
    from themi.standard.day_card import FAMILY, clock_words, span_words

    card = drawings.day_card
    day = card.today(member)
    events = card.events(member, day, card.start(member, day), scope="mine")
    leaves = {e.end: e.start for e in events if e.kind == "travel"}
    rows: list[TodayRow] = []
    key: dict[str, str] = {}
    for e in events:
        if e.kind == "travel":
            continue
        tone = "held" if e.kind == "held" else e.tone or "p2"
        bits = [e.place] if e.place else []
        if e.kind == "held":
            bits.append("time for it")
        if (leave := leaves.get(e.start)) is not None:
            bits.append(f"leave {clock_words(leave)}")
        when = "All day" if e.all_day else span_words(e.start, e.end)
        rows.append(TodayRow(when, e.title, tone, " · ".join(bits), e.whose == FAMILY))
        if e.whose and e.kind != "held":
            key.setdefault(e.whose, e.tone)
    return rows, list(key.items()) if len(key) > 1 else []


def today_weather(services: Any, member: Member) -> dict[str, str] | None:
    """ "58°, low 46°" and the day's line, for Today's card."""
    weather = services.maybe(keys.weather)
    forecast = weather.latest() if weather is not None else None
    if weather is None or forecast is None:
        return None
    from themi.standard.day_card import degrees

    family = services.store.get_family()
    tz = ZoneInfo(family.timezone if family else "UTC")
    now = clock.now().astimezone(tz)
    today = forecast.day(now.date())
    if today is None or today.high is None or today.low is None:
        return None
    units = weather.settings.units
    temps = f"{degrees(today.high, units)}, low {degrees(today.low, units)}"
    return {"temps": temps, "line": weather.line(now) or ""}


def home_values(services: Any, modules: list[Module], member: Member, actions: list[Any],
                waiting: list[Any]) -> dict[str, Any]:  # fmt: skip
    """What Home adds to the dashboard's values."""
    family = services.store.get_family()
    tz = ZoneInfo(family.timezone if family else "UTC")
    now = clock.now().astimezone(tz)
    board = services.maybe(keys.taskboard)
    on_list = 0
    if board is not None:
        today = board.today(member)
        on_list = sum(1 for t in board.open_for(member) if t.due_on and t.due_on <= today)
    asks = len([a for a in actions if a.status in ("pending", "snoozed", "failed")])
    rows, key = today_rows(services, member)
    return {
        "greeting": greeting(member, now),
        "day": day_words(now.date()),
        "day_line": day_line(services, member, asks + len(waiting), on_list),
        "action_tiles": action_tiles(modules, actions),
        "today_rows": rows,
        "today_key": key,
        "today_weather": today_weather(services, member),
        "quick_box": services.maybe(keys.taskboard) is not None,
        "chat_on": any(type(m).name == "web_chat" for m in modules),
    }
