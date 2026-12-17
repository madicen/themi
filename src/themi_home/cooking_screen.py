"""The cook screen on /session (CK1): the cooking session as the page draws it.

There is no second session engine: `Cooking` (RC3a-c) is the one source of state, and the
chat's step card and this screen are two views of it. `state` is what the page shows, as
JSON, shaped like `BodyDouble.state` with `kind: "cooking"`; `act` is a tap on the page,
which calls the same methods the chat's buttons call and then redraws the chat's card.
Nothing about energy is ever in it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.body_double_scene import CHEER_FOR, pick_cooking_state
from themi_home.cooking_links import MORE, shown
from themi_home.cooking_notes_wrap import NOTE_TAPS
from themi_home.cooking_timers import PRESETS
from themi_home.cooking_wrap import WRAP_TAPS
from themi_home.gram_weights import GramWeights
from themi_home.quantities import AMOUNT, BRACKET, LEADING_WORDS, NeedsYield, fraction, scale_for

if TYPE_CHECKING:
    from themi_home.cooking import Cooking, Session
    from themi_home.recipes import Recipe

log = logging.getLogger(__name__)

FIRED_SHOWN = timedelta(hours=2)  # a fired timer nobody tapped stays this long at most
MOVES = ("next", "back", "skip", "stop", "finish", "anyway")
TIMER_TAPS = ("timer_add", "timer_cancel", "timer_clear", "timers_keep", "timers_cancel")
OVEN_OFF_TAPS = ("oven_off", "oven_leave")  # OV6: "Turn the oven off too?"
AFTER_END = (*TIMER_TAPS, *WRAP_TAPS, *OVEN_OFF_TAPS)  # what an ended session's screen can do
OPTIONAL = re.compile(
    r"\b(?:optional|if (?:you['\u2019]d like|you like|you want|desired|using|wanted))\b",
    re.IGNORECASE,
)  # CK7: a step that can be left out
SCALES = (("½", "half", 0.5), ("1\u00d7", "", 1.0), ("2\u00d7", "double", 2.0))  # CK2's switcher
LINES = 3  # timers on the screen before "2 more"; one that ended always shows
HEADLINE_MAX = 140  # characters (CK16: a long one is set smaller); longer, all of it is


@dataclass(frozen=True)
class Tapped:
    """What a tap did: `ok` (False: nothing, it was stale or not theirs), and a line the
    screen says once ("Now for 6.")."""

    ok: bool
    said: str = ""

    def __bool__(self) -> bool:
        return self.ok


def session_for(cooking: Cooking, member: Member) -> Session | None:
    """Their own open session, or the family group's (open to either partner)."""
    return cooking.current(member) or cooking.current(member, in_group=True)


def recipe_night(cooking: Cooking, session: Session) -> str:
    """KS8: who it's cooked with on her recipe night ("Allie"), or ""."""
    school = cooking.services.maybe(keys.school_jobs)
    night = school.recipe_night if school is not None else None
    return night.names(session) if night is not None else ""


def her_dinner(cooking: Cooking, session: Session) -> bool:
    """KT7: on her night, the dish she picked herself ("Allie's dinner night")."""
    school = cooking.services.maybe(keys.school_jobs)
    night = school.recipe_night if school is not None else None
    return night is not None and night.dinner_night(session)


def may_tap(session: Session, member: Member) -> bool:
    return session.member_id == member.id or session.in_group


def still_shown(cooking: Cooking, session: Session) -> bool:
    """An ended session stays on the screen while it has timers to show (kept ones, until
    they fire and are tapped), a wrap-up offer not yet answered (CK6), or the oven it
    started still on and not asked about yet (OV6)."""
    from themi_home.cooking_oven import off_question
    from themi_home.cooking_wrap import offer

    recipe = cooking.recipes.get(session.recipe_id)
    return (
        bool(timers(cooking, session))
        or (recipe is not None and offer(cooking, session, recipe) is not None)
        or bool(off_question(cooking, session))
    )


def state(cooking: Cooking, member: Member) -> dict[str, Any]:
    now = clock.now()
    session = session_for(cooking, member)
    if session is None:
        ended = cooking.recent_ended(member)
        session = ended if ended is not None and still_shown(cooking, ended) else None
    if session is None:
        return {"active": False, "now": to_utc_iso(now)}
    recipe = cooking.recipes.get(session.recipe_id)
    if recipe is None:
        return {"active": False, "now": to_utc_iso(now)}
    return draw(cooking, session, recipe, member)


