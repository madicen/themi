"""KB9: the sitter card. A read-only page by link with an end date, for grandparents or a
sitter (a card only, never a member; Michael, 2026-12-13): her routine, allergies, who to
call, and today's log only. No history before today, no photos, no growth. A sitter may log
a feed, a diaper or sleep when a parent allows it on the link; those logs are marked as the
sitter's, and land in the morning handoff like any other.

The routine, allergies, good-to-know lines and contacts are the household's Baby settings,
on the Modules page. The link is made in chat ("make a sitter card for Mom, until 11")."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from themi import clock
from themi.accounts import Child, Member
from themi.core.tools import ToolContext, ToolFailed, tool
from themi.core.unsafe import SafetySettings
from themi.core.wording import name_key
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.baby import (
    BabyLogs,
    BabySettings,
    ChildLog,
    Slider,
    undo_label,
    what_words,
    which_baby,
)
from themi_home.baby_stats import wall_time
from themi_home.baby_wall import NONE_YET, feed_words, tight_length, undo_words
from themi_home.card_links import looks_like_token, new_token, token_hash

LOGGABLE = ("feed", "diaper", "sleep", "wake")


@dataclass(frozen=True)
class SitterCard:
    child: str
    sitter: str
    until: str  # "11 pm", or "Tue 11 pm" past today
    initial: str
    state: str  # "Asleep", "Awake", or "" with no sleep logged today
    length: str  # "1h 40m"
    fed: str  # today's last: "5:30 pm, 4oz", or "none yet"
    diaper: str  # "1:50 pm", or "none yet"
    today: tuple[str, ...]  # the rest of it: "Napped 3:00 to 4:10 pm", "Given Tylenol..."
    routine: tuple[str, ...]
    allergies: str
    good_to_know: tuple[str, ...]
    contacts: tuple[str, ...]
    buttons: tuple[tuple[str, str], ...]  # (kind, word); empty unless logs are allowed
    # F91, F92: what a button asks first: kind -> its answers (the words, what they log)
    asks: dict[str, list[tuple[str, dict[str, str]]]] = field(default_factory=dict)
    undo: tuple[str, str] | None = None  # F91: (key, "Undo 4oz feed"), their own last log
    slider: Slider | None = None  # F95: how much, when "feed" is asked
    questions: dict[str, str] = field(default_factory=dict)  # KB14: kind -> "Which side?"
    emergency: str = ""  # HH12: the household's emergency number

    @property
    def undone(self) -> str:
        """What the strip says was logged: '4oz feed'."""
        return undo_words(self.undo[1]) if self.undo else ""

    @property
    def times(self) -> list[tuple[str, str]]:
        """F93: the routine with each line's time apart: ('7:00', 'Bottle'), ('', 'Bath')."""
        found = [_TIMED.match(line) for line in self.routine]
        return [
            (m[1], m[2]) if m else ("", line) for m, line in zip(found, self.routine, strict=True)
        ]

    @property
    def calls(self) -> list[tuple[str, str]]:
        """F93: who to call, with the number to dial when a line has one."""
        out = []
        for line in self.contacts:
            found = _PHONE.search(line)
            out.append((line, re.sub(r"[^\d+]", "", found[0]) if found else ""))
        return out


_TIMED = re.compile(r"^(\d{1,2}(?::\d{2})?(?:\s*[ap]\.?m\.?)?)[\s:,-]+(\D.*)$", re.IGNORECASE)
_PHONE = re.compile(r"\+?\(?\d[\d\s().-]{5,}\d")


