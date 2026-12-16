"""PT6b: what Telegram tells a parcel's person (the Themi Package Tracking Plan, "A nudge
for problems").

`parcels.tell` runs every minute and tells the member whose email found a parcel, through
the outbox, kind `parcels`:

| What happened                          | Message                                | Priority |
| -------------------------------------- | -------------------------------------- | -------- |
| It moved to a problem                  | what happened, and "Want me to put a   | normal   |
|                                        | reminder in for the morning?" [Remind  |          |
|                                        | me]                                    |          |
| Someone has to sign for it, due today  | that, with its window                  | urgent   |
| Delivered ("Tell me when it's          | when it came, where it was left        | normal   |
| delivered", off by default)            |                                        |          |

Normal urgency keeps quiet hours, busy times and the daily limit; a signature needed today
goes at once, since waiting makes it useless. Once per parcel per problem: a problem is
told by its kind (attempted, or the carrier's words), so "attempted" then "held at the post
office" is two. Only fresh news is told (a problem or delivery from the last day), and
what's seen is kept as told even when the person's setting is off, so turning it on brings
no old news. Nothing for parcels only on the way or out for delivery: the wall covers
those. Food orders are FD's, not these.

Remind me stages a task through the trust tiers (`parcel_problem_remind`): "Look out for
the parcel from Chewy" (attempted) or "Check on the parcel from Chewy", at 9 the next
morning.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import Field

from themi import clock
from themi.accounts.preferences import Preferences
from themi.channels.events import Button
from themi.channels.outbox import Priority
from themi.core import keys
from themi.localtime import to_utc_iso
from themi_google import parcel_words
from themi_google.deliveries import Deliveries, Parcel
from themi_google.food_orders import PARCEL

if TYPE_CHECKING:
    from themi.accounts import Member
    from themi.autonomy.engine import ExecutionContext
    from themi.channels.events import InboundEvent
    from themi.core.services import Services

NAME = "parcels"
EVERY = timedelta(minutes=1)
FRESH = timedelta(days=1)  # older news isn't told
REMIND_AT = time(9, 0)
BUTTONS = "parcel_problem"
EXECUTOR = "parcels.problem_remind"
CATEGORY = "parcel_problem_remind"


class ParcelsPreferences(Preferences):
    """PT6b: what Telegram tells each person about their own parcels."""

    module: ClassVar[str] = NAME
    row_title: ClassVar[str] = "My parcels"
    row_intro: ClassVar[str] = (
        "Only parcels found in my email. The wall shows everyone's either way, by shop only."
    )
    parcel_problems: bool = Field(
        default=True,
        title="Tell me about problems",
        description=(
            "A message when a parcel found in my email can't be delivered or is held, and "
            "when one due today needs someone to sign for it. The wall shows them either way."
        ),
    )
    parcel_delivered: bool = Field(
        default=False,
        title="Tell me when it's delivered",
        description="A message when a parcel found in my email comes, and where it was left.",
    )

    def said(self) -> str:
        if self.parcel_problems and self.parcel_delivered:
            return "Problems and deliveries"
        if self.parcel_problems:
            return "Problems"
        return "Deliveries" if self.parcel_delivered else "No messages"


def problem_key(p: Parcel) -> str:
    """A problem by its kind: attempted, or the carrier's own words."""
    if parcel_words.ATTEMPTED.search(p.problem):
        return "problem:attempted"
    return "problem:" + " ".join(p.problem.casefold().split())[:80]