def draw(cooking: Cooking, session: Session, recipe: Recipe, viewer: Member) -> dict[str, Any]:
    from themi_home.cooking import step_parts

    now = clock.now()
    parts = step_parts(recipe)
    prefs = cooking.preferences(viewer.id)
    # CK7: a low level at the start leans the screen lighter. Only the effects are in the
    # state, never why.
    lighter = session.energy_at_start == "low"
    with_her = recipe_night(cooking, session)  # KS8: "Allie", on her recipe night
    out: dict[str, Any] = {
        "active": True,
        "kind": "cooking",
        "id": session.id,
        "seq": session.seq,
        "now": to_utc_iso(now),
        "phase": session.phase,
        "recipe": recipe.name,
        "section": recipe.subsection or recipe.section,  # CK12: the header's quiet line
        "step_total": len(recipe.steps),
        "heading": cooking.heading(session, recipe),
        **({"with_her": with_her} if with_her else {}),  # only then: else as it was
        **({"her_dinner": True} if with_her and her_dinner(cooking, session) else {}),  # KT7
        "scale_words": scale_words(session.scale_said, session.scale),
        "scales": scales(session, recipe),
        "group": session.in_group,
        "line": session.line,
        "step": None,
        "ahead": [],
        "gather": [],
        "prep": [],
        "step_oven": [],  # F45f: [Preheat] on a step that is the preheat
        "offers": [],
        "more_offers": [],  # F101h: past three, under "More timers"
        "view": {
            "text_size": prefs.cooking_text_size,
            "theme": prefs.cooking_theme,
            "steps_view": prefs.cooking_steps_view,
            "voice": prefs.cooking_voice,  # CK8: push-to-talk turned on
        },
        "skip_checklist": lighter and session.phase == "gather",
        "steps": [],
        "rail": [],
        "next_title": "",
        "last_time": [],  # CF6: notes still waiting from an earlier cook, on this step
    }
    if session.phase == "ready":
        out["ahead"] = [
            {"n": n, "text": a["text"], "overnight": bool(a["overnight"]),
             "done": bool(a.get("done"))}
            for n, a in enumerate(session.ahead)
        ]  # fmt: skip
    elif session.phase == "gather":
        from themi_home.cooking_wrap import might_be_out

        lines = cooking.lines(session, recipe)
        out_now = might_be_out(cooking, recipe)  # CK6
        items = cooking.groceries.known(recipe)
        if recipe.tools:  # RC8c: what to have out, apart from what it uses
            out["tools"] = list(recipe.tools)
        out["gather"] = [
            {"n": n, "line": line, "group": source.group, "ticked": n in session.gathered,
             "maybe_out": n in out_now, "item": items[n].item if n < len(items) else ""}
            for n, (line, source) in enumerate(zip(lines, recipe.ingredients, strict=False))
        ]  # fmt: skip
    elif session.phase == "prep":
        shown_prep = cooking.prep_lines(session, recipe, viewer)  # F45b: with amounts
        out["prep"] = [
            {"n": n, "text": shown_prep[n], "done": bool(job.get("done"))}
            for n, job in enumerate(session.prep)
        ]
    elif session.phase == "cook" and parts:
        n = min(session.step, len(parts) - 1)
        part = parts[n]
        titles = cooking.titles.titles(recipe)  # CK12
        here = step_index(part.label)
        headline, rest = split_headline(part.text)
        out["step"] = {
            "index": n,
            "label": part.label,
            "text": part.text,
            "headline": headline,
            "rest": rest,
            "title": titles[here] if here < len(titles) else "",
            "group": part.group,
            "words": f"Step {part.label} of {len(recipe.steps)}",
            "first": n == 0,
            "last": n >= len(parts) - 1,
            "folded": lighter and bool(OPTIONAL.search(part.text)),
        }
        if part.note:  # F101h
            out["step"]["note"] = part.note
        kid_steps = cooking.services.maybe(keys.kid_steps)  # KL7: a step tagged as hers
        hers = kid_steps.for_step(recipe, here, with_her) if kid_steps is not None else ""
        if hers:  # only then: an untagged step's state is as it was
            out["step"]["kid"] = hers
        if prefs.cooking_steps_view == "all":
            out["steps"] = [
                {"label": p.label, "text": p.text, "current": i == n,
                 "done": i < n, "folded": lighter and i != n and bool(OPTIONAL.search(p.text))}
                for i, p in enumerate(parts)
            ]  # fmt: skip
        out["amounts"] = amounts(cooking, session, recipe, part.label, viewer)
        from themi_home.cooking_notes_wrap import last_time

        out["last_time"] = last_time(cooking, session, recipe, part.text, here)
        if cooking.timers is not None:
            from themi_home.cooking_timers import PER_STEP, step_durations

            offers = [
                {"label": f"Timer {found.said}", "minutes": found.minutes, "step": part.label}
                for found in step_durations(cooking.db, recipe, part)
                if not found.reminder
            ]
            out["offers"], out["more_offers"] = offers[:PER_STEP], offers[PER_STEP:]  # F101h
    if session.ended_at is None:  # CK17
        out["rail"] = rail(cooking, session, recipe)
        out["every_step"] = every_step(session, recipe)
        out["next_title"] = next_title(session, recipe, out["rail"])
    from themi_home.cooking_ahead import look_ahead, strip

    out["strip"] = (
        strip(cooking, session, recipe, must_only=lighter) if session.ended_at is None else None
    )
    from themi_home import cooking_oven  # OV4: the oven, when it's linked
    from themi_home.cooking import oven_parts

    if out["strip"] is not None and out["strip"]["kind"] == "offer":
        heat = cooking_oven.preheat_buttons(cooking, recipe, out["strip"]["key"])
        if heat:  # without an oven, the strip is as it was
            out["strip"]["oven"], out["strip"]["at"] = heat, cooking_oven.drawn_at()
    if session.phase == "ready":  # F45f (bug #215): the first list's preheat, with buttons
        heat_key = next((a.key for a in look_ahead(recipe) if a.kind == "preheat"), "")
        for item in out["ahead"]:
            if heat_key and item["text"].startswith("preheat"):
                item["oven"] = cooking_oven.preheat_buttons(cooking, recipe, heat_key)
    elif session.phase == "cook" and parts and not cooking_oven.started_here(cooking, session):
        n = min(session.step, len(parts) - 1)
        if n in oven_parts(recipe):  # F49d: a preheat, or with none, the step that bakes
            out["step_oven"] = cooking_oven.preheat_buttons(cooking, recipe, f"preheat:{n}")
    out["oven_at"] = cooking_oven.drawn_at()
    out["ovens"] = cooking_oven.oven_lines(cooking, session) if session.ended_at is None else []
    out["oven_off"] = cooking_oven.off_question(cooking, session)  # OV6
    proofing = cooking_oven.proof_offer(cooking, session, recipe)  # OV7
    out["proof"] = {**proofing, "at": cooking_oven.drawn_at()} if proofing else None
    if cooking_oven.has_timer(cooking):  # OV5: a step's timer can be the oven's too
        for key in ("offers", "more_offers"):
            out[key] = [{**o, "oven": True} for o in out[key]]
    out["timers"] = timers(cooking, session)
    out["timers_shown"] = max(LINES, sum(1 for t in out["timers"] if t["fired"]))  # CK18
    out["going"] = going(cooking, session, recipe)  # F64e/F64f: the recipes on the go
    out["oven_timer"] = cooking_oven.has_timer(cooking)  # F59h: any timer can be the oven's
    if out["oven_timer"]:
        for timer in out["timers"]:
            timer["oven"] = cooking_oven.followed(cooking, timer["id"])
    running = [t for t in out["timers"] if not t["fired"]]
    out["ended"] = session.ended_at is not None
    out["outcome"] = session.outcome or ""
    out["ask_timers"] = out["ended"] and bool(running) and "timers" not in session.wrap
    from themi_home.cooking_wrap import offer

    out["wrap"] = offer(cooking, session, recipe) if out["ended"] else None
    if out["wrap"] is not None and out["wrap"]["kind"] == "note":  # CF5: the owner decides
        out["wrap"] = {**out["wrap"], "can_decide": viewer.id == session.member_id}
    out["soonest"] = running[0]["ends_at"] if running else ""
    out["presets"] = list(PRESETS)
    out["chime_volume"] = cooking.preferences(viewer.id).cooking_chime_volume
    out["buttons"] = buttons(session, recipe, back=cooking.can_go_back(session))
    for button in out["buttons"]:  # CK16: the main move says where it goes
        if button["action"] == "next" and out["next_title"]:
            button["words"] = f"Next: {out['next_title']}"
    out["scene"] = pick_cooking_state(
        now=now,
        timer_running=bool(running),
        cheer_until=session.ended_at + CHEER_FOR
        if session.ended_at is not None and session.outcome == "finished"
        else None,
    )  # CK5: the chameleon
    out["chat"] = cooking.page_chat(session)
    out["notes"] = notes_state(cooking, session)  # CF2
    out["music"] = music(cooking, session, viewer)
    out["meta"] = meta(out)
    out["batch"] = batch(out)
    out["drawn"] = drawn(out)
    for timer in out["timers"]:  # the count before the page's script runs: not in `drawn`
        left = seconds_left(timer["ends_at"])
        timer["text"] = span(left)
        timer["of"] = span(timer["seconds"])
    return out


