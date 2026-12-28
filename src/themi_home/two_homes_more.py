"""HH15 (Themi Two Homes Plan, "What's shared"): what a guardian may add to what crosses, each
with a switch of its own, off to begin with. Only what this Themi keeps about the child itself:
a setting that's for every child here crosses only while there's one child.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from themi import clock
from themi.accounts import Child
from themi.core.services import Services
from themi_home import keys
from themi_home.baby import BabyLogs, ChildLog, clock_words, what_words
from themi_home.little import LittleSettings
from themi_home.two_homes import More

NAMES = "names"  # who gave a dose
DAY = ("feed", "sleep", "wake", "diaper", "bath")


def _lines(logs: BabyLogs, entries: list[ChildLog]) -> list[str]:
    now, zone = clock.now(), logs.tz()
    return [f"{clock_words(e.at, now, zone)}: {what_words(e.kind, e.details)}" for e in entries]


def extras(services: Services) -> list[More]:
    found = [More(NAMES, "Who gave a dose, by name")]
    logs = services.maybe(keys.baby_logs)
    if logs is not None:

        def growth(child: Child) -> list[str]:
            entries = logs.newest(child.id, "growth", 5)
            days = [e.at.astimezone(logs.tz()).date().isoformat() for e in entries]
            words = [what_words("growth", e.details) for e in entries]
            return [f"{day}: {said}" for day, said in zip(days, words, strict=True)]

        def day(child: Child) -> list[str]:
            local = clock.now().astimezone(logs.tz())
            start = datetime.combine(local.date(), time(), logs.tz())
            entries = logs.between(child.id, start, clock.now() + timedelta(seconds=1))
            return _lines(logs, [e for e in entries if e.kind in DAY])

        found += [
            More("growth", "Growth", growth),
            More("day", "Today's feeds, sleep and diapers", day),
        ]
    if services.maybe(keys.daycare) is not None or services.maybe(keys.school_jobs) is not None:

        def bag(child: Child) -> list[str]:
            lines: list[str] = []
            children = services.get(keys.children)
            if children.in_stage(child.id, "little") and len(children.children()) == 1:
                lines += services.store.household(LittleSettings).daycare_bag
            school = services.maybe(keys.school_jobs)
            if school is not None and school.email is not None and logs is not None:
                today = clock.now().astimezone(logs.tz()).date()
                for ahead in range(7):
                    on = today + timedelta(days=ahead)
                    lines += [f"{on:%A}: {i.item}" for i in school.email.bag(child.id, on)]
            return lines

        found.append(More("bag", "The bag list", bag))
    kept = services.maybe(keys.milestones)
    if kept is not None:

        def milestones(child: Child) -> list[str]:
            seen = [e for e in kept.entries(None, child.id) if e.mark == "seen"]
            return [f"{e.seen_on.isoformat()}: {e.words}" for e in seen[-20:]]

        found.append(More("milestones", "Milestones and firsts", milestones))
    return found
