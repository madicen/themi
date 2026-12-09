"""PD5: after Not there (the Themi Parcel Lookup and Doorstep Plan, "Not there: the
follow-up").

Someone tapped Not there on the wall's doorstep alert: the parcel says delivered, but no
one found it. Themi:

1. tells the person whose email found the parcel, once, through the outbox (normal urgency,
   so under quiet hours), with the carrier's "left at" words when it had them, and two
   buttons: Remind me and Found it;
2. looks at the tracking page once more, about 3 hours later and before 9 pm (the next
   morning when it's late), and says so only when the page says something new;
3. on Remind me, stages a task through the trust tiers: "Ask Heavys about the missing
   parcel", for 9 am the next day;
4. on Found it (here or on the wall), marks it collected, and the follow-up ends.

Nothing is sent to the shop or the carrier: drafting that is a later decision.

FD2: a food order (DoorDash and the like) gets one message saying where to ask (the
Dasher, in the app, for 30 minutes after the drop-off) and only Found it: there's no
tracking page to look at again, and a lost dinner isn't tomorrow's job.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from themi import clock
from themi.channels.events import Button
from themi.channels.outbox import Priority
from themi.core import keys
from themi.localtime import to_utc_iso
from themi_google import parcel_words
from themi_google.deliveries import Deliveries, Parcel
from themi_google.food_orders import FOOD, SUPPORT

if TYPE_CHECKING:
    from themi.autonomy.engine import ExecutionContext
    from themi.channels.events import InboundEvent
    from themi.core.services import Services
    from themi_google.parcel_pages import ParcelPages

log = logging.getLogger(__name__)

AGAIN = timedelta(hours=3)  # the one more look after Not there
LAST = time(20, 45)  # ...before 9 pm; later than this, the next morning
MORNING = time(8, 0)
REMIND_AT = time(9, 0)
BUTTONS = "parcel_missing"
EXECUTOR = "parcels.remind"
CATEGORY = "parcel_remind"
EVERY = timedelta(minutes=15)
DASHER = timedelta(minutes=30)  # FD2: DoorDash's Dasher can be messaged this long after


def missing_message(p: Parcel, tz: Any) -> str:
    """The message after Not there (mockup frame 5)."""
    said = ""
    if p.delivered_at is not None:
        said = f" at {parcel_words.clock(f'{p.delivered_at.astimezone(tz):%H:%M}')}"
    lines = [
        f"The parcel from {p.shop} says it was delivered{said}, but someone at home tapped "
        "Not there."
    ]
    if p.left_at:
        lines.append(
            f"{parcel_words.carrier_name(p)}'s page says it was left at the {p.left_at.lower()}. "
            "It might be by a side door or with a neighbour."
        )
    else:
        lines.append("It might be by a side door or with a neighbour.")
    looks = (
        "I'll look at the tracking page again later and tell you if it changes. "
        if (p.tracking_url)
        else ""
    )
    lines.append(f"{looks}Want a reminder to ask {p.shop} tomorrow morning if it hasn't turned up?")
    return "\n\n".join(lines)


def _hm(moment: datetime, tz: Any) -> str:
    local = moment.astimezone(tz)
    return f"{local.hour % 12 or 12}:{local.minute:02d}"


def food_missing_message(p: Parcel, tz: Any) -> str:
    """FD2: the message after Not there on a food order."""
    said = f"The {p.shop} order isn't at the door."
    if p.service == "DoorDash" and p.delivered_at is not None:
        until = p.delivered_at + DASHER
        if clock.now() < until:
            return (
                f"{said} You can message the Dasher in the DoorDash app until "
                f"{_hm(until, tz)}; after that, DoorDash support can help."
            )
        return f"{said} DoorDash support can help, in the DoorDash app."
    if p.service in SUPPORT:  # FD6: Safeway
        return f"{said} {p.service}'s customer support can help: {SUPPORT[p.service]}."
    if p.service:
        return f"{said} You can reach them in the {p.service} app."
    return said


class ParcelFollowUp:
    def __init__(
        self, services: Services, deliveries: Deliveries, pages: ParcelPages | None = None
    ) -> None:
        self.services = services
        self.deliveries = deliveries
        self.db = deliveries.db
        self.pages = pages

    def install(self) -> None:
        self.deliveries.not_there_listeners.append(self.on_not_there)
        self.services.button_handlers[BUTTONS] = self.on_button
        self.services.autonomy.executors.register(EXECUTOR)(self._remind)

    # ----- Not there -----------------------------------------------------------------

    def _next_look(self, now: datetime) -> datetime:
        tz = self.deliveries.tz()
        local = now.astimezone(tz)
        last = datetime.combine(local.date(), LAST, tz)
        at = now + AGAIN
        if at <= last:
            return at
        if now + timedelta(minutes=30) <= last:
            return last
        return datetime.combine(local.date() + timedelta(days=1), MORNING, tz)

    async def on_not_there(self, parcel_id: int) -> None:
        """Someone tapped Not there: tell the person, and plan one more look."""
        parcel = self.deliveries.get(parcel_id)
        if parcel is None or parcel.missing_at is None:
            return
        member = self.services.store.get_member(parcel.member_id)
        if parcel.kind == FOOD:  # FD2: where to ask, and Found it; no look, no reminder
            await self.services.outbox.send(
                member,
                food_missing_message(parcel, self.deliveries.tz()),
                priority=Priority.NORMAL,
                kind="parcels",
                dedupe_key=f"parcel-missing:{parcel.id}:{to_utc_iso(parcel.missing_at)}",
                buttons=[Button("Found it", BUTTONS, {"parcel": parcel.id, "do": "found"})],
            )
            return
        look = self._next_look(clock.now()) if parcel.tracking_url and self.pages else None
        self.db.execute(
            "UPDATE parcels SET follow_up_at = ? WHERE id = ?",
            (to_utc_iso(look) if look else None, parcel.id),
        )
        payload = {"parcel": parcel.id}
        await self.services.outbox.send(
            member,
            missing_message(parcel, self.deliveries.tz()),
            priority=Priority.NORMAL,
            kind="parcels",
            dedupe_key=f"parcel-missing:{parcel.id}:{to_utc_iso(parcel.missing_at)}",
            buttons=[
                Button("Remind me", BUTTONS, {**payload, "do": "remind"}),
                Button("Found it", BUTTONS, {**payload, "do": "found"}),
            ],
        )

    # ----- the one more look ---------------------------------------------------------

    async def run(self) -> int:
        """Scheduler job: the one more look for parcels marked Not there; returns how many
        were looked at."""
        now = clock.now()
        rows = self.db.query(
            "SELECT id FROM parcels WHERE follow_up_at IS NOT NULL AND follow_up_at <= ? "
            "AND missing_at IS NOT NULL",
            (to_utc_iso(now),),
        )
        looked = 0
        for row in rows:
            parcel = self.deliveries.get(row["id"])
            self.db.execute("UPDATE parcels SET follow_up_at = NULL WHERE id = ?", (row["id"],))
            if parcel is None or self.pages is None:
                continue
            looked += 1
            found = await self.pages.read_now(parcel)
            if found is None:
                continue
            news = ""
            if found.status != "delivered":
                what = found.problem or parcel_words.STATUS_WORDS.get(found.status, found.status)
                news = f"{parcel_words.carrier_name(parcel)}'s page now says: {what}."
            elif found.left_at and found.left_at.lower() != parcel.left_at.lower():
                news = (
                    f"{parcel_words.carrier_name(parcel)}'s page now says it was left at the "
                    f"{found.left_at.lower()}."
                )
                self.db.execute(
                    "UPDATE parcels SET left_at = ? WHERE id = ?", (found.left_at, parcel.id)
                )
            if news:
                member = self.services.store.get_member(parcel.member_id)
                await self.services.outbox.send(
                    member,
                    f"News on the missing parcel from {parcel.shop}: {news}",
                    priority=Priority.NORMAL,
                    kind="parcels",
                    dedupe_key=f"parcel-missing-news:{parcel.id}",
                    buttons=[Button("Found it", BUTTONS, {"parcel": parcel.id, "do": "found"})],
                )
        return looked

    # ----- the buttons ---------------------------------------------------------------

    async def on_button(self, event: InboundEvent) -> None:
        assert event.button is not None
        payload = event.button.payload
        parcel = self.deliveries.get(int(payload.get("parcel", 0)))
        if parcel is None:
            text = "That parcel isn't followed any more."
        elif payload.get("do") == "found":
            self.deliveries.collected([parcel.id])
            self.db.execute("UPDATE parcels SET follow_up_at = NULL WHERE id = ?", (parcel.id,))
            text = (
                f"Glad the {parcel.shop} order turned up."
                if parcel.kind == FOOD
                else f"Glad the parcel from {parcel.shop} turned up."
            )
        else:
            outcome = await self.services.autonomy.stage(
                CATEGORY,
                event.member,
                f"A reminder to ask {parcel.shop} about the missing parcel, tomorrow at 9 am",
                {"parcel": parcel.id},
                EXECUTOR,
                interactive=True,
                requested=True,
            )
            text = outcome.message
        keep: list[Button] = []
        if parcel is not None and payload.get("do") != "found":  # Found it stays to tap
            keep = [Button("Found it", BUTTONS, {"parcel": parcel.id, "do": "found"})]
        if event.button.message_id is not None:
            await self.services.outbox.edit(event.member, event.button.message_id, text, keep)
        else:
            await self.services.outbox.send(event.member, text, priority=Priority.REPLY)

    async def _remind(self, payload: dict[str, Any], ctx: ExecutionContext) -> str:
        """The staged reminder: a task for tomorrow at 9 am to ask the shop."""
        parcel = self.deliveries.get(int(payload["parcel"]))
        if parcel is None:
            return "That parcel isn't followed any more, so there's nothing to remind."
        if parcel.collected_at is not None:
            return f"The parcel from {parcel.shop} turned up, so no reminder."
        board = self.services.maybe(keys.taskboard)
        if board is None:
            return "Tasks aren't set up here, so there's no reminder to add."
        tomorrow: date = clock.now().astimezone(self.deliveries.tz()).date() + timedelta(days=1)
        await board.create(
            ctx.member,
            f"Ask {parcel.shop} about the missing parcel",
            "text",
            1,
            tomorrow,
            assignee=ctx.member,
            due_time=REMIND_AT,
            nudge=False,
        )
        return f"I'll remind you tomorrow at 9 am to ask {parcel.shop} about it."