def notes_state(cooking: Cooking, session: Session) -> dict[str, Any]:
    """CF2: the [Note] sheet's chips, how many notes this session has, and on which lines."""
    from themi_home.cooking_notes import CHIPS, LINE_CHIPS

    if cooking.notes is None:
        return {"on": False, "count": 0, "chips": [], "line_chips": [], "lines": []}
    left = cooking.notes.for_session(session.id)
    return {
        "on": session.ended_at is None,
        "count": len(left),
        "lines": sorted({n.line for n in left if n.line is not None}),  # CK19: a lit pencil
        "chips": list(CHIPS),
        "line_chips": list(LINE_CHIPS),
    }


def rail(cooking: Cooking, session: Session, recipe: Recipe) -> list[dict[str, Any]]:
    """CK17: everything there is to do, in order: what comes first, Gather, Prep, then a pill
    for each step, with where they are and the move that goes there."""
    from themi_home.cooking import step_parts

    stages = []
    if session.ahead:
        heat = any(a["text"].startswith("preheat") for a in session.ahead)
        stages.append(("ready", "Preheat" if heat else "First"))
    stages.append(("gather", "Gather"))
    if not cooking.no_prep(session, recipe):
        stages.append(("prep", "Prep"))
    pills: list[dict[str, Any]] = [
        {"n": 0, "title": title, "move": "stage", "to": stage, "current": session.phase == stage}
        for stage, title in stages
    ]
    parts = step_parts(recipe)
    here = -1
    if session.phase == "cook" and parts:
        here = step_index(parts[min(session.step, len(parts) - 1)].label)
    pills += [
        {"n": i + 1, "title": title, "move": "goto", "to": str(i + 1), "current": i == here}
        for i, title in enumerate(cooking.titles.titles(recipe))
    ]
    at = next((i for i, pill in enumerate(pills) if pill["current"]), -1)
    return [{**pill, "done": i < at} for i, pill in enumerate(pills)]


