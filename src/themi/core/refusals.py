"""F81b (F80h's baseline, "tomorrow's plan"): a refused call this turn that nothing later
put right. The drop-off was refused, never sent again, and the reply was only the other
calls' lines, so it looked done. Each refusal is looked at by call, not by tool name: one
is put right when a later call that went through names the same thing."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from themi.core.wording import name_key

# The argument that names what a call is about, first found.
SUBJECT_ARGS = ("title", "name", "event", "item", "items", "text")
WENT_THROUGH = ("ok", "declined", "asked")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
NOT_DONE = "Not done: {subject}"
# A refusal's words for the model, not for them: the line then names only what wasn't done.
FOR_THE_MODEL = re.compile(
    r"[_=]|\b(?:send|use|call|ask them|leave start|tool|argument)s?\b", re.IGNORECASE
)
REFUSED_NOTE = (
    "(Themi's note: these didn't go through:\n{lines}\nSend each again as its refusal says, "
    "or tell them what's needed. Don't call anything else.)"
)


@dataclass(frozen=True)
class Refusal:
    tool: str
    subject: str
    why: str  # the refusal's first sentence


def subject_of(args: dict[str, Any]) -> str:
    for key in SUBJECT_ARGS:
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
        if isinstance(value, list) and value:
            names = [v if isinstance(v, str) else str(v.get("name", "")) for v in value]
            named = ", ".join(n for n in names if n.strip())
            if named:
                return named
    return ""


def _words(text: str) -> set[str]:
    return {w for w in name_key(text).split() if len(w) > 2}


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def _names(want: set[str], args: dict[str, Any]) -> bool:
    """A later call names it: half its words or more are in that call's arguments."""
    said = _words(" ".join(_strings(args)))
    return bool(want) and 2 * len(want & said) >= len(want)


def first_sentence(text: str) -> str:
    line = " ".join(text.split())
    return _SENTENCE.split(line, maxsplit=1)[0][:200]


def open_refusals(
    calls: Sequence[tuple[str, str, str]], arguments: Sequence[dict[str, Any]]
) -> list[Refusal]:
    """The refused calls this turn that no later call put right, once each."""
    found: dict[str, Refusal] = {}
    for i, (tool, outcome, content) in enumerate(calls):
        if outcome != "failed" or i >= len(arguments):
            continue
        subject = subject_of(arguments[i])
        want = _words(subject)
        if not want:
            continue  # nothing to name it by: the turn's other checks say it
        if any(  # it names the same thing, or is the tool the refusal pointed to
            o in WENT_THROUGH
            and (_names(want, arguments[j]) or (later != tool and later in content))
            for j, (later, o, _) in enumerate(calls[i + 1 :], start=i + 1)
            if j < len(arguments)
        ):
            continue
        found.setdefault(name_key(subject), Refusal(tool, subject, first_sentence(content)))
    return list(found.values())


def refused_note(refusals: Sequence[Refusal]) -> str:
    lines = "\n".join(f'- {r.tool} "{r.subject}": {r.why}' for r in refusals)
    return REFUSED_NOTE.format(lines=lines)


def unsaid(refusals: Sequence[Refusal], reply: str) -> list[Refusal]:
    """The refusals this reply doesn't name, in its own words."""
    return [r for r in refusals if not _names(_words(r.subject), {"reply": reply})]


def with_not_done(reply: str, refusals: Sequence[Refusal]) -> str:
    """The reply, with a line for each refusal it doesn't name already."""
    lines = [
        NOT_DONE.format(subject=r.subject)
        + (f": {r.why}" if r.why and not FOR_THE_MODEL.search(r.why) else ".")
        for r in unsaid(refusals, reply)
    ]
    if not lines:
        return reply
    return "\n".join([reply, *lines]) if reply else "\n".join(lines)


def with_confirmed(reply: str, confirmed: Sequence[tuple[str, str]]) -> str:
    """F81d (F80h's second run: the chips and salsa, the folding chairs and the cat-carrier
    reminder went through and weren't said): each change's own line that the reply doesn't
    name, after it. A bare "Done." gives way to them."""
    lines: list[str] = []
    for subject, line in confirmed:
        want = _words(subject) or _words(line)
        if not _names(want, {"reply": "\n".join([reply, *lines])}):
            lines.append(line)
    if not lines:
        return reply
    rest = "" if reply.strip() in ("", "Done.") else reply
    return "\n".join([rest, *lines]) if rest else "\n".join(lines)
