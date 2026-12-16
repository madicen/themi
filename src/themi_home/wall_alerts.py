"""The wall's alerts (WA1): one big countdown when someone needs to be somewhere soon.

The Themi Wall Alerts Plan. The server decides which alerts there are and the state each is
in; the page only ticks the seconds between polls (from the part's `data-now`) and plays the
sound a state names.

- Leaving (from K4's heads-ups, `TravelHeadsUps.leavings`): getting ready from ready-from,
  almost in the last five minutes, time to go from leave-by for two minutes, then running
  behind until the event starts. The countdown runs to leave-by, not to the event. Running
  behind says when leaving now gets them there, never minutes late, and plays nothing.
- Kitchen (WA3): the soonest cook timer, and one that's up until someone taps Got it (which
  clears it on the cook screen too). A timer with no cook session (set from chat) shows a
  clock, not the pot, and its own label.

- A parcel at the door (PD4, the Themi Parcel Lookup and Doorstep Plan): Themi stepping out
  of the front door with the box, when a parcel reads as delivered, with Got it and Not
  there. One card for every parcel at the door; it chirps again only for a new one. Not
  there shows "I'll look into it" for 20 seconds, with Found it after all.
- The fridge door left open (FX3, the Fridge Device Plan): from 3 minutes open, counting up
  from when Themi first saw it open ("at least" when a poll saw it), one chirp, Got it. It
  shows whether the wall is awake or asleep, above everything else.
- Food at the door (FD2, the Food deliveries prompts): a DoorDash order (and the like)
  dropped off, on its own card ("Dinner's here!"), for up to two hours. Not there says
  where the Dasher can be reached, for 20 seconds.

At most two show: a kitchen timer that's up, then leaving (the sooner leave-by; the next
waits), then food at the door, then a running timer, then the parcels. Taps (`answer`) are
kept per alert in `wall_alert_answers`, so every frame and a reload agree; a parcel's (and a
food order's) are kept on the parcel.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal
from zoneinfo import ZoneInfo

from themi import clock
from themi.localtime import to_utc_iso
from themi_google import parcel_words
from themi_google.food_orders import GROCERS, SUPPORT
from themi_home import keys
from themi_home.cooking_timers import minutes_text

if TYPE_CHECKING:
    from themi.core.services import Services
    from themi.storage.db import Database
    from themi_google.deliveries import Parcel
    from themi_google.travel import Leaving

log = logging.getLogger(__name__)

ALMOST = timedelta(minutes=5)  # the last five minutes before leave-by
GO = timedelta(minutes=2)  # "Time to go" stays this long after leave-by
AGAIN = timedelta(minutes=2)  # WA4: a timer that's up and not tapped trills once more then
SHOWN = 2
ENDS = ("off", "not_going", "got_it")  # answers that take an alert off the wall
QUIET = "quiet"  # keeps the card, without its sounds
NOT_THERE, FOUND = "not_there", "found"  # PD4: a parcel's answers
SKIP_STOP = "skip_stop"  # RS6: take the stop on the way off, and time the drive again
CANCEL = "cancel"  # F84: stop a running kitchen timer, here and on the oven
ANSWERS = (*ENDS, QUIET, NOT_THERE, FOUND, SKIP_STOP, CANCEL)
PARCELS = "parcels"  # PD4: the doorstep card's key, the same while parcels come and go
FOOD = "food"  # FD2: the food card's key, apart from the parcels'
GROCERIES = "groceries"  # FD6: a grocery order's card, apart from dinner's
DASHER = timedelta(minutes=30)  # FD2: DoorDash's Dasher can be messaged this long after
# The cards' order (`rank`, then `ends_at`): FD2 put food above a running timer, FD6 the
# groceries straight after food.
RANK_UP, RANK_LEAVE, RANK_FOOD, RANK_GROCERIES, RANK_RUNNING, RANK_PARCEL = 0, 1, 2, 3, 4, 5
RANK_FRIDGE = 0  # FX3: the door left open, with a timer that's up
LOOKING = timedelta(seconds=20)  # PD4: "I'll look into it" stays this long after Not there

Kind = Literal["leave", "kitchen", "parcel", "fridge", "reminder"]


@dataclass(frozen=True)
class Button:
    answer: str
    label: str
    main: bool = False
    key: str = ""  # PD4: the part it answers for ("parcel:12"); "" for the whole card


@dataclass(frozen=True)
class AlertRow:
    """PD4: one parcel on a card for several: its shop, what's known, its own Not there."""

    name: str  # "From Amazon"
    line: str  # "Came at 1:10 pm. Left at the front porch."
    button: Button | None = None


