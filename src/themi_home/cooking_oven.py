"""The oven on the cook screen (OV4 to OV7, the Oven Module Plan).

When the oven is linked (`themi_home.oven`), the cook screen can work it, always by a tap:

- OV4: the look-ahead's preheat ("Step 4 wants the oven at 400°F. Start it now?") gets
  [Preheat]: Bake, or Convection Multi Bake when the step says convection or fan (only the
  lower oven has it), at the step's °F (°C turned into °F, to the nearest 5). A recipe that
  names the upper or lower oven gets that one; a plain Bake offers both. While an oven this
  session started is on, the screen shows it: "Lower oven 285°F of 400°F", "Preheated".
- OV5: a step's timer offers [Oven timer] too: Themi's timer and the oven's own.
- OV6: Stop or Finish, with an oven this session started still on, asks "Turn the oven off
  too?" [Turn off] [Leave it on].
- OV7: a step where dough rises offers [Proof in the oven]: Proof (85°F, the upper oven's
  only setting) with a timer for the step's time.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.connectors.smarthq import LOWER, UPPER, SmartHQError
from themi_home.connectors.smarthq import events as ov
from themi_home.cooking import oven_heat

if TYPE_CHECKING:
    from themi.accounts import Member
    from themi_home.cooking import Cooking, Session
    from themi_home.oven import OvenControl, Said
    from themi_home.recipes import Recipe

CONVECTION = re.compile(r"\b(?:convection|fan[- ](?:assisted|forced|oven)|fan oven)\b", re.I)
NAMED = re.compile(r"\b(?P<which>upper|top|lower|bottom)\s+oven\b", re.I)
WHICH = {"upper": UPPER, "top": UPPER, "lower": LOWER, "bottom": LOWER}
RISE = re.compile(
    r"\b(?:let (?:it |the dough |them )?(?:rise|proof)|(?:rise|proof)s? (?:until|for|in)|"
    r"until (?:it )?(?:has )?doubled|in a warm (?:place|spot)|second rise|first rise)\b",
    re.I,
)


def control(cooking: Cooking) -> OvenControl | None:
    """The oven, when it's linked."""
    found = cooking.services.maybe(keys.oven)
    return found if found is not None and found.linked() else None


def heat_for(text: str) -> tuple[int, int, str | None] | None:
    """A step's preheat as (mode, °F, the oven it names or None): its "preheat the oven to",
    or the temperature it bakes or roasts at (F49d)."""
    found = oven_heat(text)
    if found is None:
        return None
    temp, scale = found
    if scale == "C":
        temp = round((temp * 9 / 5 + 32) / 5) * 5
    mode = ov.CONV_MULTI_BAKE if CONVECTION.search(text) else ov.BAKE
    named = NAMED.search(text)
    return mode, temp, WHICH[named.group("which").lower()] if named else None


def _part_text(recipe: Recipe, part: int) -> str:
    from themi_home.cooking import step_parts

    parts = step_parts(recipe)
    return parts[part].text if 0 <= part < len(parts) else ""


def preheat_buttons(cooking: Cooking, recipe: Recipe, key: str) -> list[dict[str, Any]]:
    """OV4: the strip's [Preheat] buttons for a look-ahead preheat ("preheat:3")."""
    oven = control(cooking)
    kind, _, part = key.partition(":")
    if oven is None or kind != "preheat" or not part.isdigit():
        return []
    found = heat_for(_part_text(recipe, int(part)))
    if found is None:
        return []
    mode, temp, named = found
    if named is not None:
        cavities = [named]
    elif mode == ov.BAKE:
        cavities = [LOWER, UPPER]  # the bigger one first
    else:
        cavities = [c for c in (LOWER, UPPER) if mode in ov.OFFERS[c]]
    out = []
    for cavity in cavities:
        if oven.oven(cavity) is None or mode not in ov.OFFERS[cavity]:
            continue
        label = "Preheat" if len(cavities) == 1 else f"Preheat {ov.NAMES[cavity]}"
        if mode != ov.BAKE:
            label += f" ({ov.mode_words(mode)})"
        out.append({"label": label, "oven": cavity, "mode": mode, "temp": temp, "key": key})
    return out


