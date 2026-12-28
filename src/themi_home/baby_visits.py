"""KB6: checkups and vaccines. Well-baby visits and vaccine appointments are recognised from
the parents' calendar events (leave times come as for any event); a questions-to-ask list
per visit is added to in chat ("ask about her rash"), and shown on the morning of the visit.

Growth (weight and length typed in after a visit) is KB1's `growth` log, read back as plain
numbers. Themi doesn't work out percentiles: her pediatrician's chart has them."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from themi import clock
from themi.accounts import Child, Member
from themi.core.calendar_view import Entry
from themi.core.tools import Done, ToolContext, ToolFailed, tool
from themi.localtime import to_utc_iso
from themi.standard.places import day_named
from themi_home import keys
from themi_home.baby import BabyLogs, what_words, which_baby
from themi_home.baby_doses import time_words

# Words that make an event one of hers by themselves (only a child has them)...
VISIT_WORDS = re.compile(r"well[- ]?(?:baby|child)|p(?:a)?ediatric|\bpeds\b", re.IGNORECASE)
# ...ones a pet or an adult has too (F101a: "Britney vaccines" was the cat's), which need her
# name, or a title that names nobody: nothing in it but these and the plain words...
SHARED_WORDS = re.compile(r"vaccin|immuni[sz]|\bshots?\b", re.IGNORECASE)
PLAIN_WORDS = re.compile(
    r"vaccin\w*|immuni[sz]\w*|shots?|boosters?|appointments?|appts?|visits?|clinic|doctor|dr|nurse|"
    r"check|up|checkup|babys?|infants?|s|months?|mos?|weeks?|wks?|old|first|second|third|next|"
    r"round|of|and|at|for|the|her|his|their|our|am|pm|noon|\d+(?:st|nd|rd|th|am|pm|mo|m|wk)?",
    re.IGNORECASE,
)
# ...and words that do with her name in the title ("Allie checkup", "Dr. Lee - Allie").
NAMED_WORDS = re.compile(
    r"check[- ]?up|doctor|\bdr\b\.?|clinic|appointment|\bappt\b|\bvisit\b", re.IGNORECASE
)
LOOK_AHEAD = timedelta(days=60)


@dataclass(frozen=True)
class Visit:
    child_id: int
    title: str
    starts_at: datetime
    ends_at: datetime
    location: str


class BabyVisits:
    def __init__(self, logs: BabyLogs) -> None:
        self.logs = logs
        self.services = logs.services
        self.store = logs.store
        self.db = logs.db

    # ----- from the calendar --------------------------------------------------------

    def _entries(self, child: Child, start: datetime, end: datetime) -> list[Entry]:
        reader = self.services.maybe(keys.calendars)
        if reader is None:
            return []
        seen: set[tuple[str, str, str]] = set()
        found = []
        for adult in self.logs.children.guardians(child.id):
            for entry in reader.entries(adult, start, end):
                key = (
                    entry.calendar_id,
                    entry.event_id or entry.title,
                    to_utc_iso(entry.starts_at),
                )
                if key not in seen:
                    seen.add(key)
                    found.append(entry)
        return sorted(found, key=lambda e: e.starts_at)

    def is_hers(self, child: Child, title: str, babies: list[Child]) -> bool:
        names = {child.name.casefold(), child.called.casefold()}
        named = any(re.search(rf"\b{re.escape(n)}\b", title, re.IGNORECASE) for n in names)
        others = [b for b in babies if b.id != child.id]
        other_named = any(
            re.search(rf"\b{re.escape(n)}\b", title, re.IGNORECASE)
            for b in others
            for n in {b.name.casefold(), b.called.casefold()}
        )
        if VISIT_WORDS.search(title):
            return named or (not other_named and len(babies) == 1)
        if SHARED_WORDS.search(title):  # F101a: when unsure whose, it isn't hers
            said = re.findall(r"\w+", title)
            return named or (len(babies) == 1 and all(PLAIN_WORDS.fullmatch(w) for w in said))
        return named and bool(NAMED_WORDS.search(title))

    def visits(self, child: Child, now: datetime | None = None) -> list[Visit]:
        """Her visits from now (one going on included) over the next two months."""
        now = now or clock.now()
        babies = self.logs.babies()
        return [
            Visit(child.id, e.title, e.starts_at, e.ends_at, e.location)
            for e in self._entries(child, now - timedelta(hours=3), now + LOOK_AHEAD)
            if e.ends_at > now and not e.all_day and self.is_hers(child, e.title, babies)
        ]

    def next_visit(self, child: Child, now: datetime | None = None) -> Visit | None:
        found = self.visits(child, now)
        return found[0] if found else None

    def just_had_or_next(self, child: Child, now: datetime | None = None) -> Visit | None:
        """The visit that began in the last day (the one they're done with), else the next."""
        now = now or clock.now()
        recent = [v for v in self.visits(child, now - timedelta(days=1)) if v.starts_at <= now]
        return recent[-1] if recent else self.next_visit(child, now)

    # ----- questions to ask ---------------------------------------------------------

    def ask(self, actor: Member, child: Child, question: str) -> Visit | None:
        if not self.logs.children.can_act_for(actor.id, child.id):
            raise PermissionError("only a guardian adds questions")
        question = " ".join(question.split())
        if not question:
            raise ValueError("What's the question?")
        visit = self.next_visit(child)
        self.db.execute(
            "INSERT INTO child_visit_questions (child_id, question, visit_at, asked_by, "
            "asked_at) VALUES (?, ?, ?, ?, ?)",
            (
                child.id,
                self.store.cipher.encrypt(json.dumps(question)),
                to_utc_iso(visit.starts_at) if visit else None,
                actor.id,
                to_utc_iso(clock.now()),
            ),
        )
        return visit

    def questions(self, child: Child, visit: Visit | None) -> list[str]:
        """The open questions for this visit (its own, and any asked with none planned)."""
        rows = self.db.query(
            "SELECT * FROM child_visit_questions WHERE child_id = ? AND cleared_at IS NULL "
            "AND (visit_at IS NULL OR visit_at = ?) ORDER BY id",
            (child.id, to_utc_iso(visit.starts_at) if visit else ""),
        )
        return [json.loads(self.store.cipher.decrypt(r["question"]).reveal()) for r in rows]

    def clear(self, child: Child, visit: Visit | None) -> int:
        """After the visit: its questions are done."""
        rows = self.db.query(
            "SELECT id FROM child_visit_questions WHERE child_id = ? AND cleared_at IS NULL "
            "AND (visit_at IS NULL OR visit_at = ?)",
            (child.id, to_utc_iso(visit.starts_at) if visit else ""),
        )
        for row in rows:
            self.db.execute(
                "UPDATE child_visit_questions SET cleared_at = ? WHERE id = ?",
                (to_utc_iso(clock.now()), row["id"]),
            )
        return len(rows)

    # ----- the morning of a visit ---------------------------------------------------

    def visit_words(self, visit: Visit) -> str:
        local = visit.starts_at.astimezone(self.logs.tz())
        return f"{visit.title} at {time_words(local.time())}"

    def morning_block(self, member: Member, day: date) -> str | None:
        """On the morning of a visit: the visit and the questions to ask."""
        zone = self.logs.tz()
        start = datetime.combine(day, datetime.min.time(), zone)
        lines = []
        for child in self.logs.babies_of(member):
            for visit in self.visits(child, start):
                if visit.starts_at.astimezone(zone).date() != day:
                    continue
                lines.append(f"{child.called} today: {self.visit_words(visit)}.")
                asks = self.questions(child, visit)
                if asks:
                    lines.append("Questions to ask:")
                    lines.extend(f"- {q}" for q in asks)
        return "\n".join(lines) or None


# ----- the tools ----------------------------------------------------------------------


def _visits(ctx: ToolContext) -> BabyVisits:
    found = ctx.services.maybe(keys.baby_visits)
    if found is None:
        raise ToolFailed("The Baby module isn't on.")
    return found


@tool(
    "child_checkup",
    "The baby's checkups and vaccine visits, from the calendar, and the questions to ask at the "
    "next one. action ask: add a question ('ask about the rash'; question: in their words). "
    "action next: the next visit and its questions ('what did we want to ask?', 'when's his next "
    "checkup?'). action clear: the visit's done, its questions too. Only for the child's own "
    "visits: something to ask at an event of their own ('remind me to ask at the clinic "
    "tomorrow') is add_reminder with that event. Questions about the child's health are for the "
    "pediatrician; don't answer them.",
    {
        "child": {"type": "string"},
        "action": {"type": "string", "enum": ["ask", "next", "clear"]},
        "question": {"type": "string"},
    },
)
async def child_checkup(ctx: ToolContext, args: dict[str, Any]) -> str | Done:
    visits = _visits(ctx)
    baby = which_baby(ctx, visits.logs, str(args.get("child") or ""))
    action = args["action"]
    visit = visits.next_visit(baby)
    when = visits.visit_words(visit) if visit else ""
    on = ""
    if visit:
        day = visit.starts_at.astimezone(visits.logs.tz())
        on = f" ({day:%a %b} {day.day})"
    if action == "ask":
        _hers_to_ask(ctx, baby, visit, visits.logs.tz())
        try:
            visits.ask(ctx.member, baby, str(args.get("question") or ""))
        except (PermissionError, ValueError) as exc:
            raise ToolFailed(str(exc)) from exc
        target = (
            f"for {when}{on}"
            if visit
            else baby.spoken("for her next visit (none on the calendar yet)")
        )
        return Done(f"Added to {baby.called}'s questions {target}.", asked=True)  # F101b: whose
    if action == "clear":
        done = visits.clear(baby, visits.just_had_or_next(baby))
        return f"Cleared {done} question(s) for {baby.called}."
    asks = visits.questions(baby, visit)
    head = (
        f"{baby.called}'s next visit: {when}{on}."
        if visit
        else f"No visit for {baby.called} is on the calendar."
    )
    return head + (" Questions to ask: " + "; ".join(asks) + "." if asks else " No questions yet.")


ABOUT_HER = re.compile(
    r"\b(?:she|hers?|he|him|his|bab(?:y|ies)|infant|kid|child|daughter|son|visit|check-?up|"
    r"well[- ]?(?:baby|child)|p(?:a)?ediatric\w*|questions? list|our questions)\b",
    re.IGNORECASE,
)


def _hers_to_ask(ctx: ToolContext, baby: Child, visit: Visit | None, tz: ZoneInfo) -> None:
    """F101b (bug #343): "tomorrow at <their own event>, remind me to ask about..." isn't for
    the baby's visit. Refused unless their words are about her, and fit the visit's day."""
    said = f"{ctx.request_text}\n{ctx.previous_text}"
    names = {baby.name, baby.called, *baby.spoken("she her").split()}
    hers = ABOUT_HER.search(said) or any(
        re.search(rf"\b{re.escape(n)}\b", said, re.IGNORECASE) for n in names
    )
    day = day_named(ctx.request_text, clock.now().astimezone(tz).date())
    other_day = day is not None and (visit is None or visit.starts_at.astimezone(tz).date() != day)
    if hers and not (other_day and REMIND.search(ctx.request_text)):
        return
    raise ToolFailed(
        f"Not added: their message isn't about {baby.called}'s visit. If it's something to ask at "
        "an event of their own, use add_reminder with at_event (its words) and the day they said."
    )


REMIND = re.compile(r"\bremind me\b", re.IGNORECASE)


def growth_words(logs: BabyLogs, child: Child) -> str:
    """Her growth logs, newest first, as plain numbers."""
    rows = logs.db.query(
        "SELECT * FROM child_logs WHERE child_id = ? AND kind = 'growth' ORDER BY at DESC, id DESC",
        (child.id,),
    )
    zone = logs.tz()
    entries = [logs.from_row(r) for r in rows]
    if not entries:
        return f"No growth is logged for {child.called} yet."
    said = [
        f"{e.at.astimezone(zone):%b} {e.at.astimezone(zone).day}: {what_words('growth', e.details)}"
        for e in entries
    ]
    return f"{child.called}'s growth: " + "; ".join(said) + "."
