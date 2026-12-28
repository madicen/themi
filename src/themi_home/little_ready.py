"""KL5 (Little Plan): leave times with her. Getting a small child out the door takes time
(shoes, the car seat, the bag), so a leave time for an event she's going to says when to
start: "leave around 8:20 am (8:10 am to start shoes)", and the heads-up to get ready comes
that much earlier. The wall's leaving card counts down from then too.

She's going when the event names her (her name or what she's called, in its title, place or
notes), or when its title has one of "her events" (daycare, swim) from the module page. Her
minutes are a parent's setting, or by her age until they set one.
"""

from __future__ import annotations

from themi import clock
from themi.accounts import Child
from themi.core.calendar_view import Entry
from themi.core.services import Services
from themi_home import keys
from themi_home.little import STAGE, LittleSettings

WORDS = "to start shoes"


def minutes_by_age(months: int) -> int:
    """A guide: about 10 minutes under three, 8 at three, 5 at four."""
    if months < 36:
        return 10
    return 8 if months < 48 else 5


def _words(text: str) -> set[str]:
    return set("".join(c if c.isalnum() else " " for c in text.casefold()).split())


class LeaveWithHer:
    """KL5: the travel module's `child_ready` hook."""

    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store

    def going(self, child: Child, entry: Entry) -> bool:
        said = _words(f"{entry.title} {entry.location} {entry.notes}")
        if {child.name.casefold(), child.called.casefold()} & said:
            return True
        theirs = self.store.household(LittleSettings).her_events
        return any(_words(e) and _words(e) <= _words(entry.title) for e in theirs)

    def minutes(self, child: Child) -> int:
        set_by_them = self.store.household(LittleSettings).ready_minutes
        if set_by_them:
            return set_by_them
        return minutes_by_age(child.age_months(clock.now().date()))

    def __call__(self, entry: Entry) -> tuple[int, str]:
        little = self.services.get(keys.children).in_stage_now(STAGE)
        with_us = self.services.get(keys.children).with_us  # HH19
        found = [
            self.minutes(c)
            for c in little
            if self.going(c, entry) and with_us(c.id, entry.starts_at)
        ]
        return (max(found), WORDS) if found else (0, "")