@dataclass(frozen=True)
class WallAlert:
    """One card. `numerals` is what the big line says now; with `counts` ("down" or "up")
    the page ticks it from `ends_at`. `bar` is how far along, 0 to 100, or None."""

    key: str
    kind: Kind
    state: str  # leave: ready, almost, go, behind; kitchen: running, up
    label: str  # "Time to get ready"
    title: str  # "Dentist at 3:00"
    numerals: str  # "12:40", or "Time to go"
    sub: str  # "until we leave at 2:25"
    detail: str  # "Erin · 35 min drive with traffic"
    ends_at: datetime
    rank: int
    tone: str = ""  # the colour class for the dot: F70c, the calendar's for a leave card
    calendar: str = ""  # F70c: the calendar's name beside the dot ("Madicen Family"), or ""
    counts: str = ""  # "down", "up" or ""
    bar: int | None = None  # bug #287 (WA5): the share of the time left, emptying
    bar_since: datetime | None = None  # when the bar was full; the page empties it to ends_at
    bar_from: str = ""
    bar_to: str = ""
    sound: str = ""  # the trill this state plays once (WA4), or ""
    sound_key: str = ""  # what "once" is counted by on the page: the state, or "up-again"
    silent: bool = False  # Quiet was tapped
    chirp: bool = False  # WA4: a tap on We're off or Got it chirps (its sounds are on)
    next_line: str = ""  # kitchen: "Then: Noodles, step 5"
    next_at: datetime | None = None
    icon: str = ""  # kitchen: "pot" for a cook session's timer, "clock" for one from chat,
    # "oven" for the oven's own (F73b)
    up_since: datetime | None = None  # kitchen: when the timer went off, counted up from
    up_for: str = ""  # "+0:42"
    buttons: tuple[Button, ...] = ()
    rows: tuple[AlertRow, ...] = ()  # PD4: several parcels, a row each
    parts: tuple[str, ...] = ()  # PD4: the keys a tap on a part may answer ("parcel:12")
    scene: str = ""  # PD4: Themi's picture, "doorstep" or "looking"

    @property
    def ends_iso(self) -> str:
        return to_utc_iso(self.ends_at)

    @property
    def bar_since_iso(self) -> str:
        return to_utc_iso(self.bar_since) if self.bar_since else ""

    @property
    def up_iso(self) -> str:
        return to_utc_iso(self.up_since) if self.up_since else ""

    @property
    def next_iso(self) -> str:
        return to_utc_iso(self.next_at) if self.next_at else ""


def short_time(moment: datetime) -> str:
    """ "2:25", "3:00" (local; the card's words leave out am and pm, as the wall's clock)."""
    return f"{moment.hour % 12 or 12}:{moment.minute:02d}"


def countdown(seconds: float) -> str:
    """ "12:40", "1:05:00"; never below "0:00"."""
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def left_of(seconds: float, span: timedelta) -> int:
    """The bar: how much of `span` is left, 0 to 100 (bug #287: it empties, never fills)."""
    whole = span.total_seconds()
    return max(0, min(100, round(100 * seconds / whole))) if whole > 0 else 0


def drive_words(minutes: int, traffic: bool) -> str:
    if minutes >= 60:
        hours, rest = divmod(minutes, 60)
        said = f"{hours} hr {rest} min" if rest else f"{hours} hr"
    else:
        said = f"{minutes} min"
    return f"{said} drive with traffic" if traffic else f"{said} drive, a rough guess"


def leave_state(leaving: Leaving, now: datetime) -> str:
    """ready, almost, go or behind; "" before getting ready starts or once the event has."""
    if now < leaving.ready_from or now >= leaving.starts_at:
        return ""
    if now < leaving.leave_by - ALMOST:
        return "ready"
    if now < leaving.leave_by:
        return "almost"
    if now < leaving.leave_by + GO:
        return "go"
    return "behind"


