"""SL6: Themi's own state, written to the person's Slack status and Do Not Disturb.

Themi is the source of truth and never reads Slack's status back. Each minute it works out
where the person is, in this order:

- away: they're away on a trip (VA8). Status "Out of office, back <their day back>", which
  Slack clears at the end of that day; cleared by Themi when they're back sooner.
- focus: a block of time Themi put on their calendar for a task (K5) is on now. Status
  "Focusing", and Do Not Disturb until it ends.
- meeting: a timed, busy event with other people or a video link is on now. Status "In a
  meeting" until it ends.
- quiet: their quiet hours. Do Not Disturb until they end.
- none.

Slack is written only when that state changes, as a side effect through the trust tiers
(`slack_status`, automatic to start). A status carries Slack's own expiration, so it clears
itself on time; Themi clears what it set only when the state ended early (an event moved
or deleted), never a status the person set by hand in between.

Slack lets only a person's own token change their status, so this needs the user token
(`xoxp-`) of whoever installed the app, and works for that one person.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.accounts import Member
from themi.autonomy.engine import ExecutionContext
from themi.channels.slack_api import SlackApi, SlackError
from themi.energy.model import Load
from themi.localtime import in_quiet_hours, quiet_hours_end, start_of_local_day, to_utc_iso

if TYPE_CHECKING:
    from themi.core.services import Services

log = logging.getLogger(__name__)

CATEGORY = "slack_status"
EXECUTOR = "slack_status"
FOCUS = ("Focusing", ":dart:")
# EM5: a meeting-heavy day's evening, for the energy model
MEETING_HOURS = 3.0  # past this many hours of meetings in a day...
MEETING_POINTS = 4.0  # ...this many points per hour...
MEETING_CAP = 12.0  # ...at most
EVENING_FROM = 17  # from 5 pm, or the last meeting's end if later
MEETING = ("In a meeting", ":calendar:")
AWAY_EMOJI = ":palm_tree:"  # VA8


@dataclass(frozen=True)
class State:
    kind: str  # away, focus, meeting, quiet, none
    until: datetime | None = None

    @property
    def status(self) -> tuple[str, str] | None:
        if self.kind == "away" and self.until is not None:
            back = self.until - timedelta(seconds=1)  # the end of their day back
            return f"Out of office, back {back:%a} {back.day} {back:%b}", AWAY_EMOJI
        return {"focus": FOCUS, "meeting": MEETING}.get(self.kind)

    @property
    def dnd(self) -> bool:
        return self.kind in ("focus", "quiet")


NONE = State("none")


class SlackStatus:
    def __init__(self, services: Services, user_api: SlackApi) -> None:
        self.services = services
        self.db = services.store.db
        self.api = user_api
        self._user: str | None = None  # whose token it is (auth.test), once known

    # ----- whose -------------------------------------------------------------------------

    async def member(self) -> Member | None:
        """The member the user token belongs to, when they're paired on Slack."""
        if self._user is None:
            try:
                who = await self.api.call("auth.test")
            except SlackError as exc:
                log.warning("Slack's user token didn't work (%s); no status sync", exc.error)
                return None
            self._user = str(who.get("user_id") or "")
        return self.services.store.member_by_identity("slack", self._user) if self._user else None

    # ----- Themi's state -----------------------------------------------------------------

    def state(self, member: Member, now: datetime) -> State:
        if (away := self._away(member, now)) is not None:
            return away
        stamp = to_utc_iso(now)
        block = self.db.scalar(
            "SELECT MAX(ends_at) FROM task_blocks WHERE member_id = ? AND removed_at IS NULL "
            "AND starts_at <= ? AND ends_at > ?",
            (member.id, stamp, stamp),
        )
        if block:
            return State("focus", datetime.fromisoformat(block))
        if member.tracks("calendar"):
            meeting = self.db.scalar(
                "SELECT MAX(ends_at) FROM calendar_entries WHERE member_id = ? AND busy = 1 "
                "AND all_day = 0 AND (guests > 0 OR video = 1) AND starts_at <= ? "
                "AND ends_at > ?",
                (member.id, stamp, stamp),
            )
            if meeting:
                return State("meeting", datetime.fromisoformat(meeting))
        family = self.services.store.get_family()
        timezone = family.timezone if family else "UTC"
        if in_quiet_hours(member, now, timezone):
            return State("quiet", quiet_hours_end(member, now, timezone))
        return NONE

    def _away(self, member: Member, now: datetime) -> State | None:
        """VA8: away on a trip, until the end of the day they're back."""
        from themi.core import keys

        trips = self.services.maybe(keys.trips)
        trip = trips.away(member, now) if trips is not None else None
        if trips is None or trip is None:
            return None
        family = self.services.store.get_family()
        timezone = family.timezone if family else "UTC"
        back = start_of_local_day(trips.home(trip), timezone)
        return State("away", start_of_local_day(back + timedelta(hours=36), timezone))

    # ----- the energy model's load (EM5) -------------------------------------------------

    def meeting_loads(self, member: Member, start: datetime, end: datetime) -> list[Load]:
        """For the token's person only: a day with more than three hours of meetings takes
        a few points off that evening, per hour past three, capped."""
        if self._user is None or not member.tracks("calendar"):
            return []
        owner = self.services.store.member_by_identity("slack", self._user)
        if owner is None or owner.id != member.id:
            return []
        family = self.services.store.get_family()
        timezone = family.timezone if family else "UTC"
        found: list[Load] = []
        day = start_of_local_day(start, timezone)
        while day < end:
            next_day = start_of_local_day(day + timedelta(hours=36), timezone)
            rows = self.db.query(
                "SELECT starts_at, ends_at FROM calendar_entries WHERE member_id = ? AND busy = 1 "
                "AND all_day = 0 AND second = 0 AND (guests > 0 OR video = 1) AND starts_at < ? "
                "AND ends_at > ?",
                (member.id, to_utc_iso(next_day), to_utc_iso(day)),
            )
            hours = sum(
                (min(datetime.fromisoformat(r["ends_at"]), next_day)
                 - max(datetime.fromisoformat(r["starts_at"]), day)).total_seconds() / 3600
                for r in rows
            )  # fmt: skip
            if hours > MEETING_HOURS and rows:
                last = max(datetime.fromisoformat(r["ends_at"]) for r in rows)
                evening = max(last, day.replace(hour=EVENING_FROM))
                points = min(MEETING_CAP, MEETING_POINTS * (hours - MEETING_HOURS))
                found.append(Load(evening, next_day, points, "a meeting-heavy day"))
            day = next_day
        return found

    def _last(self, member: Member) -> tuple[State, bool, bool]:
        row = self.db.one("SELECT * FROM slack_status WHERE member_id = ?", (member.id,))
        if row is None:
            return NONE, False, False
        until = datetime.fromisoformat(row["until"]) if row["until"] else None
        return State(row["state"], until), bool(row["set_status"]), bool(row["set_dnd"])

    # ----- each minute -------------------------------------------------------------------

    async def tick(self) -> int:
        """Write a change of state to Slack. 1 when one was staged, else 0."""
        member = await self.member()
        if member is None:
            return 0
        now = clock.now()
        wanted = self.state(member, now)
        last, had_status, had_dnd = self._last(member)
        if (wanted.kind, wanted.until) == (last.kind, last.until):
            return 0
        early = last.until is not None and now < last.until  # ended before Slack clears it
        payload: dict[str, Any] = {}
        if (status := wanted.status) is not None:
            assert wanted.until is not None
            payload["status"] = {"text": status[0], "emoji": status[1],
                                 "expiration": int(wanted.until.timestamp())}  # fmt: skip
        elif had_status and early:
            payload["status"] = None  # clear what Themi set
        if wanted.dnd:
            assert wanted.until is not None
            payload["dnd_minutes"] = max(1, math.ceil((wanted.until - now).total_seconds() / 60))
        elif had_dnd and early:
            payload["dnd_minutes"] = 0  # end what Themi set
        self.db.execute(
            "INSERT INTO slack_status (member_id, state, until, set_status, set_dnd, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (member_id) DO UPDATE SET "
            "state = excluded.state, until = excluded.until, set_status = excluded.set_status, "
            "set_dnd = excluded.set_dnd, updated_at = excluded.updated_at",
            (member.id, wanted.kind, to_utc_iso(wanted.until) if wanted.until else None,
             int(wanted.status is not None), int(wanted.dnd), to_utc_iso(now)),
        )  # fmt: skip
        if not payload:
            return 0
        await self.services.autonomy.stage(
            CATEGORY, member, _summary(wanted), payload, EXECUTOR, expires=wanted.until
        )
        return 1

    # ----- the side effect ---------------------------------------------------------------

    async def execute(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        """Set or clear the status and Do Not Disturb; doing it twice is the same as once."""
        done = []
        if "status" in payload:
            status = payload["status"]
            profile = (
                {"status_text": status["text"], "status_emoji": status["emoji"],
                 "status_expiration": status["expiration"]}
                if status
                else {"status_text": "", "status_emoji": "", "status_expiration": 0}
            )  # fmt: skip
            await self.api.call("users.profile.set", profile=profile)
            done.append("status set" if status else "status cleared")
        if "dnd_minutes" in payload:
            minutes = int(payload["dnd_minutes"])
            if minutes > 0:
                await self.api.call("dnd.setSnooze", num_minutes=minutes)
                done.append(f"Do Not Disturb for {minutes} min")
            else:
                await self.api.call("dnd.endSnooze")
                done.append("Do Not Disturb ended")
        return ", ".join(done) or "nothing to change"


def _summary(state: State) -> str:
    words = {
        "away": "Show Out of office in Slack while you're away",
        "focus": "Show Focusing in Slack and turn on Do Not Disturb until the block ends",
        "meeting": "Show In a meeting in Slack until it ends",
        "quiet": "Turn on Do Not Disturb in Slack for your quiet hours",
        "none": "Clear the Slack status and Do Not Disturb Themi set",
    }
    return words[state.kind]