def oven_lines(cooking: Cooking, session: Session) -> list[dict[str, str]]:
    """OV4, CK18: each oven this session started that's still on, as it last read."""
    oven = control(cooking)
    out = []
    for cavity in started_here(cooking, session):
        found = oven.oven(cavity) if oven is not None else None
        last = oven.watcher.last(found) if oven is not None and found is not None else None
        if found is None or last is None or not last.on:
            continue
        if last.state == ov.STATE_PROOF:
            now = "proofing at 85°F"
        elif last.preheating:
            warm = f"{last.temp_f}°F of " if last.temp_f and last.temp_f > 100 else "heating to "
            now = f"{warm}{last.set_f}°F"
        else:
            now = f"preheated to {last.set_f}°F"
        out.append({"oven": cavity, "title": found.title, "now": now})
    return out


async def turn_off(cooking: Cooking, member: Member, session: Session, cavity: str) -> str:
    """CK18: [Turn off] on an oven's line, for one this session started."""
    oven = control(cooking)
    found = oven.oven(cavity) if oven is not None else None
    if oven is None or found is None or cavity not in started_here(cooking, session):
        return ""
    return (await oven.off(member, found)).words


def started_here(cooking: Cooking, session: Session) -> list[str]:
    """The ovens this session started that are still on (OV6)."""
    oven = control(cooking)
    if oven is None:
        return []
    out = []
    for cavity in (LOWER, UPPER):
        found = oven.oven(cavity)
        heatup = oven.open_heatup(found) if found is not None else None
        if found is not None and heatup is not None and heatup["session_id"] == session.id:
            out.append(cavity)
    return out


async def preheat(
    cooking: Cooking, member: Member, session: Session, form: dict[str, Any]
) -> Said | None:
    """OV4: a [Preheat] tap. None when the tap doesn't say a real preheat."""
    oven = control(cooking)
    found = oven.oven(str(form.get("oven", ""))) if oven is not None else None
    try:
        mode, temp = int(str(form.get("mode", ""))), int(str(form.get("temp", "")))
    except ValueError:
        return None
    if oven is None or found is None:
        return None
    return await oven.heat(
        member, found, mode, temp, offered_at=_when(form.get("at")), session_id=session.id
    )


def _names(cavities: list[str]) -> str:
    if len(cavities) == 1:
        return f"the {ov.NAMES[cavities[0]]}"
    return "both ovens"


def off_question(cooking: Cooking, session: Session) -> str:
    """OV6: "The lower oven is still on. Turn it off too?", while an oven this session
    started is on and nobody's answered; "" otherwise."""
    if session.ended_at is None or "oven" in session.wrap:
        return ""
    on = started_here(cooking, session)
    if not on:
        return ""
    names = _names(on)
    still = f"{names[0].upper()}{names[1:]} {'is' if len(on) == 1 else 'are'} still on."
    return f"{still} Turn {'it' if len(on) == 1 else 'them'} off too?"


async def ask_off(cooking: Cooking, session: Session, *, in_chat: bool) -> None:
    """OV6: Stop or Finish with an oven this session started still on. The screen asks
    when it's open; otherwise the chat does."""
    question = off_question(cooking, session)
    if not question or not in_chat:
        return
    from themi.channels.events import Button
    from themi.channels.outbox import Priority
    from themi_home.oven import BUTTON

    tap = {"session": session.id}
    await cooking.services.outbox.send(
        cooking.services.store.get_member(session.member_id),
        question,
        priority=Priority.REPLY,
        buttons=[
            Button("Turn off", BUTTON, {**tap, "do": "off_session"}),
            Button("Leave it on", BUTTON, {**tap, "do": "leave_session"}),
        ],
        kind="oven",
    )


async def answer_off(cooking: Cooking, member: Member, session: Session, off: bool) -> str:
    """OV6: [Turn off] turns off every oven this session started; [Leave it on] keeps them on
    (the oven's left-on warning still comes). Asked once."""
    oven = control(cooking)
    if oven is None or "oven" in session.wrap:
        return ""
    session.wrap["oven"] = "off" if off else "left"
    cooking.save_wrap(session)
    on = started_here(cooking, session)
    if not off:
        return f"Okay, leaving {_names(on)} on." if on else ""
    said = []
    for cavity in on:
        found = oven.oven(cavity)
        if found is not None:
            said.append((await oven.off(member, found)).words)
    return " ".join(said)