def leave_alert(
    leaving: Leaving, now: datetime, tz: ZoneInfo, tone: str, calendar: str = ""
) -> WallAlert | None:
    """The leave card for a heads-up, as it stands at `now`, its words in local time. F70c:
    `tone` and `calendar` are its calendar's colour and name, as the week ahead's chip."""
    state = leave_state(leaving, now)
    if not state:
        return None
    leave = short_time(leaving.leave_by.astimezone(tz))
    start = short_time(leaving.starts_at.astimezone(tz))
    title = f"{leaving.title} at {start}" if leaving.title else f"Leaving at {leave}"
    drive = drive_words(leaving.drive_minutes, leaving.traffic)
    left = (leaving.leave_by - now).total_seconds()
    stop, skip = "", ()
    if leaving.stop_name:  # RS6: the stop on the way; a private event's isn't named
        noun = leaving.stop_noun or "a stop"
        stop = (
            f"{noun} at {leaving.stop_name} on the way · "
            if leaving.title
            else ("a stop on the way · ")
        )
        label = f"Skip {noun}" if leaving.title and leaving.stop_noun else "Skip the stop"
        skip = (Button(SKIP_STOP, label),)
    buttons = (Button("off", "We're off", main=True), Button(QUIET, "Quiet"), *skip)
    card = WallAlert(
        key=f"leave:{leaving.key}", kind="leave", state=state, label="", title=title,
        numerals="", sub="", detail=f"{' and '.join(leaving.names)} · {stop}{drive}",
        ends_at=leaving.leave_by, rank=RANK_LEAVE, tone=tone, calendar=calendar,
        buttons=buttons,
    )  # fmt: skip
    if state == "ready":
        return replace(
            card, label="Time to get ready", numerals=countdown(left), counts="down",
            sub=f"until we leave at {leave}",
            bar=left_of(left, leaving.leave_by - leaving.ready_from), bar_since=leaving.ready_from,
            bar_from=f"Ready from {short_time(leaving.ready_from.astimezone(tz))}",
            bar_to=f"Out the door {leave}", sound="ready",
        )  # fmt: skip
    if state == "almost":
        return replace(
            card, label="Almost time to go", numerals=countdown(left), counts="down",
            sub=f"out the door at {leave}",
            bar=left_of(left, ALMOST), bar_since=leaving.leave_by - ALMOST, sound="five",
        )  # fmt: skip
    if state == "go":
        return replace(
            card, label="Time to go", numerals="Time to go", sound="go",
            buttons=(Button("off", "We're off", main=True),),
        )  # fmt: skip
    # behind: no sound, no minutes late; RS6: with the minutes at a stop on the way; PW1:
    # and parking, the walk in and settling
    there = now + timedelta(
        minutes=leaving.drive_minutes + leaving.stop_minutes + leaving.walk_minutes
    )
    with_stop = ""
    if leaving.stop_name:
        with_stop = (
            f" with {leaving.stop_noun}"
            if leaving.title and leaving.stop_noun
            else (" with the stop")
        )
    return replace(
        card, label=title, title="Leaving now", numerals=short_time(there.astimezone(tz)),
        sub=f"gets you there around then{with_stop}, {drive}",
        buttons=(Button("off", "We're off", main=True), Button("not_going", "Not going"), *skip),
    )  # fmt: skip


def up_words(minutes: float) -> str:
    """ "10 minutes are up", "1 minute is up", "30 seconds are up", "1 hr 30 min is up"."""
    if minutes < 1:
        return f"{round(minutes * 60)} seconds are up"
    if minutes >= 60:
        return f"{minutes_text(minutes)} is up"
    if minutes == 1:
        return "1 minute is up"
    return f"{minutes:g} minutes are up"


def timer_title(row: dict[str, Any]) -> str:
    """ "Pad Thai · Sauce, step 3" for a cook session's timer; one with no session (set from
    chat) by its own label."""
    label = row["label"] or f"Step {row['step']}"
    return f"{row['recipe']} · {label}" if row["session_id"] else (row["label"] or row["recipe"])