def every_step(session: Session, recipe: Recipe) -> list[dict[str, Any]]:
    """CK17: the All steps sheet: each step's words, its halves together."""
    from themi_home.cooking import step_parts

    parts = step_parts(recipe)
    at = min(session.step, len(parts) - 1) if session.phase == "cook" else -1
    steps: list[dict[str, Any]] = []
    for i, part in enumerate(parts):
        n = step_index(part.label) + 1
        if not steps or steps[-1]["n"] != n:
            steps.append({"n": n, "group": part.group, "parts": []})
        steps[-1]["parts"].append(
            {"label": part.label, "text": part.text, "current": i == at, "done": i < at}
        )
    return steps


def next_title(session: Session, recipe: Recipe, pills: list[dict[str, Any]]) -> str:
    """Where the main move goes: the next pill's title, or a split step's other half."""
    from themi_home.cooking import step_parts

    parts = step_parts(recipe)
    if session.phase == "cook" and session.step + 1 < len(parts):
        nxt = parts[session.step + 1].label
        if step_index(nxt) == step_index(parts[session.step].label):
            return f"step {nxt}"
    at = next((i for i, pill in enumerate(pills) if pill["current"]), len(pills))
    return pills[at + 1]["title"] if at + 1 < len(pills) else ""


def batch(out: dict[str, Any]) -> str:
    """CK16: how much is being made, beside the recipe's name: "For 4", "Double", "As written"."""
    words = out["scale_words"] or (f"for {out['scales']['for']}" if out["scales"]["for"] else "")
    return words[:1].upper() + words[1:] if words else "As written"


def meta(out: dict[str, Any]) -> str:
    """CK12: a quiet line about the recipe: "for 4 · 6 steps · Dinner"."""
    batch = out["scale_words"] or (f"for {out['scales']['for']}" if out["scales"]["for"] else "")
    total = out["step_total"]
    count = f"{total} step{'' if total == 1 else 's'}" if total else ""
    return " \u00b7 ".join(part for part in (batch, count, out["section"]) if part)


def step_index(label: str) -> int:
    """The recipe step (0-based) a part's label is from: "3" and "3b" are step 3."""
    found = re.match(r"\d+", label)
    return int(found.group()) - 1 if found else 0


def amounts(
    cooking: Cooking, session: Session, recipe: Recipe, label: str, viewer: Member
) -> dict[str, Any]:
    """CK2: the lines this step uses, at the session's scale, and every line for the
    drawer, grouped as the recipe groups them. Used lines are marked."""
    units = cooking.preferences(viewer.id).cooking_units
    weights = cooking.services.maybe(GramWeights)  # GW2: grams from the weights guide
    scaled = cooking.lines(session, recipe)
    links = cooking.links.links(recipe, cooking.groceries.known(recipe))

    def line(n: int) -> dict[str, Any]:
        text = shown(scaled[n], units, weights, viewer.id)
        name, amount = name_and_amount(text)
        return {"n": n, "line": text, "name": name, "amount": amount, "used": n in session.used}

    groups: list[dict[str, Any]] = []
    for n, source in enumerate(recipe.ingredients):
        if not groups or groups[-1]["group"] != source.group:
            groups.append({"group": source.group, "lines": []})
        groups[-1]["lines"].append(line(n))
    uses = [line(n) for n in links.get(step_index(label), []) if n < len(scaled)]
    added = sum(1 for a in uses if a["used"])  # CK12: "2 of 5 added"
    return {"uses": uses, "groups": groups, "units": units, "added": added, "total": len(uses)}