def proof_offer(cooking: Cooking, session: Session, recipe: Recipe) -> dict[str, Any] | None:
    """OV7: the step they're on rises: [Proof in the oven], with its time when it says one.
    None without the upper oven, or with it on."""
    oven = control(cooking)
    if oven is None or session.phase != "cook" or session.ended_at is not None:
        return None
    upper = oven.oven(UPPER)
    if upper is None:
        return None
    text = _part_text(recipe, session.step)
    if not RISE.search(text):
        return None
    last = oven.watcher.last(upper)
    if last is not None and last.on:
        return None
    from themi_home.cooking_timers import durations

    found = next((d for d in durations(text) if not d.reminder), None)
    return {"label": "Proof in the oven", "minutes": found.minutes if found else 0}


async def proof(
    cooking: Cooking, member: Member, session: Session, recipe: Recipe, form: dict[str, Any]
) -> Said | None:
    """OV7: Proof (85°F) on the upper oven, only when it's off, and a timer for the step."""
    oven = control(cooking)
    upper = oven.oven(UPPER) if oven is not None else None
    if oven is None or upper is None:
        return None
    from themi_home.oven import Said as Told

    try:
        now = await oven.watcher.read(upper)
    except SmartHQError:
        now = None  # heat() below says what's wrong
    if now is not None and now.on:
        return Told(False, f"The upper oven is on ({ov.state_words(now)}), so it can't proof now.")
    said = await oven.heat(
        member, upper, ov.PROOF, ov.PROOF_F, offered_at=_when(form.get("at")),
        session_id=session.id,
    )  # fmt: skip
    minutes = 0.0
    try:
        minutes = float(str(form.get("minutes") or 0))
    except ValueError:
        minutes = 0.0
    if said.ok and minutes > 0 and cooking.timers is not None:
        from themi_home.cooking_screen import step_label

        step = step_label(session, recipe)
        cooking.timers.start(cooking.owner(session), session, recipe, step, minutes)
        from themi_home.cooking_timers import minutes_text

        return Told(True, f"{said.words} And a {minutes_text(minutes)} timer for the rise.")
    return said


def has_timer(cooking: Cooking) -> bool:
    """OV5: the oven's linked, with its (upper) kitchen timer."""
    oven = control(cooking)
    return oven is not None and oven.oven(ov.TIMER_OVEN) is not None


async def oven_timer(cooking: Cooking, member: Member, timer_id: int, *, fresh: bool = True) -> str:
    """OV5: the oven's timer for a cook-screen timer (F59h: any running one, by its id), set
    to its time left in whole minutes, rounded up, as the oven counts, and tied to it so
    either follows the other. `fresh`: the timer was just started ("Timer set, and ...")."""
    oven = control(cooking)
    row = cooking.db.one(
        "SELECT ends_at FROM cooking_timers WHERE id = ? AND cancelled_at IS NULL "
        "AND fired_at IS NULL",
        (timer_id,),
    )
    start = "Timer set" if fresh else "Done"
    if oven is None or row is None:
        return f"{start}."
    if followed(cooking, timer_id):
        return "The oven's timer follows this one already."
    left = datetime.fromisoformat(row["ends_at"]) - clock.now()
    minutes = max(1, math.ceil(left.total_seconds() / 60))
    said = await oven.set_timer(member, minutes, link=timer_id)
    if not said.ok:
        return f"{start}. {said.words}"
    return "Timer set, and the oven's timer too." if fresh else "The oven's timer is set too."


def followed(cooking: Cooking, timer_id: int) -> bool:
    """F59h: the oven's timer follows this cook-screen timer (OV5's link)."""
    if control(cooking) is None:
        return False
    return bool(
        cooking.db.scalar(
            "SELECT COUNT(*) FROM oven_timers WHERE cooking_timer_id = ? AND minutes > 0 "
            "AND done_at IS NULL",
            (timer_id,),
        )
    )


def drawn_at() -> str:
    """When the screen drew its oven buttons: a tap from a screen older than the oven
    module's `STALE` is refused."""
    return to_utc_iso(clock.now())


def redraw_mark(stamp: str) -> str:
    """A `drawn_at` stamp as the screen's fingerprint takes it: rounded down to half of
    `STALE`. To the second, every poll looked like a change, so the cook screen was redrawn
    every 5 seconds and its timer bars restarted full. Rounded, a page left open still gets
    fresh buttons well before a tap on them would be refused as stale."""
    from themi_home.oven import STALE

    at = _when(stamp)
    if at is None:
        return stamp
    every = int((STALE / 2).total_seconds())
    return str(int(at.timestamp()) // every)


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None