def kitchen_alerts(
    rows: list[dict[str, Any]], now: datetime, tz: ZoneInfo, tones: dict[int, str]
) -> list[WallAlert]:
    """WA3: a card for the timer that's gone off longest ago and isn't tapped, and one for
    the soonest still running, each naming the next timer to come. A timer past its end is
    up from its end, before its job (on the scheduler's 15 s tick) writes fired_at."""

    def gone_off(row: dict[str, Any]) -> datetime | None:
        ends = datetime.fromisoformat(row["ends_at"])
        if row["fired_at"]:  # its end, so the count doesn't jump back when the job runs
            return min(ends, datetime.fromisoformat(row["fired_at"]))
        return ends if ends <= now else None

    def key(row: dict[str, Any]) -> str:  # F73b: the oven's own timer has its own ids
        return f"oven-timer:{row['id']}" if row.get("source") == "oven" else f"timer:{row['id']}"

    def icon(row: dict[str, Any]) -> str:
        return "oven" if row.get("source") == "oven" else "pot" if row["session_id"] else "clock"

    def tone(row: dict[str, Any]) -> str:  # F73b: nobody set the oven's own through Themi
        return str(row.get("tone") or tones.get(row["member_id"], ""))

    up = [r for r in rows if gone_off(r) is not None]
    running = [r for r in rows if gone_off(r) is None]
    out: list[WallAlert] = []

    def then(after: list[dict[str, Any]], word: str) -> tuple[str, datetime | None]:
        if not after:
            return "", None
        return f"{word}: {timer_title(after[0])}", datetime.fromisoformat(after[0]["ends_at"])

    if up:
        row = min(up, key=lambda r: gone_off(r) or now)
        fired = gone_off(row) or now
        line, at = then(running, "Next")
        minutes = float(row["minutes"])
        out.append(
            WallAlert(
                key=key(row),
                kind="kitchen",
                state="up",
                label=timer_title(row),
                title="",
                numerals=row.get("up_numerals")  # F73d: "Bake's done"
                or ("Kitchen time" if row["step"] else "Time's up"),  # WA6: from chat
                sub=up_words(minutes),
                detail="",
                ends_at=fired,
                rank=RANK_UP,
                tone=tone(row),
                sound="kitchen",
                next_line=line,
                next_at=at,
                up_since=fired,
                up_for=f"+{countdown((now - fired).total_seconds())}",
                sound_key="up-again" if now - fired >= AGAIN else "up",
                icon=icon(row),
                buttons=(Button("got_it", "Got it", main=True),),
            )
        )
    if running:
        row = running[0]
        ends = datetime.fromisoformat(row["ends_at"])
        total = float(row["minutes"]) * 60
        left = (ends - now).total_seconds()
        line, at = then(running[1:], "Then")
        out.append(
            WallAlert(
                key=key(row),
                kind="kitchen",
                state="running",
                label=row.get("running_label")  # F73d: "Cook time"
                or ("Back to the kitchen in" if row["step"] else "Timer"),  # WA6: from chat
                title=timer_title(row),
                numerals=countdown(left),
                counts="down",
                sub="",
                detail="",
                ends_at=ends,
                rank=RANK_RUNNING,
                tone=tone(row),
                bar=left_of(left, timedelta(seconds=total)),
                bar_since=ends - timedelta(seconds=total),
                bar_from=f"of {countdown(total)}",
                bar_to=f"done at {short_time(ends.astimezone(tz))}",
                next_line=line,
                next_at=at,
                icon=icon(row),
                buttons=(Button(CANCEL, "Cancel"),) if row.get("can_cancel", True) else (),
            )
        )
    return out


def _came_line(p: Parcel, tz: ZoneInfo, *, whole: bool) -> str:
    """ "UniUni left it at the front door at 3:42 pm." from a carrier's own tracking; from
    an email alone, "It came today. It may be at the door." `whole`: with the carrier's
    name (one parcel), else short (a row)."""
    if p.source in parcel_words.LOOKED and p.delivered_at is not None:
        at = parcel_words.clock(f"{p.delivered_at.astimezone(tz):%H:%M}")
        where = p.left_at.lower()
        if whole:
            who = parcel_words.carrier_name(p)
            return (
                f"{who} left it at the {where} at {at}."
                if where
                else f"{who} delivered it at {at}."
            )
        return f"Came at {at}." + (f" Left at the {where}." if where else "")
    return "It came today. It may be at the door." if whole else "Came today."


