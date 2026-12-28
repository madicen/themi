"""KG1: her milestones and firsts, one private, dated record for the parents and the
pediatrician (the Themi Children: Milestones Plan). Never a score: seen, not yet and not
sure are the only marks; no counts, no due dates, no comparisons.

The module runs beside the Baby, Little and School age stages (not a stage itself), for each
child whose stage is one of them; past the Little stage the record is firsts only (KG5).
"She rolled over!" is kept as a first in the parents' words (KG2
matches it to the CDC's checklist when one fits). The words and the matched item are
encrypted, shown only to her guardians, and never logged."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from pydantic import Field

from themi import clock
from themi.accounts import Child, Member
from themi.accounts.household import HouseholdSettings
from themi.channels.kinds import COMPANY, MessageKind
from themi.core.services import Services
from themi.core.tools import ToolAsks, ToolContext, ToolFailed, ToolGroup, tool
from themi.localtime import to_utc_iso
from themi.migration import ownership as own
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi_home import keys
from themi_home.children import Children
from themi_home.groups import CHILDREN

STAGES = ("baby", "little", "school")  # KG5: past 5, firsts only (the School age plan's KS10)
CHECKLIST_STAGES = ("baby", "little")  # the CDC's checklists run 2 months to 5 years
MARKS = ("seen", "not_yet", "not_sure")
UNCHANGED: Any = object()  # `Milestones.change`: leave the item as it is


@dataclass(frozen=True)
class Entry:
    id: int
    child_id: int
    kind: str  # "milestone" or "first"
    words: str  # the parents' own, as written
    item: str | None  # the checklist item's id, when matched (KG2)
    mark: str
    seen_on: date
    seen_by: int | None
    by_name: str
    photo: str | None
    lost: bool = False  # KG2: "she stopped doing it", a skill she had before


class MilestonesSettings(HouseholdSettings):
    """KG3: the gentle asks before a visit, on unless a parent turns them off."""

    module: ClassVar[str] = "children_milestones"
    row_order: ClassVar[int] = 30
    gentle_asks: bool = Field(
        default=True,
        title="Gentle asks before a checkup",
        description="In the two weeks before a well-child visit, at most one question a week "
        "about her checklist, with Yes, Not yet and Skip.",
    )


class Milestones:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.store = services.store
        self.db = services.store.db

    @property
    def children(self) -> Children:
        return self.services.get(keys.children)

    def zone(self) -> ZoneInfo:
        family = self.store.get_family()
        return ZoneInfo(family.timezone if family else "UTC")

    def today(self) -> date:
        return clock.now().astimezone(self.zone()).date()

    def kept_for(self, member: Member) -> list[Child]:
        """Her children whose record this module keeps (Baby, Little, School age), theirs to see."""
        return [
            c
            for c in self.children.children_of(member.id)
            if any(self.children.in_stage(c.id, s) for s in STAGES)
        ]

    def children_kept(self, child: Child) -> bool:
        return any(self.children.in_stage(child.id, s) for s in STAGES)

    def has_checklists(self, child: Child) -> bool:
        """KG5: the CDC's checklists end at 5: a School age child's record is firsts only."""
        return any(self.children.in_stage(child.id, s) for s in CHECKLIST_STAGES)

    def require_parent(self, member: Member, child_id: int) -> None:
        if not self.children.can_act_for(member.id, child_id):
            raise PermissionError("only a child's guardians see or keep milestones")

    # ----- keeping ----------------------------------------------------------------------

    def keep(
        self,
        actor: Member,
        child: Child,
        words: str,
        *,
        kind: str = "first",
        item: str | None = None,
        mark: str = "seen",
        seen_on: date | None = None,
        lost: bool = False,
    ) -> Entry:
        self.require_parent(actor, child.id)
        words = " ".join(words.split())
        if not words and item is None:
            raise ValueError(child.spoken("What did she do?"))
        if kind not in ("milestone", "first") or mark not in MARKS:
            raise ValueError("not a milestone kind or mark")
        seen_on = seen_on or self.today()
        if seen_on > self.today():
            raise ValueError("That day hasn't come yet.")
        now = to_utc_iso(clock.now())
        entry_id = self.db.execute(
            "INSERT INTO milestones (child_id, kind, details, mark, seen_on, seen_by, by_name, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (child.id, kind, self._seal(words, item, lost), mark, seen_on.isoformat(), actor.id,
             actor.called, now, now),
        )  # fmt: skip
        return self.get(entry_id)

    def _seal(self, words: str, item: str | None, lost: bool = False) -> bytes:
        sealed: dict[str, Any] = {"words": words, "item": item}
        if lost:
            sealed["lost"] = True
        return self.store.cipher.encrypt(json.dumps(sealed))

    def change(
        self,
        actor: Member,
        entry_id: int,
        *,
        kind: str | None = None,
        item: str | None = UNCHANGED,
        mark: str | None = None,
        photo: str | None = None,
    ) -> Entry:
        entry = self.get(entry_id)
        self.require_parent(actor, entry.child_id)
        new_item = entry.item if item is UNCHANGED else item
        self.db.execute(
            "UPDATE milestones SET kind = ?, details = ?, mark = ?, photo = ?, updated_at = ? "
            "WHERE id = ?",
            (
                kind or entry.kind,
                self._seal(entry.words, new_item, entry.lost),
                mark or entry.mark,
                photo if photo is not None else entry.photo,
                to_utc_iso(clock.now()),
                entry_id,
            ),
        )
        return self.get(entry_id)

    def forget(self, actor: Member, entry_id: int) -> None:
        entry = self.get(entry_id)
        self.require_parent(actor, entry.child_id)
        self.db.execute("DELETE FROM milestones WHERE id = ?", (entry_id,))

    # ----- reading ----------------------------------------------------------------------

    def _from_row(self, row: dict[str, Any]) -> Entry:
        sealed = json.loads(self.store.cipher.decrypt(row["details"]).reveal())
        return Entry(
            row["id"],
            row["child_id"],
            row["kind"],
            sealed.get("words", ""),
            sealed.get("item"),
            row["mark"],
            date.fromisoformat(row["seen_on"]),
            row["seen_by"],
            row["by_name"],
            row["photo"],
            bool(sealed.get("lost")),
        )

    def get(self, entry_id: int) -> Entry:
        row = self.db.one("SELECT * FROM milestones WHERE id = ?", (entry_id,))
        if row is None:
            raise LookupError("no such entry")
        return self._from_row(row)

    def entries(self, viewer: Member | None, child_id: int) -> list[Entry]:
        """Her record, oldest first. `viewer` must be her guardian (None: Themi's own, for a
        link a guardian made, KG4)."""
        if viewer is not None:
            self.require_parent(viewer, child_id)
        rows = self.db.query(
            "SELECT * FROM milestones WHERE child_id = ? ORDER BY seen_on, id", (child_id,)
        )
        return [self._from_row(r) for r in rows]

    def by_month(self, viewer: Member | None, child_id: int) -> list[tuple[str, list[Entry]]]:
        """What was seen, by month, newest first; a month with nothing kept isn't there."""
        months: dict[tuple[int, int], list[Entry]] = {}
        for entry in self.entries(viewer, child_id):
            if entry.mark == "seen":
                months.setdefault((entry.seen_on.year, entry.seen_on.month), []).append(entry)
        return [
            (date(y, m, 1).strftime("%B %Y"), list(reversed(found)))
            for (y, m), found in sorted(months.items(), reverse=True)
        ]

    def find(self, viewer: Member, child_id: int, words: str) -> list[Entry]:
        """'When did she first laugh?': kept entries whose words share a word with these."""
        wanted = {_stem(w) for w in re.findall(r"[a-z']+", words.lower()) if len(w) > 2}
        wanted -= _STOP
        return [
            e
            for e in self.entries(viewer, child_id)
            if e.mark == "seen"
            and wanted & {_stem(w) for w in re.findall(r"[a-z']+", e.words.lower())}
        ]


