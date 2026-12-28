"""Burnout mode's plan (BO6a, the burnout mode audit): what someone wants for the days they're
running on empty, decided on a good one.

Four parts, each a list of lines in their own words:

- `me`: still comes to them, in burnout mode's few words.
- `partner`: goes to their partner (`Burnout.hand_over`).
- `short`: done in a smaller way, with its words when they gave some.
- `rest`: waits. Whatever no line is about is sorted by the rules (`Sorter`).

A line is about a chore, a routine or a routine's step whose title has its words, so it still
fits when the chore is made again. Themi fills in a first guess once, from the repeating chores
and the routines. Their medicines and the check-ins they keep are shown with the lines and kept
where they are (tasks, `habits.burnout`). It's theirs alone to see and change; the partner sees
the `partner` part.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, ClassVar, Literal, get_args

from themi import clock
from themi.accounts import InvalidValue, Member
from themi.accounts.preferences import Preferences
from themi.accounts.setting import setting
from themi.channels.events import Button
from themi.channels.kinds import COMPANY, MessageKind
from themi.channels.outbox import Priority
from themi.core import keys
from themi.localtime import to_utc_iso
from themi.standard.burnout_sort import BASICS, SERIOUS
from themi.standard.tasks import Task

if TYPE_CHECKING:
    from themi.standard.burnout import Burnout

log = logging.getLogger(__name__)

Part = Literal["me", "partner", "short", "rest"]
PARTS: tuple[Part, ...] = get_args(Part)
PAGE = "/running-on-empty"
KIND = "burnout_plan"
KEPT_KIND = "burnout_kept"  # a chore of theirs the plan leaves with them
KINDS = (
    MessageKind(KIND, "neither", held_by=(*COMPANY, "burnout", "trip"), private=True),
    MessageKind(KEPT_KIND, "capacity", held_by=("tasks", *COMPANY, "trip"), private=True),
)
MAX_WORDS = 80
OFFER_AFTER = timedelta(days=14)  # not while they're still settling in
OFFER_HOURS = range(10, 18)
OFFER_TEXT = (
    "There's a page for what happens when you're running on empty. Themi's made a first guess."
)
KEPT_TEXT = "Whenever it's handy: {title}."
# The first guess for a smaller way to do a basic
SHORTS = (
    (re.compile(r"\blaundry\b", re.IGNORECASE), "one load, unfolded"),
    (re.compile(r"\b(?:dinner|cook)\b", re.IGNORECASE), "freezer or soup"),
    (re.compile(r"\bdish(?:es|washer)\b", re.IGNORECASE), "just enough for tomorrow"),
)
FOR_OTHERS = re.compile(  # a routine's step that someone else depends on
    r"\b(?:lunch(?:es|box(?:es)?)?|school|daycare|kids?|baby|bottles?|feed|cats?|dogs?|fish|"
    r"litter|pets?)\b",
    re.IGNORECASE,
)
FOR_ONESELF = re.compile(
    r"\b(?:teeth|water|wash|shower|medicines?|meds?|pills?|vitamins?|bed|sleep|eat|breakfast|"
    r"dinner|charge)\b",
    re.IGNORECASE,
)
MEDICINE = re.compile(r"\b(?:medicines?|meds?|pills?|vitamins?|inhaler|insulin)\b", re.IGNORECASE)
SPLIT = re.compile(r"\s*(?:,|;|\band\b|\bor\b|&)\s*", re.IGNORECASE)
FILLER = frozenset(
    "a an the my our your her his their all any every everything anything some stuff thing "
    "things chore chores task tasks of for to in on with at is up".split()
)
PLURAL = re.compile(r"(?<=ch)es$|(?<=sh)es$|(?<=[^s]{2})s$")
PETS = frozenset({"cat", "pet", "kitty", "kitten"})  # "the cat stuff" is the litter too
PET_WORDS = frozenset({"cat", "pet", "litter", "feeder", "kibble", "vet", "kitty"})


class BurnoutPreferences(Preferences):
    """BO6a: who may hear about a medicine, for the days someone's in burnout mode."""

    module: ClassVar[str] = "burnout"
    row_intro: ClassVar[str] = (
        "What still comes, what goes to someone else and what waits: \"When I'm running on "
        'empty", on the More page.'
    )
    medicine_told: Literal["partner", "nobody"] = setting(
        "partner",
        "When a medicine of mine isn't ticked off in burnout mode",
        choices={
            "partner": "The person I chose hears after two hours",
            "nobody": "Nobody is told",
        },
    )

    burnout_hello: bool = setting(
        True, "A hello from Themi after a few weeks of burnout mode, with nothing to answer"
    )

    def said(self) -> str:
        return (
            "The person you chose hears about a medicine"
            if self.medicine_told == "partner"
            else "Nobody hears about a medicine"
        )