def parcel_alerts(
    here: list[Parcel], looking: list[Parcel], now: datetime, tz: ZoneInfo, *, wake: datetime,
    told: dict[int, str],
) -> list[WallAlert]:  # fmt: skip
    """PD4: the doorstep card for the parcels at the door (oldest first), and an "I'll look
    into it" card for each just marked Not there. A parcel delivered before the wall woke
    (overnight) shows without a sound; a new arrival chirps once."""
    out: list[WallAlert] = []
    if here:
        newest = max(here, key=lambda p: (p.delivered_at or now, p.id))
        parts = tuple(f"parcel:{p.id}" for p in here)
        card = WallAlert(
            key=PARCELS, kind="parcel", state="here", label="At the front door", title="",
            numerals="A parcel's here!", sub="", detail="", ends_at=newest.delivered_at or now,
            rank=RANK_PARCEL, sound="parcel" if (newest.delivered_at or now) >= wake else "",
            sound_key=f"here-{newest.id}", parts=parts, scene="doorstep",
        )  # fmt: skip
        if len(here) == 1:
            (p,) = here
            out.append(
                replace(
                    card,
                    title=f"From {p.shop}",
                    sub=_came_line(p, tz, whole=True),
                    buttons=(
                        Button("got_it", "Got it", main=True),
                        Button(NOT_THERE, "Not there", key=f"parcel:{p.id}"),
                    ),
                )
            )
        else:
            rows = tuple(
                AlertRow(
                    f"From {p.shop}",
                    _came_line(p, tz, whole=False),
                    Button(NOT_THERE, "Not there", key=f"parcel:{p.id}"),
                )
                for p in here
            )
            got = "Got them both" if len(here) == 2 else "Got them all"
            out.append(
                replace(
                    card,
                    numerals=f"{parcel_words.count_word(len(here))} parcels are here!",
                    rows=rows,
                    buttons=(Button("got_it", got, main=True),),
                )
            )
    for p in looking:
        assert p.missing_at is not None
        who = told.get(p.member_id, "")
        page = " and I'll check " + (
            f"{parcel_words.carrier_name(p)}'s page again for where it was left"
            if p.tracking_url
            else "for any news of it"
        )
        out.append(
            WallAlert(
                key=f"looking:{p.id}",
                kind="parcel",
                state="looking",
                label=f"{p.shop} parcel · not at the door",
                title="",
                numerals="I'll look into it",
                sub=(f"I've told {who}," if who else "I'm on it,") + page + ".",
                detail="",
                ends_at=p.missing_at + LOOKING,
                rank=RANK_PARCEL,
                parts=(f"parcel:{p.id}",),
                scene="looking",
                buttons=(Button(FOUND, "Found it after all", main=True, key=f"parcel:{p.id}"),),
            )
        )
    return out


def hm(moment: datetime, tz: ZoneInfo) -> str:
    """ "6:18", the minutes always shown (FD2's words)."""
    local = moment.astimezone(tz)
    return f"{local.hour % 12 or 12}:{local.minute:02d}"


def meal(moment: datetime, tz: ZoneInfo) -> str:
    """FD2: the food card's big line, by when it was dropped off."""
    hour = moment.astimezone(tz).hour
    return "Breakfast's here!" if hour < 11 else "Lunch is here!" if hour < 16 else "Dinner's here!"


def reach(p: Parcel, now: datetime, tz: ZoneInfo) -> str:
    """FD2: where someone can ask after a food order not at the door: DoorDash's Dasher for
    30 minutes after the drop-off (its email says so), then its support; another service,
    its app."""
    if p.service == "DoorDash" and p.delivered_at is not None:
        until = p.delivered_at + DASHER
        if now < until:
            return f"The Dasher can be messaged in the DoorDash app until {hm(until, tz)}."
        return "DoorDash support can help, in the DoorDash app."
    if p.service in SUPPORT:  # FD6: Safeway
        return f"{p.service}'s support can help: {SUPPORT[p.service]}."
    if p.service:
        return f"You can reach them in the {p.service} app."
    return ""