_STOP = {"when", "did", "she", "her", "first", "time", "the", "what", "was", "has", "him", "his"}


def _stem(word: str) -> str:
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            return word[: -len(end)]
    return word


# ----- days in words ----------------------------------------------------------------------

_MONTHS = {m.lower(): i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
)}  # fmt: skip


def day_from_words(words: str, today: date) -> date:
    """'' or 'today', 'yesterday', '3 days ago', '2026-12-03', 'Dec 3', 'December 3rd'. A
    month and day without a year is the latest one not after today."""
    said = " ".join(words.lower().split())
    if said in ("", "today", "just now", "now"):
        return today
    if said == "yesterday":
        return today - timedelta(days=1)
    if match := re.fullmatch(r"(\d+|a|an) (day|week)s? ago", said):
        n = 1 if match[1] in ("a", "an") else int(match[1])
        return today - timedelta(days=n * (7 if match[2] == "week" else 1))
    try:
        return date.fromisoformat(said)
    except ValueError:
        pass
    if match := re.fullmatch(r"(?:on )?([a-z]{3})[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?", said):
        month = _MONTHS.get(match[1])
        if month is not None:
            day = date(today.year, month, int(match[2]))
            return day if day <= today else day.replace(year=today.year - 1)
    raise ValueError(words)


