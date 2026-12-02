"""Core's own condition for the learned modifiers (EM6): a late night before.

Read from the message log under the "rest hints" switch: a message from them between 00:30
and 05:00 local, and another between 05:00 and 08:00 the same morning. Only the times are
read, never what was said.
"""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from themi.accounts import AccountStore, Member
from themi.localtime import to_utc_iso

REST_HINTS = (
    "rest_hints",
    "The time of your first and last message each day (never what they say)",
    "rest hints",
)
LATE_FROM, NIGHT_ENDS, EARLY_BY = time(0, 30), time(5), time(8)


def late_night(store: AccountStore, timezone: str):
    tz = ZoneInfo(timezone)

    def held(member: Member, day: date) -> bool:
        def said_between(start: time, end: time) -> bool:
            return bool(
                store.db.scalar(
                    "SELECT COUNT(*) FROM message_log WHERE member_id = ? AND direction = 'in' "
                    "AND created_at >= ? AND created_at < ?",
                    (
                        member.id,
                        to_utc_iso(datetime.combine(day, start, tz)),
                        to_utc_iso(datetime.combine(day, end, tz)),
                    ),
                )
            )

        return said_between(LATE_FROM, NIGHT_ENDS) and said_between(NIGHT_ENDS, EARLY_BY)

    return held