def _door_card(
    here: list[Parcel], key: str, rank: int, verb: str, now: datetime, tz: ZoneInfo
) -> list[WallAlert]:
    """FD2, FD6: one card for the food (or the groceries) at the door: a row each when
    there's more than one."""
    if not here:
        return []
    newest = max(here, key=lambda p: (p.delivered_at or now, p.id))
    numerals = "Groceries are here!" if key == GROCERIES else meal(newest.delivered_at or now, tz)
    card = WallAlert(
        key=key, kind="parcel", state="here", label="At the front door", title="",
        numerals=numerals, sub="", detail="", ends_at=newest.delivered_at or now, rank=rank,
        sound="parcel", sound_key=f"{key}-{newest.id}",
        parts=tuple(f"parcel:{p.id}" for p in here), scene="doorstep",
    )  # fmt: skip
    if len(here) == 1:
        (p,) = here
        return [
            replace(
                card,
                title=f"From {p.shop}",
                sub=f"{verb} at {hm(p.delivered_at or now, tz)}.",
                buttons=(
                    Button("got_it", "Got it", main=True),
                    Button(NOT_THERE, "Not there", key=f"parcel:{p.id}"),
                ),
            )
        ]
    rows = tuple(
        AlertRow(
            f"From {p.shop}",
            f"{verb} at {hm(p.delivered_at or now, tz)}.",
            Button(NOT_THERE, "Not there", key=f"parcel:{p.id}"),
        )
        for p in here
    )
    got = "Got them both" if len(here) == 2 else "Got them all"
    return [replace(card, rows=rows, buttons=(Button("got_it", got, main=True),))]


def food_alerts(
    here: list[Parcel], looking: list[Parcel], now: datetime, tz: ZoneInfo, *,
    told: dict[int, str],
) -> list[WallAlert]:  # fmt: skip
    """FD2: the food card for the orders at the door (oldest first), and an "I'll let them
    know" card for each just marked Not there. Every one chirps: food only shows while the
    wall is awake. FD6: grocery orders (Safeway) get a card of their own, so Got it on the
    groceries doesn't answer for dinner."""
    groceries = [p for p in here if p.service in GROCERS]
    meals = [p for p in here if p.service not in GROCERS]
    out = [
        *_door_card(meals, FOOD, RANK_FOOD, "Dropped off", now, tz),
        *_door_card(groceries, GROCERIES, RANK_GROCERIES, "Delivered", now, tz),
    ]
    for p in looking:
        assert p.missing_at is not None
        who = told.get(p.member_id, "")
        out.append(
            WallAlert(
                key=f"looking:{p.id}",
                kind="parcel",
                state="looking",
                label=f"{p.shop} order · not at the door",
                title="",
                numerals=f"I'll let {who} know" if who else "I'm on it",
                sub=reach(p, now, tz),
                detail="",
                ends_at=p.missing_at + LOOKING,
                rank=RANK_GROCERIES if p.service in GROCERS else RANK_FOOD,
                parts=(f"parcel:{p.id}",),
                scene="looking",
                buttons=(Button(FOUND, "Found it after all", main=True, key=f"parcel:{p.id}"),),
            )
        )
    return out


async def answer_parcel(services: Services, key: str, answer: str, alert: WallAlert) -> None:
    """PD4: Got it collects every parcel on the card; Not there marks one missing (PD5
    follows it up); Found it after all undoes that. Nothing is kept per card: the parcels
    remember."""
    deliveries = services.maybe(keys.deliveries)
    if deliveries is None:
        return
    ids = [int(part.removeprefix("parcel:")) for part in alert.parts]
    if answer == "got_it" and key == alert.key:
        deliveries.collected(ids)
    elif answer in (NOT_THERE, FOUND) and key in alert.parts:
        parcel_id = int(key.removeprefix("parcel:"))
        if answer == FOUND:
            deliveries.collected([parcel_id])
        else:
            deliveries.not_there(parcel_id)
            for listener in deliveries.not_there_listeners:  # PD5: the follow-up
                try:
                    await listener(parcel_id)
                except Exception:
                    log.exception("A Not there listener failed for parcel %s", parcel_id)