# ----- the tools --------------------------------------------------------------------------


def _milestones(ctx: ToolContext) -> Milestones:
    found = ctx.services.maybe(keys.milestones)
    if found is None:
        raise ToolFailed("The Milestones module isn't on.")
    return found


def which_child(ctx: ToolContext, milestones: Milestones, name: str) -> Child:
    kids = milestones.kept_for(ctx.member)
    if not kids:
        raise ToolFailed(
            "No child of theirs is in the Baby, Little or School age stage. A guardian turns a "
            "stage on on the Children page (/children)."
        )
    name = " ".join(name.split()).casefold()
    if name and name not in ("she", "he", "her", "him", "they", "them", "the baby", "baby"):
        for kid in kids:
            if name in (kid.name.casefold(), kid.called.casefold()):
                return kid
        raise ToolFailed(f"None of their children is called {name}.")
    if len(kids) == 1:
        return kids[0]
    names = " or ".join(k.called for k in kids)
    raise ToolAsks(f"Ask which child ({names}).", f"Which one: {names}?")


LOST_LINE = (
    "When a child stops doing something she did before, it's worth a call to her "
    "pediatrician soon, without waiting for the next visit."
)


@tool(
    "note_milestone",
    "Keep something a child did, in the parents' own words, word for word ('she rolled over!', "
    "'first time he grabbed Dad's glasses'): matched to the CDC's checklist when it fits, else "
    "kept as a first. words: their sentence as written. when: their words for the day ('', "
    "'yesterday', 'Dec 3'). action keep: something they did. action just_first: 'just a first', "
    "undoing the match of what was kept last. action stopped: the child stopped doing something "
    "from before. Say the result as it is; never judge it, compare the child with anyone, or say "
    "what should come next.",
    {
        "child": {"type": "string"},
        "action": {"type": "string", "enum": ["keep", "just_first", "stopped"]},
        "words": {"type": "string"},
        "when": {"type": "string"},
    },
)
async def note_milestone(ctx: ToolContext, args: dict[str, Any]) -> str:
    from themi_home.milestones_checklists import checklists, match

    milestones = _milestones(ctx)
    child = which_child(ctx, milestones, str(args.get("child") or ""))
    today = milestones.today()
    action = args.get("action") or "keep"
    words = str(args.get("words") or "")
    try:
        if action == "just_first":
            return _just_first(ctx, milestones, child)
        seen_on = day_from_words(str(args.get("when") or ""), today)
        item = (
            await match(ctx.services, ctx.member, words, child.age_months(today))
            if milestones.has_checklists(child)
            else None  # KG5: past the checklists, a first; no match, no model call
        )
        if action == "stopped":
            return _stopped(ctx, milestones, child, words, item, seen_on)
        entry = milestones.keep(
            ctx.member, child, words, kind="milestone" if item else "first",
            item=item.id if item else None, seen_on=seen_on,
        )  # fmt: skip
    except ValueError as exc:
        raise ToolFailed(f"{exc} Ask them.") from exc
    except PermissionError as exc:
        raise ToolFailed(str(exc)) from exc
    kept = f'Kept for {child.called}, {day_words(entry.seen_on, today)}: "{entry.words}".'
    found = checklists().item(entry.item)
    if found is None:
        return f"{kept} It's kept as a first."
    return (
        f'{kept} That\'s "{found.said(child)}" on the CDC\'s {found.age} checklist. Say "just a '
        'first" to keep it as a first only.'
    )


