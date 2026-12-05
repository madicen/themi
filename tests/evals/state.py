"""F80h: what the household looks like after a case, checked from the stores, not the tool
calls (a model may get there by any tools). `snapshot` reads the scenario; `state_problems`
is pure, so it's unit-tested without a model.

A case's `state`:

- `events`: [{"title": words, "start": "HH:MM", "end": "HH:MM", "day": "today"|"tomorrow"|
  "YYYY-MM-DD"}]: an event Themi made (on any calendar) whose title has all the words, timed
  (never all day), with those times if given.
- `no_event`: [words]: no event Themi made has them.
- `order`: [[a, b], ...]: event a ends no later than event b starts.
- `tasks`: [{"title": words, "whose": name, "due": day, "or_reminder": true}]: an open task
  with those words. With `or_reminder`, a reminder with the words (on that day) does too.
- `no_task`: [words].
- `lists`: [{"list": name words, "has": [words], "lacks": [words]}]: open items.
- `groceries`: {"has": [words], "lacks": [words]}.
- `no_duplicates`: true: no two open tasks, or open items on one list, with the same words.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from themi.core import keys
from themi.standard.lists import name_key

if TYPE_CHECKING:
    from tests.scenarios.harness import Scenario


@dataclass(frozen=True)
class Event:
    title: str
    starts: datetime  # local
    ends: datetime
    all_day: bool


@dataclass(frozen=True)
class OpenTask:
    title: str
    whose: str  # a name, or "either"
    due: date | None


@dataclass
class Snapshot:
    today: date
    events: list[Event] = field(default_factory=list)  # Themi made them
    calendar: list[Event] = field(default_factory=list)  # already there (for `order`)
    tasks: list[OpenTask] = field(default_factory=list)
    lists: dict[str, list[str]] = field(default_factory=dict)  # list name → open items
    groceries: list[str] = field(default_factory=list)
    reminders: list[tuple[str, date]] = field(default_factory=list)  # text, local day


def _has(words: str, text: str) -> bool:
    said = set(name_key(text).split())
    return all(w in said for w in name_key(words).split())


def _day(value: str, today: date) -> date:
    if value == "today":
        return today
    if value == "tomorrow":
        return today + timedelta(days=1)
    return date.fromisoformat(value)


def state_problems(spec: dict[str, Any], snap: Snapshot) -> list[str]:
    """Each part of the case's state that isn't so, said plainly."""
    problems: list[str] = []
    for want in spec.get("events", []):
        problems += _event_problems(want, snap)
    for words in spec.get("no_event", []):
        if any(_has(words, e.title) for e in snap.events):
            problems.append(f"state: an event with '{words}' shouldn't be there")
    for a, b in spec.get("order", []):
        every = snap.events + snap.calendar
        first = next((e for e in every if _has(a, e.title)), None)
        then = next((e for e in every if _has(b, e.title)), None)
        if first is None or then is None:
            problems.append(f"state: can't order '{a}' before '{b}': one is missing")
        elif first.ends > then.starts:
            problems.append(
                f"state: '{first.title}' ends {first.ends:%H:%M}, after '{then.title}' starts "
                f"{then.starts:%H:%M}"
            )
    for want in spec.get("tasks", []):
        found = [t for t in snap.tasks if _has(want["title"], t.title)]
        if not found and want.get("or_reminder") and _reminded(want, snap):
            continue
        if not found:
            problems.append(f"state: no open task with '{want['title']}'")
            continue
        if "whose" in want and not any(t.whose == want["whose"] for t in found):
            problems.append(f"state: '{want['title']}' isn't {want['whose']}'s")
        if "due" in want:
            due = _day(want["due"], snap.today)
            if not any(t.due == due for t in found):
                problems.append(f"state: '{want['title']}' isn't due {due}")
    for words in spec.get("no_task", []):
        if any(_has(words, t.title) for t in snap.tasks):
            problems.append(f"state: a task with '{words}' shouldn't be there")
    for want in spec.get("lists", []):
        name = next((n for n in snap.lists if _has(want["list"], n)), None)
        if name is None:
            if want.get("has"):  # only "lacks": no list at all is fine
                problems.append(f"state: no list '{want['list']}'")
            continue
        problems += _items(name, snap.lists[name], want)
    if "groceries" in spec:
        problems += _items("the groceries", snap.groceries, spec["groceries"])
    if spec.get("no_duplicates"):
        problems += _duplicates(snap)
    return problems


PARTS = ("events", "no_event", "order", "tasks", "no_task", "lists", "groceries", "no_duplicates")


def state_parts(spec: dict[str, Any], snap: Snapshot) -> str:
    """Each part of the state, passed or failed: "events ok, order ✗, no_duplicates ok"."""
    return ", ".join(
        f"{part} {'✗' if state_problems({part: spec[part]}, snap) else 'ok'}"
        for part in PARTS
        if part in spec
    )


def _reminded(want: dict[str, Any], snap: Snapshot) -> bool:
    due = _day(want["due"], snap.today) if "due" in want else None
    return any(_has(want["title"], text) and due in (None, day) for text, day in snap.reminders)


def _event_problems(want: dict[str, Any], snap: Snapshot) -> list[str]:
    found = [e for e in snap.events if _has(want["title"], e.title)]
    if not found:
        return [f"state: no event with '{want['title']}'"]
    if "day" in want:
        day = _day(want["day"], snap.today)
        found = [e for e in found if e.starts.date() == day] or found
    event = found[0]
    if event.all_day:
        return [f"state: '{event.title}' is all day"]
    problems = []
    for edge, when in (("start", event.starts), ("end", event.ends)):
        if edge in want and f"{when:%H:%M}" != want[edge]:
            problems.append(f"state: '{event.title}' {edge}s {when:%H:%M}, not {want[edge]}")
    return problems


def _items(where: str, items: list[str], want: dict[str, Any]) -> list[str]:
    problems = []
    for words in want.get("has", []):
        if not any(_has(words, i) for i in items):
            problems.append(f"state: '{words}' isn't on {where} (on it: {', '.join(items)})")
    for words in want.get("lacks", []):
        if any(_has(words, i) for i in items):
            problems.append(f"state: '{words}' shouldn't be on {where}")
    return problems


def _duplicates(snap: Snapshot) -> list[str]:
    problems = []
    seen: set[str] = set()
    for task in snap.tasks:
        key = name_key(task.title)
        if key in seen:
            problems.append(f"state: two open tasks '{task.title}'")
        seen.add(key)
    seen = set()
    for event in snap.events:
        key = name_key(event.title)
        if key in seen:
            problems.append(f"state: two events '{event.title}'")
        seen.add(key)
    for name, items in snap.lists.items():
        keys_ = [name_key(i) for i in items]
        for key in {k for k in keys_ if keys_.count(k) > 1}:
            problems.append(f"state: '{key}' twice on {name}")
    return problems


def snapshot(scenario: Scenario) -> Snapshot:
    """The household as the stores have it now (the scenario's family zone)."""
    services = scenario.app.services
    family = services.store.get_family()
    tz = ZoneInfo(family.timezone if family else "UTC")
    snap = Snapshot(scenario.today())
    for row in scenario.app.db.query(
        "SELECT title, starts_at, ends_at, all_day FROM themi_events WHERE deleted_at IS NULL"
    ):
        snap.events.append(
            Event(
                str(row["title"]),
                datetime.fromisoformat(row["starts_at"]).astimezone(tz),
                datetime.fromisoformat(row["ends_at"]).astimezone(tz),
                bool(row["all_day"]),
            )
        )
    snap.events.sort(key=lambda e: e.starts)
    reader = services.maybe(keys.calendars)
    if reader is not None:
        start = datetime.combine(snap.today, datetime.min.time(), tz)
        for owner in reader.visible_to(scenario.member("Erin")):
            for entry in reader.entries(owner, start, start + timedelta(days=14)):
                snap.calendar.append(
                    Event(
                        entry.title,
                        entry.starts_at.astimezone(tz),
                        entry.ends_at.astimezone(tz),
                        entry.all_day,
                    )
                )
    board = services.maybe(keys.taskboard)
    names = {m.id: m.name for m in services.store.list_members()}
    if board is not None:
        seen: set[int] = set()
        for member_id in names:
            for task in board.open_for(services.store.get_member(member_id)):
                if task.id in seen:
                    continue
                seen.add(task.id)
                whose = "either" if task.either or task.assignee is None else names[task.assignee]
                snap.tasks.append(OpenTask(task.title, whose, task.due_on))
    lists = services.maybe(keys.lists)
    if lists is not None:
        erin = scenario.member("Erin")
        for nl in lists.visible(erin):
            snap.lists[nl.name] = [i.name for i in nl.open_items]
    for row in scenario.app.db.query("SELECT text, send_after FROM outbox WHERE kind = 'reminder'"):
        day = datetime.fromisoformat(row["send_after"]).astimezone(tz).date()
        snap.reminders.append((str(row["text"]), day))
    groceries = services.maybe(keys.groceries)
    if groceries is not None:
        snap.groceries = [g.name for g in groceries.needed()]
    return snap