def name_and_amount(line: str) -> tuple[str, str]:
    """CK12: "2 cloves garlic, minced" as ("Garlic, minced", "2 cloves"), for the ingredient
    card's two columns. A line with no amount up front is all name."""
    prefix = LEADING_WORDS.match(line)
    start = prefix.end() if prefix else 0
    found = AMOUNT.match(line, start)
    if found is None:
        return line, ""
    end = found.end()
    bracket = BRACKET.match(line, end)
    if bracket is not None:
        end = bracket.end()
    while more := MORE.match(line, end):  # "1 Tbsp + 1 tsp": one amount
        end = more.end()
        if bracket := BRACKET.match(line, end):  # "1 ¼ Cups + 2 Tbsp (170g)" (F49c)
            end = bracket.end()
    name = (line[:start] + line[end:]).strip(" ,;:-")
    name = re.sub(r"^of\s+", "", name, flags=re.IGNORECASE)
    if not name:
        return line, ""
    return name[:1].upper() + name[1:], line[start:end].strip()


def split_headline(text: str) -> tuple[str, str]:
    """CK12: the step's first sentence, set large, and the rest under it, words unchanged.
    One sentence, or a first one too long to read as a headline: all of it is the headline."""
    from themi_home.cooking import SENTENCE

    first, *more = SENTENCE.split(text.strip(), maxsplit=1)
    if not more or len(first) > HEADLINE_MAX:
        return text.strip(), ""
    return first, more[0]


def scale_words(said: str, factor: float) -> str:
    """How the screen names the batch: "for 6", "half", "double", "1.5 times"; "" as written."""
    found = re.match(r"^for (\d+)", said.strip().lower())
    if found:
        return f"for {found.group(1)}"
    names = {1.0: "", 0.5: "half", 2.0: "double", 3.0: "triple"}
    return names.get(factor, f"{fraction(factor)}\u00d7")


def scales(session: Session, recipe: Recipe) -> dict[str, Any]:
    """CK2: the scale switcher: ½, 1, 2, and "for N" (when the recipe says how many)."""
    chosen = session.scale_said.strip().lower().startswith("for ")
    return {
        "options": [
            {"label": label, "said": said, "on": not chosen and abs(session.scale - f) < 1e-9}
            for label, said, f in SCALES
        ],
        "makes": recipe.makes,
        "for": round(session.scale * recipe.makes) if recipe.makes else None,
        "chosen_for": chosen,
    }


def now_words(said: str, factor: float) -> str:
    words = scale_words(said, factor)
    if not words:
        return "Now as written."
    if words.startswith("for "):
        return f"Now {words}."
    return f"Now {words} the recipe." if words in ("half", "double", "triple") else f"Now {words}."


def music(cooking: Cooking, session: Session, viewer: Member) -> dict[str, Any] | None:
    """CK5: the body double page's music, with BD5c's suggestion for cooking."""
    from themi_home import keys
    from themi_home.body_double_music import DEFAULTS, LOOPS
    from themi_home.music import choices, shuffled
    from themi_home.music_mix import MUSICAL

    bd = cooking.services.maybe(keys.body_double)
    if bd is None:
        return None
    found = dict(bd.music_state(viewer))
    usual = DEFAULTS["cooking"].removeprefix("builtin:")
    name = LOOPS[found["sound"]].name
    found["offer"] = (
        f"Some {name.lower()} while you cook?" if found["sound"] == usual
        else f"{name} again, like last time?"
    )  # fmt: skip
    found["spotify"] = choices(cooking.playlists.get(session.id, []))  # liked songs first
    found["spotify_shuffle"] = shuffled(cooking.services.store, viewer)  # F47a
    found["mixes"] = cooking.mixes.kept(session.recipe_id)  # CK15b: made for this recipe
    found["musical"] = list(MUSICAL)  # the kinds a mix can be made for
    return found


def going(cooking: Cooking, session: Session, recipe: Recipe) -> list[dict[str, Any]]:
    """F64f: with two or more recipes on the go, a chip each (the one shown marked): its
    name, where it is ("4/15") and its soonest timer. A tap brings it to the front."""
    if session.in_group or session.ended_at is not None:
        return []
    sessions = cooking.open_sessions(cooking.owner(session))
    if len(sessions) < 2:
        return []
    chips = []
    for s in sessions:
        r = recipe if s.id == session.id else cooking.recipes.get(s.recipe_id)
        if r is None:
            continue
        where = f"{step_label(s, r)}/{len(r.steps)}" if s.phase == "cook" else cooking.where(s)
        soonest = cooking.db.scalar(
            "SELECT MIN(ends_at) FROM cooking_timers WHERE session_id = ? AND fired_at IS NULL "
            "AND cancelled_at IS NULL",
            (s.id,),
        )
        chips.append({"id": s.id, "seq": s.seq, "name": r.name, "where": where,
                      "front": s.id == session.id, "ends_at": soonest or ""})  # fmt: skip
    return chips