def _just_first(ctx: ToolContext, milestones: Milestones, child: Child) -> str:
    mine = [
        e for e in milestones.entries(ctx.member, child.id)
        if e.kind == "milestone" and e.mark == "seen"
    ]  # fmt: skip
    if not mine:
        return child.spoken("Nothing kept for her was matched to the checklist.")
    last = max(mine, key=lambda e: e.id)
    milestones.change(ctx.member, last.id, kind="first", item=None)
    return f'"{last.words}" is kept as a first only.'


def _stopped(
    ctx: ToolContext, milestones: Milestones, child: Child, words: str, item: Any,
    seen_on: date,
) -> str:  # fmt: skip
    """A skill she had before: kept as not yet, and the one line about calling her
    pediatrician soon, with the number, once for that skill."""
    from themi_home.baby import BabySettings

    item_id = item.id if item is not None else None
    before = [
        e for e in milestones.entries(ctx.member, child.id)
        if e.lost and (e.item == item_id if item_id else e.words.casefold() == words.casefold())
    ]  # fmt: skip
    milestones.keep(
        ctx.member, child, words, kind="milestone" if item_id else "first", item=item_id,
        mark="not_yet", seen_on=seen_on, lost=True,
    )  # fmt: skip
    kept = f'Kept for {child.called}: "{" ".join(words.split())}".'
    if before:
        return kept
    contacts = ctx.services.store.household(BabySettings).contacts
    number = next((c for c in contacts if re.search(r"pediatric|doctor|\bdr\b", c, re.I)), "")
    return f"{kept} {child.spoken(LOST_LINE)}" + (f" {number}." if number else "")


def day_words(day: date, today: date) -> str:
    if day == today:
        return "today"
    if day == today - timedelta(days=1):
        return "yesterday"
    return f"{day:%b} {day.day}" + (f", {day.year}" if day.year != today.year else "")


@tool(
    "child_milestones",
    "Read back what was kept about a child ('what were his firsts?', 'when did she first "
    "laugh?'). action story: everything kept, by month. action find: about: the thing they asked "
    "about ('laugh'). Say it as kept, in the parents' words; no judgment, no comparison, no "
    "'should'.",
    {
        "child": {"type": "string"},
        "action": {"type": "string", "enum": ["story", "find"]},
        "about": {"type": "string"},
    },
)
async def child_milestones(ctx: ToolContext, args: dict[str, Any]) -> str:
    milestones = _milestones(ctx)
    child = which_child(ctx, milestones, str(args.get("child") or ""))
    today = milestones.today()
    if args["action"] == "find":
        found = milestones.find(ctx.member, child.id, str(args.get("about") or ""))
        if not found:
            return f"Nothing about that is kept for {child.called} yet."
        return (
            "; ".join(f'{day_words(e.seen_on, today)}: "{e.words}" ({e.by_name})' for e in found)
            + "."
        )
    months = milestones.by_month(ctx.member, child.id)
    if not months:
        return f"Nothing is kept for {child.called} yet."
    return "\n".join(
        f"{month}: " + "; ".join(f'"{e.words}" ({e.seen_on:%b} {e.seen_on.day})' for e in found)
        for month, found in months
    )


