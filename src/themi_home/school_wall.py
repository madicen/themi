"""KS2: a School age child's column on the wall, and KS5: the reminders she asked for (AR7:
brought by the School module).

Her chosen jobs, her routine and today's school things, beside the parents' columns: for each
School age child with the `wall_column` grant. No count of what she's done: no totals at this
stage."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from zoneinfo import ZoneInfo

from themi.accounts import Child, Member
from themi.localtime import to_utc_iso
from themi.modules.wall import WallPart
from themi_home import keys
from themi_home.school import SchoolJobs
from themi_home.wall_alerts import RANK_LEAVE, Button, WallAlert, short_time
from themi_home.wall_view import (
    WallColumn,
    WallEvent,
    WallItem,
    WallSection,
    WallView,
    clock_words,
)

TONES = ("p0", "p1", "p2", "p3", "p4", "p5", "p6")


def wall_part(school: SchoolJobs) -> WallPart:
    hers = HerWall(school)
    return WallPart("school", columns=hers.columns, tapped=hers.tapped, alerts=hers.reminders)


def capital(words: str) -> str:
    return words[:1].upper() + words[1:]


class HerWall:
    def __init__(self, school: SchoolJobs) -> None:
        self.school = school
        self.services = school.services

    def tones(self, view: WallView) -> list[tuple[Child, str]]:
        """Each with a column, and its colour: the ones after the parents'."""
        after = len(view.people())
        return [
            (child, TONES[(after + n) % len(TONES)])
            for n, child in enumerate(self.school.wall_children())
        ]

    def columns(self, view: WallView) -> list[WallColumn]:
        kids = self.tones(view)
        if not kids:
            return []
        events = [e for e in view.events(view.household_day()) if not e.private]
        return [
            WallColumn(
                key=f"c{child.id}",
                name=child.called,
                initial=child.called[:1].upper(),
                tone=tone,
                summary="",
                sections=tuple(self.sections(view, child, events)),
                member_id=child.id,
                child=True,
            )
            for child, tone in kids
        ]

    def tapped(self, child_id: int, key: str) -> Member | None:
        """Her tick closes the round as her, with the `tick` grant."""
        trips = self.school.trips
        if key.startswith("trip-") and trips is not None:
            trip = trips.get(int(key.removeprefix("trip-") or 0))
            if trip is not None and trip.child_id == child_id:
                trips.here(trip.id)  # KT5: her "I'm here", nothing more
            return None
        return self.services.store.get_member(child_id) if self.school.may_tick(child_id) else None

    def reminders(self, view: WallView) -> list[WallAlert]:
        """KS5: a reminder a child asked for, due now, as a card in her column's colour."""
        if self.school.reminders is None:
            return []
        kids = {child.id: (child.called, tone) for child, tone in self.tones(view)}
        cards = []
        for r in self.school.reminders.showing():
            name, tone = kids.get(r.child_id, ("", "p0"))
            cards.append(her_reminder_alert(r.id, name, r.words, r.due_at, tone, view.tz()))
        return cards

    # ----- her column, a section at a time ------------------------------------------------

    def sections(
        self, view: WallView, child: Child, events: list[WallEvent]
    ) -> Iterator[WallSection]:
        if not self.school.children.with_us(child.id):  # HH19: what she does here waits
            yield from self._today(child, events)
            yield from self._projects(child)
            yield from self._lists(child)
            return
        yield from self._on_her_own(view, child)
        yield from self._today(child, events)
        yield self._jobs(view, child)
        yield from self._reminders(view, child)
        yield from self._projects(child)
        yield from self._jar(child)
        yield from self._lists(child)
        yield from self._bag(view, child)
        yield from self._routines(view, child)

    def _on_her_own(self, view: WallView, child: Child) -> Iterator[WallSection]:
        """KT5: her "I'm here", never where she's going."""
        trips = self.school.trips.open_for(child.id) if self.school.trips is not None else ()
        if trips:
            yield WallSection(
                "On my own",
                tuple(
                    WallItem(
                        f"trip-{t.id}",
                        "I'm here",
                        sub=f"by {clock_words(t.arrive_by.astimezone(view.tz()))}",
                    )
                    for t in trips
                ),
            )

    def _today(self, child: Child, events: list[WallEvent]) -> Iterator[WallSection]:
        hers = [e for e in events if self.school.is_hers(child, e.title, e.place)]
        if hers:
            yield WallSection(
                "Today",
                tuple(
                    WallItem(
                        f"her-event-{e.event_id or i}",
                        e.title,
                        sub="" if e.all_day else clock_words(e.start),
                        tappable=False,
                    )
                    for i, e in enumerate(hers)
                ),
            )

    def _jobs(self, view: WallView, child: Child) -> WallSection:
        today, start = view.household_day(), to_utc_iso(view.since(None))
        board = self.services.maybe(keys.taskboard)
        ticks = self.school.may_tick(child.id)
        picked = self.school.talk.picks(child.id) if self.school.talk is not None else []  # KS3
        items = []
        for task_id in [j.task_id for j in self.school.jobs(child.id)] + picked:
            task = board.get(task_id) if board is not None else None
            if task is None or task.status != "open":
                continue
            done = self.school.done_since(task.id, start)
            if done or (task.due_on is not None and task.due_on <= today):
                items.append(
                    WallItem(
                        f"task-{task.id}",
                        task.title,
                        done=done,
                        tappable=ticks and not done,
                        emoji=view.emoji_of(task),
                    )
                )
        return WallSection("My jobs", tuple(items), empty="Nothing due today")

    def _reminders(self, view: WallView, child: Child) -> Iterator[WallSection]:
        """KS5: hers, asked for, in her words."""
        mine = self.school.reminders.today(child.id) if self.school.reminders is not None else ()
        if mine:
            yield WallSection(
                "Reminders",
                tuple(
                    WallItem(
                        f"her-reminder-{r.id}",
                        capital(r.words),
                        sub=clock_words(r.due_at.astimezone(view.tz())),
                        tappable=False,
                    )
                    for r in mine
                ),
            )

    def _projects(self, child: Child) -> Iterator[WallSection]:
        """KT6: each project's next step, the family's."""
        if self.school.projects is None:
            return
        found = [(p.title, p.next_step) for p in self.school.projects.projects(child.id)]
        steps = tuple(
            WallItem(
                f"her-step-{step.id}",
                step.text,
                sub=f"{title} · by {step.due_on:%a}",
                tappable=False,
            )
            for title, step in found
            if step is not None
        )
        if steps:
            yield WallSection("Projects", steps)

    def _jar(self, child: Child) -> Iterator[WallSection]:
        """KT8: only when she's made her jar the family's."""
        jar = self.school.money.jar(child.id) if self.school.money is not None else None
        if jar is not None and jar.goal:
            from themi_home.tween_money import money  # there only with the Tween module

            saved = f"{money(jar.saved_cents)} of {money(jar.goal_cents)}"
            item = WallItem(f"her-jar-{child.id}", capital(jar.goal), sub=saved, tappable=False)
            yield WallSection("My jar", (item,))

    def _lists(self, child: Child) -> Iterator[WallSection]:
        """KT2: her lists, the family's only on the wall."""
        for found in self.school.lists.lists(child.id) if self.school.lists is not None else ():
            yield WallSection(
                capital(found.name),
                tuple(
                    WallItem(f"her-list-{found.id}-{n}", text, tappable=False)
                    for n, text in enumerate(found.items)
                ),
                empty="Nothing on it yet",
            )

    def _bag(self, view: WallView, child: Child) -> Iterator[WallSection]:
        """KS6: what she brings today, from school email."""
        if self.school.email is None:
            return
        bag = self.school.email.bag(child.id, view.household_day())
        if bag:
            yield WallSection(
                "In my bag",
                tuple(WallItem(f"her-bag-{b.id}", capital(b.item), tappable=False) for b in bag),
            )

    def _routines(self, view: WallView, child: Child) -> Iterator[WallSection]:
        pictures = self.services.maybe(keys.little_routines)
        routines = self.services.maybe(keys.routines)
        if pictures is None or routines is None:
            return
        today, ticks = view.household_day(), self.school.may_tick(child.id)
        for routine in pictures.routines_with(child.id):
            steps = tuple(
                WallItem(
                    f"step-{i.id}-{today.isoformat()}",
                    i.title,
                    done=routines.ticked(i, today),
                    tappable=ticks,
                    emoji=view.step_emoji(i.title),
                )
                for i in routines.today_items(routine, today)
            )
            if steps:
                yield WallSection(routine.name, steps)


def her_reminder_alert(
    reminder_id: int, name: str, words: str, due: datetime, tone: str, tz: ZoneInfo
) -> WallAlert:
    """KS5: a reminder a School age child asked for herself, in her words, until Got it."""
    said = capital(words)
    return WallAlert(
        key=f"her-reminder-{reminder_id}",
        kind="reminder",
        state="now",
        label=f"For {name}",
        title="",
        numerals=said,
        sub=f"{name} asked for this, for {short_time(due.astimezone(tz))}",
        detail="",
        ends_at=due,
        rank=RANK_LEAVE,
        tone=tone,
        sound="got-it",
        sound_key=f"her-reminder-{reminder_id}",
        buttons=(Button("got_it", "Got it", main=True),),
    )