def timers(cooking: Cooking, session: Session) -> list[dict[str, Any]]:
    """The owner's timers: running, or fired and not yet tapped on the screen. F64f: with
    several recipes' timers, each says its recipe; one gone off for a recipe set aside has
    `go`, the button that brings it to the front."""
    if cooking.timers is None:
        return []
    since = to_utc_iso(clock.now() - FIRED_SHOWN)
    rows = cooking.db.query(
        "SELECT * FROM cooking_timers WHERE member_id = ? AND cancelled_at IS NULL "
        "AND cleared_at IS NULL AND (fired_at IS NULL OR fired_at > ?) "
        "ORDER BY fired_at IS NULL, ends_at",
        (session.member_id, since),
    )
    several = len({row["session_id"] for row in rows}) > 1
    out = []
    for row in rows:
        label = row["label"] or f"Step {row['step']}"
        go = None
        if row["session_id"] and row["session_id"] != session.id and row["fired_at"]:
            other = cooking.get(row["session_id"])
            if other is not None and other.ended_at is None:
                go = {"id": other.id, "seq": other.seq, "name": row["recipe"]}
        out.append({
            "id": row["id"],
            "label": f"{row['recipe']}: {label}" if several and row["step"] else label,
            "ends_at": row["ends_at"],
            "fired": row["fired_at"] is not None,
            "seconds": round(float(row["minutes"]) * 60),  # CK12: "of 8:00", and the bar
            "go": go,
        })  # fmt: skip
    return out


def buttons(session: Session, recipe: Recipe, *, back: bool) -> list[dict[str, str]]:
    """The moves in the dock: Back, and one main move that says where it goes (`words`)."""
    from themi_home.cooking import step_parts

    if session.ended_at is not None or session.phase == "done":
        return []
    out = [{"label": "Back", "action": "back"}] if back else []
    if session.phase == "ready" and any(a["overnight"] for a in session.ahead):
        return [{"label": "Cook anyway", "action": "anyway"},
                {"label": "Remind me tomorrow", "action": "tomorrow"}]  # fmt: skip
    if session.phase == "gather" and session.energy_at_start == "low":
        out.append({"label": "Skip the checklist", "action": "skip"})  # CK7: optional today
    if session.phase == "cook" and session.step >= len(step_parts(recipe)) - 1:
        out.append({"label": "All done", "action": "finish"})
    else:
        out.append({"label": "Next", "action": "next"})
    return out


UNDRAWN = ("now", "drawn", "scene", "chat", "music", "line")  # the company bar's, kept live


def drawn(out: dict[str, Any]) -> str:
    """A short fingerprint of what the regions show (not the clock), so the page redraws
    them only when something changed: a move, or a timer firing between moves. The company
    bar (the scene, Themi's line, music, Ask Themi) isn't redrawn: its music keeps playing."""
    from themi_home.cooking_oven import redraw_mark

    shown = {k: v for k, v in out.items() if k not in UNDRAWN}
    # the oven buttons' "drawn at" stamps, to the redraw they need, not to the second
    shown["oven_at"] = redraw_mark(shown.get("oven_at") or "")
    for region in ("strip", "proof"):
        if isinstance(shown.get(region), dict) and "at" in shown[region]:
            shown[region] = {**shown[region], "at": redraw_mark(shown[region]["at"])}
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:12]


