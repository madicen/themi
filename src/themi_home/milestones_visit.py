"""KG3: before the visit. Two weeks before a well-child visit (KB6's, from the calendar), the
checklist for her age at that visit is ready on the website: the CDC's items by section,
each with its mark or "not marked", and the visit's questions beside it. "Export for the
visit" is the same page as a one-page PDF.

Gentle asks (outbox kind `child.milestone_ask`, priority low, on by default with a switch on
the module page): only in that two-week window, at most one a week, about an item not
marked yet, with Yes, Not yet and Skip. One Skip ends them until the next visit. "Not yet"
offers "Add to the visit's questions" (KB6's list). A "not yet" never comes back as a
reminder; there's no count of what's seen and no colour for "not yet"."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Child, Member
from themi.channels.events import Button, InboundEvent
from themi.channels.outbox import Priority
from themi.drawing.pdf import Document
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.milestones import Entry, Milestones, MilestonesSettings
from themi_home.milestones_checklists import Item, checklists

KIND = "child.milestone_ask"
BUTTON = "milestone_ask"
WINDOW = timedelta(days=14)
EVERY = timedelta(days=7)
MARK_WORDS = {"not_yet": "not yet", "not_sure": "not sure"}
ANSWER_WORDS = {"seen": "seen", "not_yet": "not yet", "not_sure": "not sure"}


@dataclass(frozen=True)
class Row:
    item: Item
    text: str  # the item, in her pronouns
    mark: str  # "seen", "not_yet", "not_sure" or "" (not marked)
    words: str  # "seen Nov 20", "not yet", "not sure", "not marked"


@dataclass(frozen=True)
class ChecklistPage:
    child: Child
    age: str  # "6 months"
    visit_title: str  # "" when no visit is on the calendar
    visit_day: str  # "Feb 17, 2027"
    sections: tuple[tuple[str, tuple[Row, ...]], ...]
    questions: tuple[str, ...]
    credit: tuple[str, ...]

    @property
    def title(self) -> str:
        return f"{self.child.called} · {visit_age(self.age)} checklist"

    @property
    def subtitle(self) -> str:
        items = "items from the CDC's checklist (2022)"
        return f"Visit {self.visit_day} · {items}" if self.visit_day else items.capitalize()


def visit_age(age: str) -> str:
    """'6 months' -> '6-month', '2 years' -> '2-year', as in "her 6-month visit"."""
    number, unit = age.split()
    return f"{number}-{unit.rstrip('s')}"


def day_words(day: date, today: date | None = None) -> str:
    said = f"{day:%b} {day.day}"
    return said if today is not None and day.year == today.year else f"{said}, {day.year}"


class BeforeVisit:
    def __init__(self, milestones: Milestones) -> None:
        self.milestones = milestones
        self.services = milestones.services
        self.store = milestones.store
        self.db = milestones.db

    def zone(self) -> ZoneInfo:
        return self.milestones.zone()

    # ----- the visit and its checklist ----------------------------------------------

    def visit(self, child: Child, now: datetime | None = None) -> Any:
        """Her next well-child visit (KB6's), or None (no Baby module, nothing planned)."""
        visits = self.services.maybe(keys.baby_visits)
        return visits.next_visit(child, now) if visits is not None else None

    def in_window(self, visit: Any, now: datetime | None = None) -> bool:
        now = now or clock.now()
        return visit is not None and now < visit.starts_at <= now + WINDOW

    def checklist_months(self, child: Child, visit: Any) -> int | None:
        """The checklist for her age on the visit's day (today's, with none planned)."""
        on = visit.starts_at.astimezone(self.zone()).date() if visit else self.milestones.today()
        return checklists().checklist_for(child.age_months(on))

    def marks(self, viewer: Member | None, child_id: int) -> dict[str, Entry]:
        """Each checklist item's latest mark."""
        found: dict[str, Entry] = {}
        for entry in self.milestones.entries(viewer, child_id):
            if entry.item is not None:
                found[entry.item] = entry
        return found

    def page(self, viewer: Member, child: Child) -> ChecklistPage | None:
        visit = self.visit(child)
        months = self.checklist_months(child, visit)
        if months is None:
            return None
        lists = checklists()
        marks = self.marks(viewer, child.id)
        today = self.milestones.today()
        sections = []
        for section in lists.sections:
            rows = []
            for item in lists.for_age(months):
                if item.section != section:
                    continue
                entry = marks.get(item.id)
                if entry is None:
                    rows.append(Row(item, item.said(child), "", "not marked"))
                elif entry.mark == "seen":
                    rows.append(
                        Row(
                            item,
                            item.said(child),
                            "seen",
                            f"seen {day_words(entry.seen_on, today)}",
                        )
                    )
                else:
                    rows.append(Row(item, item.said(child), entry.mark, MARK_WORDS[entry.mark]))
            if rows:
                sections.append((section, tuple(rows)))
        visits = self.services.maybe(keys.baby_visits)
        questions = tuple(visits.questions(child, visit)) if visits is not None else ()
        day = visit.starts_at.astimezone(self.zone()).date() if visit else None
        return ChecklistPage(
            child,
            next(label for m, label in lists.ages if m == months),
            visit.title if visit else "",
            day_words(day) if day else "",
            tuple(sections),
            questions,
            (lists.credit, lists.no_endorsement, lists.free_at),
        )

    def mark(self, actor: Member, child: Child, item_id: str, mark: str) -> Entry:
        """A mark from the page or an ask: the item's own mark changes; a sentence the
        parents wrote stays as it was, beside a new mark."""
        if checklists().item(item_id) is None or mark not in ANSWER_WORDS:
            raise ValueError("not a checklist item or mark")
        latest = self.marks(actor, child.id).get(item_id)
        if latest is not None and not latest.words:
            return self.milestones.change(actor, latest.id, mark=mark)
        return self.milestones.keep(actor, child, "", kind="milestone", item=item_id, mark=mark)

    def add_question(self, actor: Member, child: Child, item_id: str) -> Any:
        """'Blows raspberries: not yet' on KB6's list for the visit."""
        item = checklists().item(item_id)
        visits = self.services.maybe(keys.baby_visits)
        if item is None or visits is None:
            raise ValueError("not a checklist item, or the Baby module isn't on")
        entry = self.marks(actor, child.id).get(item_id)
        said = MARK_WORDS.get(entry.mark, "not sure") if entry else "not sure"
        return visits.ask(actor, child, f"{item.said(child)}: {said}")

    # ----- gentle asks ---------------------------------------------------------------

    def on(self) -> bool:
        return self.store.household(MilestonesSettings).gentle_asks

    def ask_text(self, child: Child, item: Item, visit: Any) -> str:
        day = day_words(visit.starts_at.astimezone(self.zone()).date(), self.milestones.today())
        return (
            f"{child.called}'s {visit_age(item.age)} visit is {day}. "
            f'One from the CDC\'s checklist, if you know: "{item.said(child)}". '
            + child.spoken("Has she started this?")
        )

    def next_item(self, child: Child, visit: Any, visit_at: str) -> Item | None:
        months = self.checklist_months(child, visit)
        if months is None:
            return None
        marked = self.marks(None, child.id)
        asked = {
            r["item"]
            for r in self.db.query(
                "SELECT item FROM milestone_asks WHERE child_id = ? AND visit_at = ?",
                (child.id, visit_at),
            )
        }
        return next(
            (i for i in checklists().for_age(months) if i.id not in marked and i.id not in asked),
            None,
        )

    def _who(self, child: Child) -> Member | None:
        """Her guardians in turn: the one asked least lately."""
        guardians = self.milestones.children.guardians(child.id)
        if not guardians:
            return None
        last: dict[int, str] = {
            r["member_id"]: r["sent"]
            for r in self.db.query(
                "SELECT member_id, MAX(sent_at) AS sent FROM milestone_asks WHERE child_id = ? "
                "GROUP BY member_id",
                (child.id,),
            )
        }
        return min(guardians, key=lambda g: (last.get(g.id, ""), g.id))

    async def asks_due(self) -> None:
        """The periodic job: one ask a week per child, in the two weeks before her visit."""
        if not self.on():
            return
        now = clock.now()
        children = self.milestones.children
        for child in [c for c in children.children() if self.milestones.has_checklists(c)]:
            visit = self.visit(child, now)
            if not self.in_window(visit, now):
                continue
            visit_at = to_utc_iso(visit.starts_at)
            if self.db.one(
                "SELECT 1 FROM milestone_asks WHERE child_id = ? AND visit_at = ? "
                "AND answer = 'skip'",
                (child.id, visit_at),
            ):
                continue
            last = self.db.one(
                "SELECT MAX(sent_at) AS sent FROM milestone_asks WHERE child_id = ?", (child.id,)
            )
            if last and last["sent"] and now - datetime.fromisoformat(last["sent"]) < EVERY:
                continue
            item = self.next_item(child, visit, visit_at)
            adult = self._who(child)
            if item is None or adult is None:
                continue
            ask_id = self.db.execute(
                "INSERT INTO milestone_asks (child_id, item, member_id, visit_at, sent_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (child.id, item.id, adult.id, visit_at, to_utc_iso(now)),
            )
            await self.services.outbox.send(
                adult,
                self.ask_text(child, item, visit),
                priority=Priority.LOW,
                kind=KIND,
                buttons=[
                    Button("Yes", BUTTON, {"ask": ask_id, "answer": "yes"}),
                    Button("Not yet", BUTTON, {"ask": ask_id, "answer": "not_yet"}),
                    Button("Skip", BUTTON, {"ask": ask_id, "answer": "skip"}),
                ],
                deadline=visit.starts_at,
                expires=visit.starts_at,  # AR9a: a pause may hold it past the visit
                dedupe_key=f"milestone-ask:{ask_id}",
            )

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload: dict[str, Any] = event.button.payload
        member, outbox = event.member, self.services.outbox
        row = self.db.one("SELECT * FROM milestone_asks WHERE id = ?", (int(payload["ask"]),))
        if row is None:
            return
        if not self.milestones.children.can_act_for(member.id, row["child_id"]):
            await outbox.send(member, "That button isn't yours to use.", priority=Priority.REPLY)
            return
        child = self.store.get_child(row["child_id"])
        item = checklists().item(row["item"])
        if item is None:
            return
        answer = payload["answer"]
        visit = self.visit(child)
        when = (
            day_words(visit.starts_at.astimezone(self.zone()).date(), self.milestones.today())
            if visit
            else child.spoken("her next visit")
        )

        async def say(text: str, buttons: tuple[Button, ...] = ()) -> None:
            await outbox.send(member, text, priority=Priority.REPLY, kind=KIND, buttons=buttons)

        if answer in ("yes", "not_yet", "skip"):
            self.db.execute(
                "UPDATE milestone_asks SET answer = ?, answered_at = ? WHERE id = ?",
                (answer, to_utc_iso(clock.now()), row["id"]),
            )
        if answer == "yes":
            self.mark(member, child, item.id, "seen")
            await say(child.spoken(f"Noted as seen, on her {visit_age(item.age)} checklist."))
        elif answer == "not_yet":
            self.mark(member, child, item.id, "not_yet")
            await say(
                f"Noted as not yet. Add it to the questions for {when}?",
                (
                    Button("Add to questions", BUTTON, {"ask": row["id"], "answer": "add"}),
                    Button("Leave it", BUTTON, {"ask": row["id"], "answer": "leave"}),
                ),
            )
        elif answer == "skip":
            await say(child.spoken("Okay. No more of these before her visit."))
        elif answer == "add":
            self.add_question(member, child, item.id)
            await say(f"Added to the questions for {when}.")
        elif answer == "leave":
            await say("Left as it is.")

    # ----- the export ----------------------------------------------------------------

    def pdf(self, page: ChecklistPage) -> bytes:
        """One page for the pediatrician: the checklist, its marks, the questions, and the
        CDC's credit."""
        doc = Document()
        doc.text(page.title, size=15, bold=True)
        doc.text(page.subtitle, size=9.5, grey=True)
        for section, rows in page.sections:
            doc.gap(6)
            doc.text(section.upper(), size=8.5, bold=True, grey=True)
            for row in rows:
                doc.text(row.text, size=9.5, right=row.words)
        if page.questions:
            doc.gap(10)
            doc.text(
                f"Questions for {page.visit_day}" if page.visit_day else "Questions",
                size=11,
                bold=True,
            )
            for question in page.questions:
                doc.text(f"- {question}", size=9.5)
        doc.gap(10)
        for line in page.credit:
            doc.text(line, size=8, grey=True)
        return doc.bytes()