class SitterLinks:
    def __init__(self, logs: BabyLogs) -> None:
        self.logs = logs
        self.services = logs.services
        self.store = logs.store
        self.db = logs.db
        # HH16: allergies a child's other home knows, by the child's id
        self.more_allergies: list[Callable[[int], list[str]]] = []

    def allergies(self, child: Child) -> str:
        """The household's own words, with what else is known; "" with neither."""
        known = [self.store.household(BabySettings).allergies]
        for source in self.more_allergies:
            for words in source(child.id):
                if all(name_key(words) not in name_key(k) for k in known):
                    known.append(words)
        return ", ".join(k for k in known if k)

    def make(
        self, actor: Member, child: Child, sitter: str, ends_at: datetime, *, allow_logs: bool
    ) -> str:
        """A new link's token (shown once; only its hash is kept)."""
        if not self.logs.children.can_act_for(actor.id, child.id):
            raise PermissionError("only a guardian makes a sitter card")
        sitter = " ".join(sitter.split())[:60] or "the sitter"
        if ends_at <= clock.now():
            raise ValueError("The card's end has to be later than now.")
        if ends_at > clock.now() + timedelta(days=14):
            raise ValueError("A sitter card lasts two weeks at most.")
        token = new_token()
        self.db.execute(
            "INSERT INTO sitter_links (token_hash, card, child_id, sitter, allow_logs, made_by, "
            "made_at, ends_at) VALUES (?, 'baby', ?, ?, ?, ?, ?, ?)",
            (token_hash(token), child.id, sitter, int(allow_logs), actor.id,
             to_utc_iso(clock.now()), to_utc_iso(ends_at)),
        )  # fmt: skip
        return token

    def url(self, token: str) -> str:
        return f"{self.services.site_url.rstrip('/')}/sitter/{token}"

    def live(self, token: str) -> dict[str, Any] | None:
        """The link, while it lasts; None once it has ended or been stopped."""
        if not looks_like_token(token):
            return None
        row = self.db.one(
            "SELECT * FROM sitter_links WHERE token_hash = ? AND stopped_at IS NULL",
            (token_hash(token),),
        )
        if row is None or datetime.fromisoformat(row["ends_at"]) <= clock.now():
            return None
        return row

    def stop_all(self, actor: Member, child: Child) -> int:
        if not self.logs.children.can_act_for(actor.id, child.id):
            raise PermissionError("only a guardian stops a sitter card")
        rows = self.db.query(
            "SELECT id FROM sitter_links WHERE child_id = ? AND stopped_at IS NULL AND ends_at > ?",
            (child.id, to_utc_iso(clock.now())),
        )
        for row in rows:
            self.db.execute(
                "UPDATE sitter_links SET stopped_at = ? WHERE id = ?",
                (to_utc_iso(clock.now()), row["id"]),
            )
        return len(rows)

    # ----- the card -------------------------------------------------------------------

    def card(self, link: dict[str, Any]) -> SitterCard:
        child = self.store.get_child(int(link["child_id"]))
        zone, now = self.logs.tz(), clock.now()
        settings = self.store.household(BabySettings)
        ends = datetime.fromisoformat(link["ends_at"])
        until = wall_time(ends, zone)
        if ends.astimezone(zone).date() != now.astimezone(zone).date():
            until = f"{ends.astimezone(zone):%a} {until}"
        allergies = self.allergies(child) or child.spoken(
            "None saved here: ask us before giving her any food."
        )
        # F90: one button for sleep, the one that changes how she is now
        kinds = ("feed", "diaper", self.logs.sleep_kind(child.id)) if link["allow_logs"] else ()
        buttons = tuple((kind, self.logs.word(child, kind)) for kind in kinds)
        last = self.theirs(link) if buttons else None
        return SitterCard(
            child.called,
            link["sitter"],
            until,
            child.called[:1].upper(),
            *self.now_words(child, now),
            self.today(child, now),
            settings.sitter_routine,
            allergies,
            settings.good_to_know,
            settings.contacts,
            buttons,
            {kind: found for kind in kinds if (found := self.logs.card_choices(child.id, kind))},
            (last.key, undo_label(last)) if last is not None else None,
            self.logs.slider(child.id),
            {kind: self.logs.question(child.id, kind) for kind in kinds},
            self.services.store.household(SafetySettings).emergency_number,
        )

    def _todays(self, child: Child, now: datetime) -> list[ChildLog]:
        """Today's log only (since midnight)."""
        zone = self.logs.tz()
        start = datetime.combine(now.astimezone(zone).date(), time(), zone)
        return self.logs.between(child.id, start, now + timedelta(seconds=1))

    def now_words(self, child: Child, now: datetime) -> tuple[str, str, str, str]:
        """F93: how she is and for how long, her last feed and her last diaper, from today."""
        zone, last = self.logs.tz(), {}
        for entry in self._todays(child, now):
            if entry.kind == "away":  # KB13: what they know from here on is their own
                last.pop("sleep", None)
                continue
            last["sleep" if entry.kind in ("wake", "home") else entry.kind] = entry
        state = length = ""
        if slept := last.get("sleep"):
            state = "Asleep" if slept.kind == "sleep" else "Awake"
            length = tight_length(round((now - slept.at).total_seconds() / 60))
        fed = diaper = NONE_YET
        if feed := last.get("feed"):
            fed = ", ".join(filter(None, (wall_time(feed.at, zone), feed_words(feed))))
        if changed := last.get("diaper"):
            diaper = wall_time(changed.at, zone)
        return state, length, fed, diaper

    def today(self, child: Child, now: datetime) -> tuple[str, ...]:
        """Today's naps and doses, as plain lines."""
        zone = self.logs.tz()
        logs = self._todays(child, now)
        lines = _naps(logs, zone)
        doses = [e for e in logs if e.kind == "dose"]
        lines.extend(
            f"Given {what_words('dose', d.details)} at {wall_time(d.at, zone)}" for d in doses
        )
        return tuple(lines)

    def theirs(self, link: dict[str, Any]) -> ChildLog | None:
        """F91: the last log, when it's this sitter's and new enough to undo."""
        last = self.logs.undoable(int(link["child_id"]))
        return last if last is not None and last.by_name == _signed(link) else None

    def undo(self, token: str, key: str) -> bool:
        """F91: a sitter takes back their own last log."""
        link = self.live(token)
        if link is None or not link["allow_logs"]:
            return False
        last = self.theirs(link)
        if last is None or last.key != key:
            return False
        return self.logs.undo(last.child_id, key) is not None

    def log(self, token: str, kind: str, details: dict[str, str] | None = None) -> bool:
        """A sitter's tap, when the link allows it: logged as the sitter's. The details
        only as the card offers them (F91)."""
        link = self.live(token)
        if link is None or not link["allow_logs"] or kind not in LOGGABLE:
            return False
        child_id = int(link["child_id"])
        if self.logs.already(child_id, kind) is None:  # F90: a second tap changes nothing
            kept = details if details and self.logs.offers(child_id, kind, details) else {}
            self.logs.log(child_id, kind, kept, by_name=_signed(link))
        return True