class ParcelNudges:
    def __init__(self, services: Services, deliveries: Deliveries) -> None:
        self.services = services
        self.deliveries = deliveries
        self.db = deliveries.db

    def install(self) -> None:
        self.services.button_handlers[BUTTONS] = self.on_button
        self.services.autonomy.executors.register(EXECUTOR)(self._remind)

    # ----- the job -------------------------------------------------------------------

    def _news(self, p: Parcel, now: datetime, today: date) -> tuple[str, str] | None:
        """(what, which setting) this parcel has to tell now, or None."""
        if p.status == "problem" and now - p.updated_at <= FRESH:
            return problem_key(p), "parcel_problems"
        if (
            p.signature
            and p.expected_day == today
            and p.status in ("on_the_way", "out_for_delivery")
        ):
            return f"signature:{today.isoformat()}", "parcel_problems"
        if p.status == "delivered" and now - (p.delivered_at or p.updated_at) <= FRESH:
            return "delivered", "parcel_delivered"
        return None

    def _told(self, parcel_id: int, what: str) -> bool:
        return (
            self.db.one(
                "SELECT 1 FROM parcel_told WHERE parcel_id = ? AND what = ?", (parcel_id, what)
            )
            is not None
        )

    async def run(self) -> int:
        """Scheduler job: tell each parcel's person what's new. Returns how many were sent."""
        now = clock.now()
        tz = self.deliveries.tz()
        today = now.astimezone(tz).date()
        sent = 0
        for p in self.deliveries.parcels(kind=PARCEL):
            news = self._news(p, now, today)
            if news is None or self._told(p.id, news[0]):
                continue
            what, setting = news
            self.db.execute(
                "INSERT INTO parcel_told (parcel_id, what, told_at) VALUES (?, ?, ?)",
                (p.id, what, to_utc_iso(now)),
            )
            member = self.services.store.get_member(p.member_id)
            prefs = self.services.store.preferences(member.id, ParcelsPreferences)
            if not getattr(prefs, setting):
                continue
            await self._send(member, p, what, today)
            sent += 1
        return sent

    async def _send(self, member: Member, p: Parcel, what: str, today: date) -> None:
        key = f"parcel-told:{p.id}:{what}"
        if what.startswith("problem:"):
            await self.services.outbox.send(
                member,
                parcel_words.problem_nudge(p, today),
                priority=Priority.NORMAL,
                kind=NAME,
                dedupe_key=key,
                buttons=[Button("Remind me", BUTTONS, {"parcel": p.id})],
            )
        elif what.startswith("signature:"):
            await self.services.outbox.send(
                member,
                parcel_words.signature_nudge(p),
                priority=Priority.URGENT,
                kind=NAME,
                dedupe_key=key,
            )
        else:
            await self.services.outbox.send(
                member,
                parcel_words.delivered_message(p, self.deliveries.tz()),
                priority=Priority.NORMAL,
                kind=NAME,
                dedupe_key=key,
            )

    # ----- Remind me -----------------------------------------------------------------

    def _when(self) -> tuple[date, str]:
        """The next 9 am, and how to say it."""
        local = clock.now().astimezone(self.deliveries.tz())
        if local.time() < REMIND_AT:
            return local.date(), "this morning at 9"
        return local.date() + timedelta(days=1), "tomorrow at 9 am"

    @staticmethod
    def _title(p: Parcel) -> str:
        if parcel_words.ATTEMPTED.search(p.problem):
            return f"Look out for the parcel from {p.shop}"
        return f"Check on the parcel from {p.shop}"

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        parcel = self.deliveries.get(int(event.button.payload.get("parcel", 0)))
        if parcel is None:
            text = "That parcel isn't followed any more."
        else:
            _, when = self._when()
            outcome = await self.services.autonomy.stage(
                CATEGORY,
                event.member,
                f'A reminder, "{self._title(parcel)}", {when}',
                {"parcel": parcel.id},
                EXECUTOR,
                interactive=True,
                requested=True,
            )
            text = outcome.message
        if event.button.message_id is not None:
            await self.services.outbox.edit(event.member, event.button.message_id, text, [])
        else:
            await self.services.outbox.send(event.member, text, priority=Priority.REPLY)

    async def _remind(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        """The staged reminder: a task for the next 9 am."""
        parcel = self.deliveries.get(int(payload["parcel"]))
        if parcel is None:
            return "That parcel isn't followed any more, so there's nothing to remind."
        if parcel.status == "delivered":
            return f"The parcel from {parcel.shop} has come, so no reminder."
        board = self.services.maybe(keys.taskboard)
        if board is None:
            return "Tasks aren't set up here, so there's no reminder to add."
        day, when = self._when()
        await board.create(
            ctx.member,
            self._title(parcel),
            "text",
            1,
            day,
            assignee=ctx.member,
            due_time=REMIND_AT,
            nudge=False,
        )
        return f"I'll remind you {when} about the parcel from {parcel.shop}."
