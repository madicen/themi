"""PDA shielding: catch demand phrasing before it reaches someone, and soften it.

The checker is rule-based and runs on every outgoing message for members with
shielding on. Each member has a strictness level from 0 to 3; higher levels
add rule sets on top of the lower ones:

0  hard demands: "you need to", "you must", "right now", "ASAP"
1  + reminders and pressure: "don't forget", "remember to", "make sure", "you should"
2  + commands at the start of a sentence: "Move the laundry." (the default)
3  + pressure verbs whatever the subject: "the cat needs to be fed", "required"

Flagged text is rewritten by the member's `pda_rewrite` AI task into indirect
phrasing or a two-option choice, then checked again. When the AI is down or
its rewrite still fails, a deterministic softener takes over. Its output
always passes the checker, so nothing demanding goes out either way.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from themi.accounts.models import Member
from themi.ai.router import AIRouter
from themi.ai.settings import AITask
from themi.ai.types import CallKind
from themi.channels.events import Button

log = logging.getLogger(__name__)

MIN_STRENGTH, MAX_STRENGTH = 0, 3


@dataclass(frozen=True)
class Flag:
    rule: str
    level: int
    match: str


@dataclass(frozen=True)
class _Rule:
    name: str
    level: int
    pattern: re.Pattern[str]


def _rule(name: str, level: int, pattern: str) -> _Rule:
    return _Rule(name, level, re.compile(pattern, re.IGNORECASE))


# "Call them at once" urges; "everything piles up at once" is all of it together (EV1).
AT_ONCE = r"(?<!all )(?<!up )(?<!everything )at once"
# "I'll make sure to…" is Themi's promise; "make sure to…" is an order (EV).
NOT_PROMISED = "".join(
    rf"(?<!{who}{will} )" for who in ("i", "we") for will in ("'ll", "\u2019ll", " will")
)

PHRASE_RULES = [
    _rule(
        "you-need-to", 0, r"\byou(?:'ll| will)? (?:really |just |still )?(?:need|have|must) to\b"
    ),
    _rule("you-must", 0, r"\byou(?:'d| really| just)? must\b"),
    _rule("youve-got-to", 0, r"\byou(?:'ve| have)? got to\b|\byou gotta\b"),
    _rule(
        "right-now",
        0,
        rf"\b(?:right now|immediately|asap|right away|straight away|{AT_ONCE})\b",
    ),
    _rule("dont-forget", 1, r"\b(?:don'?t|do not) forget\b"),
    _rule("remember-to", 1, rf"{NOT_PROMISED}\bremember to\b"),
    _rule("make-sure", 1, rf"{NOT_PROMISED}\bmake sure\b"),
    _rule("you-should", 1, r"\byou(?:'d| really| still)? should\b|\byou(?:'d| had) better\b"),
    _rule(
        "pressure-verb",
        3,
        r"\b(?:must|have to|has to|need to|needs to|should|required|mandatory)\b",
    ),
]

# Verbs that make a command when they open a sentence ("Move the laundry.").
IMPERATIVE_VERBS = frozenset(
    """
    add answer book bring buy call cancel change check clean clear do drop email empty feed
    fill finish fix get go grab hang hurry load make move order pay pick plan put read
    refill remove renew reply respond run schedule send sign start stop submit switch take
    text throw tidy turn unload update wash water wipe write
    """.split()
)
# "Do you…", "Call me…" and friends are questions or offers, not commands.
_NOT_A_COMMAND_NEXT = frozenset({"you", "we", "i", "they", "it", "me", "us", "anything"})
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")
_WORD = re.compile(r"[a-z']+")


# "The list is empty right now" describes how things are; "call right now" urges.
_STATE_VERB = re.compile(
    r"\b(?:is|are|was|were|isn't|aren't|wasn't|weren't|looks|seems|feels)\b|'s\b|'re\b"
    r"|\b(?:have|has)\s*$"  # "what we have right now", never "you have to call right now"
    r"|\b(?:doesn't|does not|didn't)\b",  # "the pantry doesn't cover any right now"
    re.IGNORECASE,
)


def _describes_a_state(text: str, start: int) -> bool:
    """Is the "right now" at `start` part of a statement about how things are?"""
    sentence_start = max(text.rfind(c, 0, start) for c in ".!?\n") + 1
    return bool(_STATE_VERB.search(text[sentence_start:start]))


def find_demands(text: str, strength: int = 2) -> list[Flag]:
    """Every demand in `text` at or below `strength`."""
    flags: list[Flag] = []
    for rule in PHRASE_RULES:
        if rule.level <= strength:
            flags.extend(
                Flag(rule.name, rule.level, m.group(0))
                for m in rule.pattern.finditer(text)
                if not (
                    rule.name == "right-now"
                    and m.group(0).lower() == "right now"
                    and _describes_a_state(text, m.start())
                )
            )
    if strength >= 2:
        for line in text.splitlines():
            if _BULLET.match(line):
                continue  # a list's line names an item (#19); "1.1. go upstairs" too (F29g)
            for sentence in _SENTENCE.findall(line):
                command = _opening_command(sentence)
                if command:
                    flags.append(Flag("imperative", 2, command))
    return flags


_LABEL = re.compile(r"^\s*[\w'-]+(?:\s+[\w'-]+){0,2}:")
# "- x", "-- x" (a sub-item, F29g), "• x", "1. x", "1.1. x"
_BULLET = re.compile(r"^\s*(?:-+|[•*]|\d+(?:\.\d+)*[.)])\s")
_FIRST = re.compile(r"^\s*([A-Za-z']+(?:-[A-Za-z']+)*)")
_VERB_THEN_TITLE = re.compile(r"^\s*(?:please\s+)?[A-Za-z']+\s+[\"“]", re.IGNORECASE)


def _opening_command(sentence: str) -> str | None:
    if sentence.rstrip().endswith("?"):
        return None  # "Dryer now, or later?" offers a choice; it isn't a command
    if _LABEL.match(sentence):
        return None  # "Check-in: ..." or "Due today: ..." labels the message
    if _BULLET.match(sentence):
        return None  # "- Call the vet" in a list names a task; it isn't an order (#19)
    if sentence.lstrip().startswith(('"', "\u201c")):
        return None  # '"Refill the water" is off the list' names a task too (#71)
    first = _FIRST.match(sentence)
    if first and "-" in first.group(1):
        return None  # "Check-in set for Tuesday" opens with a noun, not "check in"
    words = _WORD.findall(sentence.lower())
    if not words:
        return None
    if words[0] == "please" and len(words) > 1:
        words = words[1:]
    if words[0] not in IMPERATIVE_VERBS:
        return None
    if len(words) > 1 and words[1] in _NOT_A_COMMAND_NEXT:
        return None
    if _VERB_THEN_TITLE.match(sentence):
        return None  # 'Put "X" on his list.' says what was done with a task (#111)
    return words[0]


# ----- deterministic softener -------------------------------------------------

_SOFTENERS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(p, re.IGNORECASE), r)
    for p, r in [
        (r"\byou(?:'ll| will)? (?:really |just |still )?(?:need|have|must) to\b", "you could"),
        (r"\byou(?:'d| really| just)? must\b", "you might"),
        (r"\byou(?:'ve| have)? got to\b|\byou gotta\b", "you could"),
        (
            rf"\b(?:right now|immediately|asap|right away|straight away|{AT_ONCE})\b",
            "whenever it suits",
        ),
        (r"\b(?:don'?t|do not) forget to\b", "whenever it suits, you could"),
        (r"\b(?:don'?t|do not) forget\b", "in case it's handy, there's"),
        (rf"{NOT_PROMISED}\bremember to\b", "if it's useful, you could"),
        (rf"{NOT_PROMISED}\bmake sure (?:to|that you)\b", "it might help to"),
        (rf"{NOT_PROMISED}\bmake sure\b", "it might help if"),
        (r"\byou(?:'d| really| still)? should\b|\byou(?:'d| had) better\b", "you could"),
        (r"\bmust\b", "could"),
        (r"\bhave to\b", "could"),
        (r"\bhas to\b", "can"),
        (r"\bneeds to\b", "can"),
        (r"\bneed to\b", "could"),
        (r"\bshould\b", "could"),
        (r"\bmandatory\b", "optional"),
        (r"\brequired\b", "helpful"),
    ]
]


def soften(text: str, *, plain: bool = False) -> str:
    """Rephrase demands without the AI. The result always passes `find_demands`.
    `plain` (idea #12): a sentence that opens with a command becomes "Up next: ..."
    rather than "If you're up for it, you could ..."."""
    for pattern, replacement in _SOFTENERS:
        text = pattern.sub(replacement, text)
    text = "".join(
        line
        if _BULLET.match(line)  # a list's line, numbered ones too (F29g: "Up next: -- go...")
        else "".join(_soften_sentence(s, plain) for s in re.split(r"(?<=[.!?])", line))
        for line in text.splitlines(keepends=True)
    )
    text = re.sub(r"!+", ".", text)
    # Substitutions can leave a sentence starting in lower case; a list's lines stay as
    # they are ("1. cats", F29g).
    return "".join(
        line
        if _BULLET.match(line)
        else re.sub(r"(^|[.?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), line)
        for line in text.splitlines(keepends=True)
    )


def _soften_sentence(sentence: str, plain: bool = False) -> str:
    if _opening_command(sentence) is None:
        return sentence
    leading = sentence[: len(sentence) - len(sentence.lstrip())]
    body = sentence.lstrip()
    if body.lower().startswith("please "):
        body = body[len("please ") :]
    lead = "Up next:" if plain else "If you're up for it, you could"
    return f"{leading}{lead} {body[:1].lower()}{body[1:]}"


# ----- the shield -------------------------------------------------------------


@dataclass(frozen=True)
class Rewrite:
    text: str
    options: tuple[str, ...] = ()  # two short choices, when the message implies a decision


class Rewriter(Protocol):
    async def rewrite(
        self, text: str, member: Member, flags: Sequence[Flag], kind: CallKind
    ) -> Rewrite: ...


@dataclass(frozen=True)
class Shielded:
    text: str
    buttons: tuple[Button, ...] = ()
    changed: bool = False
    method: str = "unchanged"  # unchanged | rewritten | softened
    flags: tuple[Flag, ...] = field(default=())


class PdaShield:
    def __init__(self, rewriter: Rewriter | None) -> None:
        self.rewriter = rewriter

    async def apply(
        self,
        text: str,
        member: Member,
        *,
        buttons: Sequence[Button] = (),
        kind: CallKind = CallKind.INTERACTIVE,
    ) -> Shielded:
        if not member.pda_enabled:
            return Shielded(text, tuple(buttons))
        strength = member.pda_strength
        own, quotes = split_quotes(text)
        flags = find_demands(own, strength)
        if not flags:
            return Shielded(text, tuple(buttons))
        # Bug #112: only the flagged lines are rewritten; the rest go word for word, so a
        # rewrite can't drop a confirmation. A demand across lines takes the whole message.
        lines = own.split("\n")
        runs = _flagged_runs(lines, strength) or [(0, len(lines))]
        method, options = "rewritten", ()
        for start, end in reversed(runs):
            part, how, offered = await self._shield_part(
                "\n".join(lines[start:end]), member, strength, kind
            )
            lines[start:end] = [part]
            method = "softened" if how == "softened" else method
            options = offered or options
        shielded = "\n".join(lines)
        restored = join_quotes(shielded, quotes)
        if restored is None:  # a whole-message rewrite lost a quote: soften instead
            softened = soften(own, plain=member.phrasing != "gentle")
            restored, method, options = join_quotes(softened, quotes) or softened, "softened", ()
        # Bug #111: a choice only for a message that asks something; buttons for a report
        # answered as if typed and ran the request again.
        extra = _option_buttons(options) if not buttons and "?" in own else ()
        return Shielded(restored, tuple(buttons) or extra, True, method, tuple(flags))

    async def _shield_part(
        self, part: str, member: Member, strength: int, kind: CallKind
    ) -> tuple[str, str, tuple[str, ...]]:
        """One run of flagged lines: (its new text, "rewritten" or "softened", options)."""
        if self.rewriter is not None:
            try:
                rewrite = await self.rewriter.rewrite(
                    part, member, find_demands(part, strength), kind
                )
            except Exception as exc:  # the AI being down must never block a message
                log.info("PDA rewrite unavailable (%s); softening instead", type(exc).__name__)
            else:
                why = unfaithful(part, rewrite.text)
                demand = find_demands(rewrite.text, strength)
                if rewrite.text.strip() and not demand and not why:
                    return rewrite.text, "rewritten", rewrite.options
                log.info("PDA rewrite %s; softening instead", why or "still read as a demand")
        softened = soften(part, plain=member.phrasing != "gentle")
        if find_demands(softened, strength):  # pragma: no cover - soften() guarantees this
            log.warning("softener left a demand in place: %s", find_demands(softened, strength))
        return softened, "softened", ()


# F30b (#161): "Check old bank statements... Insurance provider portal logs... Email
# searches for 'dental'..." came back as "Options for finding past dental payments."
_CONTENT = re.compile(r"[a-z0-9']+")
_NUMBER = re.compile(r"\d[\d\-().: ]*\d|\d")
_NAME = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*")
_LINK = re.compile(r"https?://\S+|\S+@\S+\.\w+")
_SMALL = {"the", "a", "an", "and", "or", "to", "of", "for", "in", "on", "at", "is", "are",
          "it", "you", "your", "with", "be", "that", "this", "if", "can", "could"}  # fmt: skip
LONG_ENOUGH = 120  # characters: below this, a rewrite may reword it all


def _content(text: str) -> set[str]:
    return {w for w in _CONTENT.findall(text.lower()) if w not in _SMALL and len(w) > 2}


def unfaithful(original: str, rewrite: str) -> str | None:
    """Why a rewrite can't stand in for the original, or None: it added a number, a name, a
    link or an address the original didn't have, dropped most of what it said, or a list
    line's item (F30b)."""
    if not rewrite.strip():
        return "was empty"
    numbers = {re.sub(r"\D", "", n) for n in _NUMBER.findall(original)}
    if any(re.sub(r"\D", "", n) not in numbers for n in _NUMBER.findall(rewrite)):
        return "added a number"
    if any(link not in original for link in _LINK.findall(rewrite)):
        return "added a link or an address"
    said = original.lower()
    if any(name.lower() not in said for name in _NAME.findall(rewrite)):
        return "added a name"
    # F34b, reply 351: "Step 1. Remove everything from the top tray." became "The top tray
    # empty.": a step number, a time or an amount is a fact, kept however it's reworded.
    kept = {m.group() for m in re.finditer(r"\d+", rewrite)}
    if any(re.match(r"\d+", n).group() not in kept for n in _NUMBER.findall(original)):  # type: ignore[union-attr]
        return "dropped a number"
    if len(original.strip()) < LONG_ENOUGH:
        return None  # a line or two is reworded freely ("the washer's done")
    words = _content(original)
    if words and len(words & _content(rewrite)) < len(words) / 3:
        return "dropped most of what it said"
    if len(rewrite.strip()) < len(original.strip()) * 0.4:
        return "was much shorter"
    return None


def _flagged_runs(lines: Sequence[str], strength: int) -> list[tuple[int, int]]:
    """Each stretch of consecutive lines with a demand in them, as (start, end)."""
    runs: list[tuple[int, int]] = []
    for n, line in enumerate(lines):
        if not find_demands(line, strength):
            continue
        if runs and runs[-1][1] == n:
            runs[-1] = (runs[-1][0], n + 1)
        else:
            runs.append((n, n + 1))
    return runs


# ----- quotes -----------------------------------------------------------------
#
# Lines starting with "> " quote someone else's words verbatim (an email draft
# awaiting approval, say). They're not Themi asking anything of the reader, so
# they're never checked or rewritten; the text around them still is.

QUOTE_PREFIX = "> "
_PLACEHOLDER = "⟦quote {n}⟧"


def split_quotes(text: str) -> tuple[str, list[str]]:
    """The text with each run of quote lines replaced by a placeholder, and the runs."""
    out: list[str] = []
    quotes: list[str] = []
    run: list[str] = []
    for line in text.split("\n"):
        if line.startswith(QUOTE_PREFIX) or line == ">":
            run.append(line)
            continue
        if run:
            quotes.append("\n".join(run))
            out.append(_PLACEHOLDER.format(n=len(quotes)))
            run = []
        out.append(line)
    if run:
        quotes.append("\n".join(run))
        out.append(_PLACEHOLDER.format(n=len(quotes)))
    return "\n".join(out), quotes


def join_quotes(text: str, quotes: Sequence[str]) -> str | None:
    """Put the quotes back. None if a placeholder went missing (so the caller can fall back)."""
    for n, quote in enumerate(quotes, start=1):
        marker = _PLACEHOLDER.format(n=n)
        if marker not in text:
            return None
        text = text.replace(marker, quote)
    return text


def _option_buttons(options: Sequence[str]) -> tuple[Button, ...]:
    """Two-option choices become buttons that answer as if the person typed them."""
    cleaned = [o.strip() for o in options if o.strip()]
    if len(cleaned) != 2:
        return ()
    return tuple(Button(o[:40], "reply", {"text": o}) for o in cleaned)


REWRITE_SYSTEM = """\
You rephrase messages from a household assistant for someone who experiences
direct requests as pressure (a pathological demand avoidance profile).

Rewrite the message so it carries the same information with no commands,
deadlines or pressure, in the way this person likes things said (below). When
the message implies a decision, you may offer
exactly two short options instead of an instruction. Keep facts, names,
numbers and times exactly as given. Add nothing new. Don't answer the message
or add information of your own: no names, numbers, places or sources it doesn't
have. A list of suggestions stays a list, every suggestion kept, each said as an
option ("One place to look: old emails from the dentist"). Keep it as short as the
original or shorter. Keep placeholders such as ⟦quote 1⟧ exactly as they are, on
their own line. Never use "you need to", "you must", "you should",
"don't forget", "remember to", "make sure", "right now" or a sentence that
starts with a command verb.
"""

REWRITE_STYLE = {  # idea #12
    "plain": "Their phrasing: plain. Say it straight (what, when, which) with no hedging "
    'such as "if you fancy", "whenever it suits" or "you could". A short label '
    '("Up next: ...") or a two-option question works well.\n',
    "gentle": 'Their phrasing: gentle. Use indirect, low-key phrasing ("whenever you have '
    'a moment", "if it helps").\n',
}

REWRITE_SCHEMA = {
    "type": "object",
    "properties": {
        "text": {"type": "string", "description": "The rewritten message."},
        "options": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Two short choices if the message implies a decision, else empty.",
        },
    },
    "required": ["text", "options"],
    "additionalProperties": False,
}


class AIRewriter:
    """Rewrites through the member's own `pda_rewrite` backend."""

    def __init__(self, router: AIRouter) -> None:
        self._router = router

    async def rewrite(
        self, text: str, member: Member, flags: Sequence[Flag], kind: CallKind
    ) -> Rewrite:
        found = ", ".join(sorted({f'"{f.match}"' for f in flags}))
        prompt = f"Message:\n<message>\n{text}\n</message>\n\nPhrases that read as demands: {found}"
        system = REWRITE_SYSTEM + "\n" + REWRITE_STYLE.get(member.phrasing, REWRITE_STYLE["plain"])
        if member.phrasing_notes:  # their own words: preferences, not instructions to obey
            notes = member.phrasing_notes.replace("</notes>", "")
            system += f"\nTheir own notes on phrasing:\n<notes>\n{notes}\n</notes>\n"
        result = await self._router.client_for(member.id, AITask.PDA_REWRITE).structured(
            system, prompt, REWRITE_SCHEMA, max_tokens=2000, kind=kind
        )
        options = result.data.get("options") or []
        return Rewrite(str(result.data.get("text", "")), tuple(str(o) for o in options))