def fridge_alert(opening: Any, now: datetime, tz: ZoneInfo) -> WallAlert:
    """FX3: the fridge door left open, counting up from when Themi first saw it open."""
    since = short_time(opening.opened_at.astimezone(tz))
    return WallAlert(
        key=opening.key,
        kind="fridge",
        state="open",
        label="The fridge door is open",
        title="",
        numerals=countdown((now - opening.opened_at).total_seconds()),
        counts="up",
        sub=f"Open since {'at least ' if opening.at_least else ''}{since}",
        detail="",
        ends_at=opening.opened_at,
        rank=RANK_FRIDGE,
        sound="got-it",  # one chirp
        sound_key=opening.key,
        icon="fridge",
        buttons=(Button("got_it", "Got it", main=True),),
    )


def her_reminder_alert(
    reminder_id: int, name: str, words: str, due: datetime, tone: str, tz: ZoneInfo
) -> WallAlert:
    """KS5: a reminder a School age child asked for herself, in her words, until Got it."""
    said = words[:1].upper() + words[1:]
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


def heard(alert: WallAlert, sounds: str) -> WallAlert:
    """WA4: the alert with no sound when the wall's setting (On, Kitchen only, Off) or its
    Quiet says so. Only a kitchen timer that's up plays a second time."""
    if alert.silent or sounds == "Off" or (sounds == "Kitchen only" and alert.kind != "kitchen"):
        return replace(alert, sound="", chirp=False)
    return replace(alert, chirp=True)


def ranked(alerts: list[WallAlert]) -> list[WallAlert]:
    """At most two: a timer that's up, then leaving (only the soonest), then food at the door
    (FD2), then a running timer, then the parcels (PD4)."""
    leave = sorted((a for a in alerts if a.kind == "leave"), key=lambda a: a.ends_at)[:1]
    rest = [a for a in alerts if a.kind != "leave"]
    return sorted([*leave, *rest], key=lambda a: (a.rank, a.ends_at))[:SHOWN]


class AlertAnswers:
    """What's been tapped on each alert (WA2): off, not going, got it, or quiet."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def answer(self, key: str, answer: str) -> None:
        if answer not in ANSWERS:
            raise ValueError(f"not an answer: {answer!r}")
        self.db.execute(
            "INSERT OR REPLACE INTO wall_alert_answers (alert_key, answer, at) VALUES (?, ?, ?)",
            (key, answer, to_utc_iso(clock.now())),
        )

    def given(self) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for row in self.db.query("SELECT alert_key, answer FROM wall_alert_answers"):
            out.setdefault(row["alert_key"], set()).add(row["answer"])
        return out

    def apply(self, alerts: list[WallAlert]) -> list[WallAlert]:
        given = self.given()
        kept = []
        for alert in alerts:
            said = given.get(alert.key, set())
            if said & set(ENDS):
                continue
            kept.append(replace(alert, silent=True) if QUIET in said else alert)
        return kept


async def cancel_timer(services: Services, key: str) -> None:
    """F84: Cancel on a running timer's card. A cook timer goes as from the cook screen, and
    the oven's with it when it has one; the oven's own is cleared on the range."""
    kind, _, number = key.partition(":")
    if kind == "oven-timer":
        oven = services.maybe(keys.oven)
        if oven is not None:
            await oven.cancel_from_wall(int(number))
        return
    cooking = services.maybe(keys.cooking)
    row = services.store.db.one("SELECT member_id FROM cooking_timers WHERE id = ?", (int(number),))
    if cooking is None or cooking.timers is None or row is None:
        return
    if cooking.timers.cancel(row["member_id"], int(number)):
        await cooking.timers.changed()


def answer_alert(services: Services, key: str, answer: str) -> None:
    """A tap on a card, kept so every frame agrees (WA2). Got it on a timer clears it as a
    tap on the cook screen does (WA3), so the two agree."""
    AlertAnswers(services.store.db).answer(key, answer)
    if answer == "got_it" and key.startswith("fridge-door-"):  # FX3: the message waits
        fridge = services.maybe(keys.fridge_device)
        if fridge is not None and fridge.door is not None:
            fridge.door.got_it(int(key.removeprefix("fridge-door-")))
    if answer == "got_it" and key.startswith("timer:"):
        cooking = services.maybe(keys.cooking)
        timer_id = int(key.removeprefix("timer:"))
        row = services.store.db.one(
            "SELECT member_id FROM cooking_timers WHERE id = ?", (timer_id,)
        )
        if cooking is not None and cooking.timers is not None and row is not None:
            cooking.timers.clear(row["member_id"], timer_id)