async def act(
    cooking: Cooking, member: Member, session_id: int, action: str, seq: int, form: dict[str, Any]
) -> Tapped:
    """A tap on the cook screen. Not ok (and nothing done) when the session isn't theirs,
    has ended, or the tap came from an older screen than the session's `seq`."""
    session = cooking.get(session_id)
    over = session is not None and session.ended_at is not None and action not in AFTER_END
    if session is None or over or not may_tap(session, member):
        log.info("Cook screen tap %r on session %s refused: not theirs or over",
                 action, session_id)  # fmt: skip
        return Tapped(False)
    if action in ("note", "line_note") and session.ended_at is None:
        return note_tap(cooking, session, member, action, form)  # CF2: never lost to `seq`
    if seq != session.seq:
        log.info("Cook screen tap %r on session %s refused: seq %s, now %s",
                 action, session_id, seq, session.seq)  # fmt: skip
        return Tapped(False)
    recipe = cooking.recipes.get(session.recipe_id)
    if recipe is None:
        return Tapped(False)
    log.info("Cook screen tap %r on session %s", action, session_id)
    said = ""
    if action == "front":  # F64f: a chip, or a timer's [Go to …]: that recipe to the front
        if session.ended_at is not None or session.in_group:
            return Tapped(False)
        await cooking.switch(session, in_place=True)  # F65f: nothing new in the chat
        return Tapped(True)
    if action in TIMER_TAPS:
        tapped = timer_tap(cooking, session, action, form)
        moved = tapped and action != "timer_clear" and cooking.timers is not None
        if moved and await cooking.timers.changed():  # type: ignore[union-attr]  # F45f
            words = "Timer cancelled" if "cancel" in action else "More time"
            return Tapped(True, f"{words}, and the oven's too.")
        return Tapped(tapped)
    if action in NOTE_TAPS:  # CF5: a note at wrap-up, decided by the session's owner
        from themi_home import cooking_notes_wrap

        done, said = await cooking_notes_wrap.tap(cooking, session, member, action, form)
        return Tapped(done, said)
    if action in WRAP_TAPS:
        from themi_home import cooking_wrap

        done, said = await cooking_wrap.tap(cooking, session, recipe, action, form)
        return Tapped(done, said)
    if action in ("out_groceries", "out_swap"):  # CK6: a "might be out" line
        from themi_home import cooking_wrap

        n = _int(form.get("n"))
        items = cooking.groceries.known(recipe)
        if session.phase != "gather" or n not in cooking_wrap.might_be_out(cooking, recipe):
            return Tapped(False)
        if action == "out_groceries":
            return Tapped(True, await cooking_wrap.to_groceries(cooking, member, items[n].item))
        session.wrap["swap"] = items[n].item
        cooking.save_wrap(session)
        return Tapped(True, cooking_wrap.swap_question(items[n].item, recipe))
    if action == "scale":
        return await rescale(cooking, session, recipe, form)
    if action == "oven_proof":  # OV7: [Proof in the oven] on a rising step
        from themi_home import cooking_oven

        proofed = await cooking_oven.proof(cooking, member, session, recipe, form)
        if proofed is None:
            return Tapped(False)
        if proofed.ok:
            await cooking.show(session)
        return Tapped(proofed.ok, proofed.words)
    if action in OVEN_OFF_TAPS:  # OV6: the ending's "Turn the oven off too?"
        from themi_home import cooking_oven

        said = await cooking_oven.answer_off(cooking, member, session, action == "oven_off")
        return Tapped(bool(said), said)
    if action == "oven_stop":  # CK18: [Turn off] on an oven's line
        from themi_home import cooking_oven

        said = await cooking_oven.turn_off(cooking, member, session, str(form.get("oven", "")))
        cooking.bump(session)
        return Tapped(bool(said), said)
    if action == "oven_timer" and cooking.timers is not None:  # OV5: Themi's and the oven's
        from themi_home import cooking_oven

        owner = cooking.owner(session)
        if str(form.get("timer", "")).isdigit():  # F59h: a timer already running
            timer_id = int(str(form["timer"]))
            mine = cooking.db.scalar(
                "SELECT COUNT(*) FROM cooking_timers WHERE id = ? AND member_id = ? "
                "AND cancelled_at IS NULL AND fired_at IS NULL",
                (timer_id, owner.id),
            )
            if not mine:
                return Tapped(False)
            said = await cooking_oven.oven_timer(cooking, member, timer_id, fresh=False)
            await cooking.show(session)
            return Tapped(True, said)
        minutes = _float(form.get("minutes"))
        if not 0 < minutes < 8 * 60:
            return Tapped(False)
        step = str(form.get("step", "")) or step_label(session, recipe)
        timer_id, _ = cooking.timers.begin(owner, session, recipe, step, minutes)
        said = await cooking_oven.oven_timer(cooking, member, timer_id)
        await cooking.show(session)
        return Tapped(True, said)
    if action == "oven_heat":  # OV4: [Preheat] on the look-ahead strip
        from themi_home import cooking_oven
        from themi_home.cooking_ahead import answer

        heated = await cooking_oven.preheat(cooking, member, session, form)
        if heated is None:
            return Tapped(False)
        if heated.ok and str(form.get("key", "")):
            answer(session, str(form["key"]), "done")
            if str(form.get("ahead", "")).isdigit():  # F45f: the first list's line, ticked
                tick(session, "ahead", int(str(form["ahead"])), True)
            cooking.save(session)
        return Tapped(heated.ok, heated.words)
    if action in ("ahead_done", "ahead_later"):  # CK4: the look-ahead strip
        from themi_home.cooking_ahead import answer

        if not answer(session, str(form.get("key", "")), action.removeprefix("ahead_")):
            return Tapped(False)
        cooking.save(session)
        return Tapped(True)
    if action == "use":
        n = _int(form.get("n"))
        if not 0 <= n < len(recipe.ingredients):
            return Tapped(False)
        if n in session.used:
            session.used.remove(n)
        else:
            session.used.append(n)
        cooking.save(session)  # CK12: a tick shows on the screen only, not on the chat's card
    elif action in ("tick", "untick"):
        tick(session, str(form.get("list", "gather")), _int(form.get("n")), action == "tick")
        await cooking.show(session)
    elif action == "tomorrow" and session.phase == "ready":
        await cooking.remind_tomorrow(session)
    elif action in ("goto", "stage"):  # CK17: a pill on the rail, or a step in All steps
        to = str(form.get("to", "")).strip()
        await cooking.advance(session, f"{action}:{to}")
        if (action, to) == ("stage", "prep") and session.phase != "prep":
            said = "Nothing to prep for this one."
    elif action == "back" and not cooking.can_go_back(session):
        return Tapped(False)
    elif action in ("all done", "all_done"):
        await cooking.advance(session, "finish" if session.phase == "cook" else "next")
    elif action == "timer" and cooking.timers is not None:
        minutes = _float(form.get("minutes") or form.get("typed"))
        if not 0 < minutes < 8 * 60:
            return Tapped(False)
        step = str(form.get("step", "")) or step_label(session, recipe)
        label = str(form.get("label", "")).strip() or None
        owner = cooking.owner(session)
        timer_id, _ = cooking.timers.begin(owner, session, recipe, step, minutes, label)
        if form.get("oven"):  # F59h: [+ Add]'s "Oven timer too"
            from themi_home import cooking_oven

            said = await cooking_oven.oven_timer(cooking, member, timer_id)
        await cooking.show(session)
    elif action in MOVES:
        await cooking.advance(session, action)
    else:
        return Tapped(False)
    return Tapped(True, said)