def _signed(link: dict[str, Any]) -> str:
    """Whose log it is: 'Mom (sitter)'."""
    return f"{link['sitter']} (sitter)"


def _naps(logs: list[ChildLog], zone: object) -> list[str]:
    out, down = [], None
    for entry in logs:
        if entry.kind == "sleep":
            down = entry.at
        elif entry.kind in ("wake", "away", "home") and down is not None:
            out.append(f"Napped {wall_time(down, zone).removesuffix(' am').removesuffix(' pm')} "
                       f"to {wall_time(entry.at, zone)}")  # fmt: skip
            down = None
    if down is not None:
        out.append(f"Asleep since {wall_time(down, zone)}")
    return out


# ----- the tool -----------------------------------------------------------------------

_UNTIL = re.compile(
    r"^(?:(?P<day>today|tonight|tomorrow)\s*)?(?:(?:at|until|till)\s*)?"
    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[ap])?\.?m?\.?$"
)


def until_from_words(words: str, now: datetime, zone: Any) -> datetime:
    """'11pm', 'tonight at 11', 'tomorrow 6pm', '' (the end of today). A time without am or
    pm is the next one to come."""
    said = " ".join(words.lower().split())
    local = now.astimezone(zone)
    if said in ("", "today", "tonight"):
        return datetime.combine(local.date(), time(23, 59), zone)
    match = _UNTIL.match(said)
    if match is None:
        raise ValueError(words)
    hour, minute = int(match["h"]), int(match["m"] or 0)
    if hour > 23 or minute > 59:
        raise ValueError(words)
    day: date = local.date() + timedelta(days=1 if match["day"] == "tomorrow" else 0)
    if match["ap"]:
        hours = [hour % 12 + (12 if match["ap"] == "p" else 0)]
    elif hour <= 12:
        hours = [hour % 12, hour % 12 + 12]
    else:
        hours = [hour]
    moments = [
        datetime.combine(day + timedelta(days=extra), time(h, minute), zone)
        for extra in (0, 1)
        for h in hours
    ]
    future = [m for m in moments if m > local]
    return min(future)


@tool(
    "sitter_card",
    "A read-only card for grandparents or a sitter looking after the baby, as a link that stops "
    "working at the end ('make a sitter card for Mom, until 11'). It shows the baby's routine, "
    "allergies and who to call from the Baby settings, and today's log, nothing older. action "
    "make: sitter (their name), until (their words: '11pm', 'tomorrow 6pm', '' for tonight), "
    "allow_logs (true only when they say the sitter may log feeds and naps). action stop: end the "
    "baby's sitter cards now. Send the link they're given as it is.",
    {
        "child": {"type": "string"},
        "action": {"type": "string", "enum": ["make", "stop"]},
        "sitter": {"type": "string"},
        "until": {"type": "string"},
        "allow_logs": {"type": "boolean"},
    },
)
async def sitter_card(ctx: ToolContext, args: dict[str, Any]) -> str:
    links = ctx.services.maybe(keys.sitter_links)
    if links is None:
        raise ToolFailed("The Baby module isn't on.")
    baby = which_baby(ctx, links.logs, str(args.get("child") or ""))
    try:
        if args["action"] == "stop":
            stopped = links.stop_all(ctx.member, baby)
            return f"Stopped {stopped} sitter card(s) for {baby.called}; the links don't open now."
        zone, now = links.logs.tz(), clock.now()
        try:
            ends = until_from_words(str(args.get("until") or ""), now, zone)
        except ValueError as exc:
            raise ToolFailed(f"Couldn't tell when '{args.get('until')}' is; ask them.") from exc
        sitter = str(args.get("sitter") or "")
        token = links.make(ctx.member, baby, sitter, ends, allow_logs=bool(args.get("allow_logs")))
    except (PermissionError, ValueError) as exc:
        raise ToolFailed(str(exc)) from exc
    logs = " They can log feeds, diapers and sleep on it." if args.get("allow_logs") else ""
    until = wall_time(ends, zone)
    return (
        f"Sitter card for {baby.called}, for {sitter or 'the sitter'}, until {until}: "
        f"{links.url(token)} It stops working then.{logs}"
    )
