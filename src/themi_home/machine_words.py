"""When something was, and how long is left, as a person would say it, for the appliances'
status lines."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import AccountStore
from themi.standard.tasks import clock_words


def _zone(store: AccountStore) -> ZoneInfo:
    family = store.get_family()
    return ZoneInfo(family.timezone if family else "UTC")


def time_words(store: AccountStore, moment: datetime) -> str:
    return clock_words(moment.astimezone(_zone(store)))


def day_words(store: AccountStore, moment: datetime) -> str:
    """ "" today, " yesterday", or " on Monday 2 November"."""
    zone = _zone(store)
    day, today = moment.astimezone(zone).date(), clock.now().astimezone(zone).date()
    if day == today:
        return " today"
    if day == today - timedelta(days=1):
        return " yesterday"
    return f" on {day.strftime('%A')} {day.day} {day.strftime('%B')}"


def minutes_words(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours, rest = divmod(minutes, 60)
    return f"{hours} hour{'s' if hours != 1 else ''}" + (f" {rest} minutes" if rest else "")