def note_tap(
    cooking: Cooking, session: Session, member: Member, action: str, form: dict[str, Any]
) -> Tapped:
    """CF2: [Note] under the step (a chip, words, or both) or on a line in the drawer. Saved
    against the part shown when the sheet opened (its label comes with the tap), so a tap
    from an older screen still counts. Nothing is asked."""
    from themi_home.cooking_notes import NOTED

    if cooking.notes is None:
        return Tapped(False)
    line = _int(form.get("n")) if action == "line_note" else None
    note = cooking.notes.add(
        session, member, chip=str(form.get("chip", "")), said=str(form.get("said", "")),
        line=line, how="tap", label=str(form.get("label", "")),
    )  # fmt: skip
    if note is None:
        return Tapped(False)
    cooking.bump(session)
    return Tapped(True, NOTED)


async def rescale(
    cooking: Cooking, session: Session, recipe: Recipe, form: dict[str, Any]
) -> Tapped:
    """CK2: ½, 1, 2 or "for N" from the screen. Every amount rescales; the screen says
    once what it is now, and the chat's card is redrawn with it."""
    said = str(form.get("said", "")).strip()
    if str(form.get("for", "")).strip():
        said = f"for {str(form.get('for')).strip()}"
    try:
        factor = scale_for(said, recipe.makes)
    except NeedsYield:
        return Tapped(False, f"{recipe.name} doesn't say how many it makes. Tell Themi in "
                             "chat, or pick ½ or 2\u00d7.")  # fmt: skip
    except ValueError:
        return Tapped(False, "That isn't an amount to scale by.")
    session.scale, session.scale_said = factor, said
    await cooking.show(session)
    return Tapped(True, now_words(said, factor))


def timer_tap(cooking: Cooking, session: Session, action: str, form: dict[str, Any]) -> bool:
    """CK3: [+1] [+5] [Cancel] on a timer's card, a tap on a fired one, and the ending's
    [Keep timers] [Cancel them]: the same methods as typed "add 2 minutes", "cancel the
    timer", and the chat's buttons."""
    timers = cooking.timers
    if timers is None:
        return False
    owner = session.member_id
    timer_id = _int(form.get("timer"))
    if action == "timer_add":
        return timers.add(owner, timer_id, _int(form.get("minutes"))) is not None
    if action == "timer_cancel":
        return timers.cancel(owner, timer_id)
    if action == "timer_clear":
        return timers.clear(owner, timer_id)
    if session.ended_at is None or "timers" in session.wrap:
        return False  # the ending's question, asked once
    member = cooking.owner(session)
    if action == "timers_cancel":
        timers.cancel_all(member)
    cooking.answer_timers(member, kept=action == "timers_keep")
    return True


def tick(session: Session, which: str, n: int, on: bool) -> None:
    if which == "gather":
        if on and n not in session.gathered:
            session.gathered.append(n)
        elif not on and n in session.gathered:
            session.gathered.remove(n)
    elif which in ("ahead", "prep"):
        items = session.ahead if which == "ahead" else session.prep
        if 0 <= n < len(items):
            items[n] = {**items[n], "done": on}


def step_label(session: Session, recipe: Recipe) -> str:
    from themi_home.cooking import step_parts

    parts = step_parts(recipe)
    return parts[min(session.step, len(parts) - 1)].label if parts else "1"


def _int(value: Any) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return -1


def _float(value: Any) -> float:
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return 0.0


def seconds_left(ends_at: str) -> float:
    return max(0.0, (datetime.fromisoformat(ends_at) - clock.now()).total_seconds())


def span(seconds: float) -> str:
    """ "9:59" or "1:05:00", as the page counts."""
    whole = round(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