@dataclass(frozen=True)
class Line:
    id: int
    member_id: int
    part: Part
    words: str
    short: str


def _keys(text: str) -> frozenset[str]:
    """Its words that say something, without their plural."""
    said = (w.removesuffix("'s") for w in re.findall(r"[a-z0-9']+", text.lower()))
    return frozenset(PLURAL.sub("", w) for w in said if w not in FILLER)


def about(words: str, *titles: str) -> bool:
    """Whether a line's words are about something: all of any one of its parts ("lunches and
    the bins") is in one of the titles."""
    for title in titles:
        have = _keys(title)
        for piece in SPLIT.split(words):
            said = _keys(piece)
            if said and (said <= have or (said <= PETS and have & PET_WORDS)):
                return True
    return False


class Plan:
    def __init__(self, burnout: Burnout) -> None:
        self.burnout = burnout
        self.services = burnout.services
        self.board = burnout.board
        self.db = burnout.db

    def install(self) -> None:
        self.board.own_nudges.append(self._ask)

    # ----- the lines ------------------------------------------------------------------------

    def lines(self, member: Member) -> list[Line]:
        return [
            Line(r["id"], r["member_id"], r["part"], r["words"], r["short"])
            for r in self.db.query(
                "SELECT * FROM burnout_plan WHERE member_id = ? ORDER BY id", (member.id,)
            )
        ]

    def line_for(self, member: Member, *titles: str) -> Line | None:
        """Their line about it: the one with the most to say, then the newest."""
        found = [line for line in self.lines(member) if about(line.words, *titles)]
        return max(found, key=lambda x: (len(_keys(x.words)), x.id), default=None)

    def line_on(self, task: Task) -> Line | None:
        """The line about a chore, of whoever's it is: the one it's carried for, or its own."""
        whose = self.burnout.carried_from(task)
        if whose is None and task.assignee is not None:
            whose = self.services.store.get_member(task.assignee)
        return self.line_for(whose, task.title) if whose is not None else None

    def add(self, member: Member, part: str, words: str, short: str = "") -> Line:
        said, less = _clean(words), _clean(short)
        if part not in PARTS:
            raise InvalidValue("that isn't one of the four parts")
        if not _keys(said):
            raise InvalidValue("a line needs a word or two")
        if part == "rest" and MEDICINE.search(said):  # WS13: a medicine never waits
            raise InvalidValue("a medicine still comes to you; it can't wait")
        for line in self.lines(member):  # the newest word on something is the one that holds
            if about(said, line.words):
                self.remove(member, line.id)
        line_id = self.db.execute(
            "INSERT INTO burnout_plan (member_id, part, words, short) VALUES (?, ?, ?, ?)",
            (member.id, part, said, less if part == "short" else ""),
        )
        return Line(line_id, member.id, part, said, less if part == "short" else "")  # type: ignore[arg-type]

    def change(self, member: Member, line_id: int, part: str, words: str, short: str) -> bool:
        if part not in PARTS or not _keys(words):
            raise InvalidValue("a line needs a word or two")
        if part == "rest" and MEDICINE.search(words):  # WS13: a medicine never waits
            raise InvalidValue("a medicine still comes to you; it can't wait")
        return bool(
            self.db.update(
                "UPDATE burnout_plan SET part = ?, words = ?, short = ? "
                "WHERE id = ? AND member_id = ?",
                (part, _clean(words), _clean(short) if part == "short" else "", line_id, member.id),
            )
        )

    def line(self, member: Member, line_id: int) -> Line | None:
        return next((x for x in self.lines(member) if x.id == line_id), None)

    def move(self, member: Member, line_id: int, part: str, short: str = "") -> Line | None:
        """WS13: a line to another part, its words as they are (a short version kept when it
        goes back to "short"). A medicine never waits: it can't go to "rest"."""
        line = self.line(member, line_id)
        if line is None:
            return None
        if part not in PARTS:
            raise InvalidValue("that isn't one of the four parts")
        self.change(member, line.id, part, line.words, short or line.short)
        return self.line(member, line.id)

    def remove(self, member: Member, line_id: int) -> bool:
        return bool(
            self.db.update(
                "DELETE FROM burnout_plan WHERE id = ? AND member_id = ?", (line_id, member.id)
            )
        )

    # ----- the first guess ----------------------------------------------------------------

    def _made(self, member: Member) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM burnout_plans WHERE member_id = ?", (member.id,))
        return row or {"made_at": None, "offered_at": None, "seen_at": None}

    def _mark(self, member: Member, column: str) -> None:
        self.db.execute(
            f"INSERT INTO burnout_plans (member_id, {column}) VALUES (?, ?) "
            f"ON CONFLICT (member_id) DO UPDATE SET {column} = excluded.{column}",
            (member.id, to_utc_iso(clock.now())),
        )

    def seen(self, member: Member) -> None:
        self._mark(member, "seen_at")

    def make(self, member: Member) -> None:
        """The first guess, once: what someone depends on goes to the partner, and the basics
        get a smaller way. The rest is left to the rules."""
        if self._made(member)["made_at"] is not None:
            return
        self._mark(member, "made_at")
        for part, words, short in self._guess(member):
            if self.line_for(member, words) is None:
                self.add(member, part, words, short)

    def _guess(self, member: Member) -> Iterable[tuple[Part, str, str]]:
        for task in self.board.open_for(member):
            if task.assignee != member.id or not task.repeats or task.medicine:
                continue
            if SERIOUS.search(task.title) or FOR_OTHERS.search(task.title):
                yield "partner", task.title, ""
            elif BASICS.search(task.title):
                yield "short", task.title, _shorter(task.title)
        routines = self.services.maybe(keys.routines)
        for routine in routines.of(member) if routines is not None else []:
            for item in routines.items(routine) if routines is not None else []:
                if item.only_on is not None:
                    continue
                if FOR_OTHERS.search(item.title):
                    yield "partner", item.title, ""
                elif FOR_ONESELF.search(item.title) or BASICS.search(item.title):
                    yield "short", item.title, _shorter(item.title)

    # ----- what still comes to them ---------------------------------------------------------

    def stays(self, task: Task, member: Member) -> bool:
        """A chore of theirs alone that the plan leaves with them, nudge and all."""
        if task.medicine or task.shared or task.assignee != member.id:
            return False
        line = self.line_for(member, task.title)
        return line is not None and line.part == "me"

    async def _ask(
        self, task: Task, member: Member, not_before: datetime | None, deadline: datetime | None
    ) -> bool:
        """The board's `own_nudges`: while they rest, in as few words as a medicine's."""
        if self.burnout.current(member) is None or not self.stays(task, member):
            return False
        self.board.withdraw_for(task, member)
        await self.board.send_nudge(
            task,
            member,
            KEPT_TEXT.format(title=task.title),
            kind=KEPT_KIND,
            buttons=[
                Button("Done", "task", {"task": task.id, "action": "done"}),
                Button("Later", "task", {"task": task.id, "action": "later"}),
            ],
            not_before=not_before,
            deadline=deadline,
        )
        return True

    # ----- the offer --------------------------------------------------------------------------

    async def offer(self) -> int:
        """The job: the page is offered once, on a steady day, to each grown-up."""
        now, offered = clock.now(), 0
        if now.astimezone(self.board.tz()).hour not in OFFER_HOURS or not self.services.site_url:
            return 0
        for member in self.services.store.list_members():
            made = self._made(member)
            if (
                member.is_child
                or not member.reachable
                or made["offered_at"] is not None
                or made["seen_at"] is not None
                or now - member.created_at < OFFER_AFTER
                or self.services.energy.label(member) not in STEADY
                or self._away(member)
            ):
                continue
            self.make(member)
            self._mark(member, "offered_at")
            await self.services.outbox.send(
                member,
                f"{OFFER_TEXT}\n{self.services.site_url.rstrip('/')}{PAGE}",
                priority=Priority.LOW,
                kind=KIND,
                link_preview=False,
            )
            offered += 1
        return offered

    def _away(self, member: Member) -> bool:
        breaks = self.services.maybe(keys.breaks)
        return self.burnout.current(member) is not None or (
            breaks is not None and breaks.current(member) is not None
        )


# A state (sick, a break, burnout) has words of its own, so it's never one of these
STEADY = ("steady", "seems to have some energy", "seems to be in a good stretch")


def _shorter(title: str) -> str:
    return next((less for pattern, less in SHORTS if pattern.search(title)), "")


def _clean(words: str) -> str:
    return " ".join(words.split())[:MAX_WORDS]