MILESTONES = ToolGroup(  # KG1
    name="milestones",
    description="a child's milestones and firsts: keeping them, and reading them back",
    words=(
        "\\bfirst (?:time|word|steps?|tooth|laugh|smile)|rolled over|roll(?:ing)? over|"
        "sat up|sitting up|crawl|walk(?:ed|ing)?\\b|milestone|\\bfirsts\\b|first laughed|"
        "laughed|smiled|babbl|said (?:mama|dada)|pulled (?:her|him)self|stood|grabbed"
    ),
    examples=(
        "She rolled over!",
        "First time she grabbed Dad's glasses",
        "What were her firsts?",
        "When did she first laugh?",
        "Wren sat up without help yesterday",
        "She said dada this morning!",
        "Her first tooth came in",
        "She stopped babbling, she used to",
        "Just a first, not the checklist one",
        "She took her first steps at Grandma's",
    ),
    tools=("note_milestone", "child_milestones"),
    order=119,
)


class MilestonesModule(Module):
    """KG1: her milestones and firsts, beside the Baby, Little and School age stages."""

    name = "children_milestones"
    title = "Milestones"
    group = CHILDREN
    icon = icons.HEART
    summary = "Her milestones and firsts, kept in your words, for you and her pediatrician."
    outside = STAYS_HOME
    sample = (
        Said("Wren took a first step at Grandma's!", me=True),
        Said('Kept for Wren, today: "Wren took a first step at Grandma\'s!"'),
        Said("when was the first laugh?", me=True),
        Said('March 4: "Laughed at the dog for a whole minute".'),
    )
    aliases = ("milestones", "firsts", "baby book")
    requires = ("children",)
    migrations = Path(__file__).parent / "children_milestones_schema"
    ownership = own.tables(  # MG1
        {
            "milestone_asks": own.HOUSEHOLD,
            "milestone_photos": own.HOUSEHOLD,
            "milestones": own.HOUSEHOLD,
            "story_links": own.HOUSEHOLD,
        }
    )
    tool_groups = (MILESTONES,)
    household = MilestonesSettings  # KG3: the gentle asks' switch
    message_kinds = (
        MessageKind("child.milestone_ask", "neither", held_by=(*COMPANY, "burnout"), private=True),
    )  # KG3: its answers teach nothing

    def install(self, ctx: ModuleContext) -> None:
        from themi_home.milestones_story import Story
        from themi_home.milestones_visit import BUTTON, BeforeVisit
        from themi_home.web import milestone_pages

        milestones = ctx.provide(Milestones(ctx.services))
        before = ctx.provide(BeforeVisit(milestones))
        ctx.provide(Story(milestones))  # KG4
        ctx.button(BUTTON, before.on_button)  # KG3
        ctx.periodic("milestones.asks", timedelta(hours=1), before.asks_due)
        ctx.web(milestone_pages.routes)
        milestones.children.keeps_if(  # KS9
            "children_milestones", "your firsts",
            "SELECT 1 FROM milestones WHERE child_id = ? LIMIT 1",
        )  # fmt: skip
        milestones.children.links.append(
            lambda child: (
                [
                    (f"{child.called}'s story", f"/children/{child.id}/story"),  # KG4
                    *(
                        [("Milestones checklist", f"/children/{child.id}/milestones")]
                        if milestones.has_checklists(child)
                        else []
                    ),
                ]
                if milestones.children_kept(child)
                else []
            )
        )
        ctx.tool(note_milestone)
        ctx.tool(child_milestones)
