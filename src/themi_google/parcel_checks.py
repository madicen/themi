"""PT5: asking the carriers about parcels on a schedule (the Themi Package Tracking Plan,
Part 3, "When Themi asks").

`parcels.check` runs every 5 minutes (PD3; it was 15), 7 am to 9 pm in the family's time
zone, and asks
about at most `PER_RUN` parcels that are due a look, those never looked at first:

| Parcel                                   | Asked                    |
| ---------------------------------------- | ------------------------ |
| Just found by number, or news by email   | at the next run          |
| On the way, due later                    | every 6 hours            |
| Due today, or out for delivery           | every hour               |
| A problem                                | every 2 hours            |
| Delivered, or no news in 21 days         | never again              |
| Amazon, or no carrier with keys          | never: email only        |

PD2: a parcel from a carrier with no API here (UniUni, Veho...) whose email gave a tracking
link is looked at the same way through its page (`ParcelPages`), until 3 looks running get
no page; the big four's pages are never read.

A lookup is a read: it sends the tracking number only and goes through no trust tier. What
the carrier says is the newest fact (`Fact.at` is now), applied by `Deliveries.record`'s
rules; a parcel the carrier says nothing new about is only marked as looked at, so its
"no news" age keeps counting. A number that two carriers' patterns both fit is asked of
each carrier with keys until one knows it, which settles the carrier. A carrier that
fails (`CarrierError`) leaves the parcel for its next turn.
"""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING

from themi import clock
from themi.connectors.carriers import Carrier, CarrierError, NotFound, Tracking
from themi.localtime import to_utc_iso
from themi_google.deliveries import Deliveries, Fact, Parcel, says_nothing_new
from themi_google.parcel_pages import GIVE_UP, PageBudget, ParcelPages, web_carrier

if TYPE_CHECKING:
    from collections.abc import Mapping

log = logging.getLogger(__name__)

EVERY = timedelta(minutes=5)  # PD3: often enough for a 20-minute pace; a run is a query
PER_RUN = 20
STARTS, ENDS = time(7, 0), time(21, 0)
LATER = timedelta(hours=6)
SOON = timedelta(hours=1)
TROUBLE = timedelta(hours=2)
QUIET = timedelta(days=21)
# PD3: the pace of a parcel followed by its tracking page (the plan's "When Themi looks").
# Plain fetches are free, so a page that reads plainly is looked at more often than one
# Tavily has to render (2 credits a call).
OUT_PLAIN, OUT_RENDER = timedelta(minutes=20), timedelta(minutes=45)
WINDOW_PLAIN, WINDOW_RENDER = timedelta(minutes=15), timedelta(minutes=30)
NARROW = timedelta(hours=3)  # a window this short or shorter is looked at closely
AFTER_WINDOW = timedelta(minutes=30)  # looks go on this long past a window ending after 9
SLOW = timedelta(minutes=90)  # renders past 75% of the month's share
EVERY_OTHER_DAY = timedelta(hours=44)


class ParcelChecks:
    def __init__(
        self,
        deliveries: Deliveries,
        carriers: Mapping[str, Carrier],
        pages: ParcelPages | None = None,
        budget: PageBudget | None = None,
    ) -> None:
        self.deliveries = deliveries
        self.db = deliveries.db
        self.carriers = dict(carriers)
        self.pages = pages  # PD2: tracking pages, for carriers with no API
        self.budget = budget  # PD3: the month's Tavily share
        self._checked: dict[int, datetime | None] = {}

    # ----- what's due ---------------------------------------------------------------

    def askable(self, parcel: Parcel) -> list[str]:
        """The carriers with keys this parcel could be asked of; [] for none."""
        return [c for c in parcel.carriers if c in self.carriers]

    def by_page(self, parcel: Parcel) -> bool:
        """PD2: whether this parcel is followed through its tracking page."""
        return (
            self.pages is not None
            and web_carrier(parcel)
            and parcel.page_failures < GIVE_UP
            and not self.askable(parcel)
        )

    def pace(self, parcel: Parcel, now: datetime) -> timedelta | None:
        """How often it's asked about now; None for never again."""
        if parcel.status == "delivered" or not parcel.number:
            return None
        if not self.askable(parcel) and not self.by_page(parcel):
            return None
        if now - parcel.updated_at > QUIET:
            return None
        if parcel.status == "problem":
            return TROUBLE
        today = now.astimezone(self.deliveries.tz()).date()
        if parcel.status == "out_for_delivery" or parcel.expected_day == today:
            return SOON
        return LATER

    def _at(self, now: datetime, hour: int, minute: int = 0) -> datetime:
        tz = self.deliveries.tz()
        return datetime.combine(now.astimezone(tz).date(), time(hour, minute), tz)

    def _window(self, parcel: Parcel, now: datetime) -> tuple[datetime | None, datetime | None]:
        """Today's delivery window as moments, when the parcel has one for today."""
        today = now.astimezone(self.deliveries.tz()).date()
        if parcel.status != "out_for_delivery" and parcel.expected_day != today:
            return None, None

        def moment(hhmm: str) -> datetime | None:
            return self._at(now, int(hhmm[:2]), int(hhmm[3:])) if hhmm else None

        return moment(parcel.window_start), moment(parcel.window_end)

    def open_until(self, parcel: Parcel, now: datetime) -> datetime:
        """PD3: looks run until 9 pm, or 30 minutes past a window that ends later."""
        ends = self._at(now, ENDS.hour)
        _, window_end = self._window(parcel, now)
        if window_end is not None and window_end + AFTER_WINDOW > ends:
            return window_end + AFTER_WINDOW
        return ends

    def renders(self, parcel: Parcel) -> bool:
        """PD3: whether this parcel's page needs Tavily (its site is known to)."""
        return self.pages is not None and self.pages.needs_render(self.pages.page_host(parcel))

    def page_due(self, parcel: Parcel, now: datetime, checked: datetime | None) -> bool:
        """PD3: whether a parcel followed by its page is due a look now (the plan's table)."""
        if not (self._at(now, STARTS.hour) <= now < self.open_until(parcel, now)):
            return False
        if checked is None:
            return True
        render = self.renders(parcel)
        slow = render and self.budget is not None and self.budget.slow()
        since = now - checked
        local = now.astimezone(self.deliveries.tz())
        today = local.date()

        def slots(*hours: int) -> bool:
            return any(checked < self._at(now, h) <= now for h in hours)

        if parcel.status == "problem":
            return False if slow else (slots(8, 14) if render else since >= TROUBLE)
        if parcel.status == "out_for_delivery":
            start, end = self._window(parcel, now)
            narrow = (
                start is not None
                and end is not None
                and end - start <= NARROW
                and start - AFTER_WINDOW <= now <= end
            )
            if narrow:
                every = WINDOW_RENDER if render else WINDOW_PLAIN
            else:
                every = OUT_RENDER if render else OUT_PLAIN
            return since >= (max(every, SLOW) if slow else every)
        if parcel.expected_day == today:
            if slow:
                return since >= SLOW
            return slots(7, 9, 11, 13) if render else (slots(7) or since >= SOON)
        if slow:
            return False  # past 75% of the share: only today's parcels are rendered
        if parcel.expected_day == today + timedelta(days=1):
            return slots(18) if render else slots(8, 18)
        return slots(8) and since >= EVERY_OTHER_DAY if render else slots(8)

    def morning_render(self, parcel: Parcel, now: datetime) -> bool:
        """PD3: a page that reads plainly is rendered once on the morning it's due, at the
        7 o'clock look, when it has no window: Tavily's render shows "Arriving today by
        10pm" where a plain read may not."""
        today = now.astimezone(self.deliveries.tz()).date()
        checked = self._checked.get(parcel.id)
        return (
            not self.renders(parcel)
            and parcel.expected_day == today
            and parcel.status == "on_the_way"
            and not parcel.window_end
            and (checked is None or checked < self._at(now, STARTS.hour))
        )

    def due(self, now: datetime) -> list[Parcel]:
        """The parcels due a look, never-looked-at and email news first, then the longest
        since their last look."""
        rows = self.db.query(
            "SELECT id, checked_at, look_after FROM parcels WHERE status != 'delivered' "
            "AND number != ''"
        )
        marks = {r["id"]: (r["checked_at"], r["look_after"]) for r in rows}
        found: list[tuple[int, datetime, Parcel]] = []
        api_open = self._at(now, STARTS.hour) <= now < self._at(now, ENDS.hour)
        for parcel in self.deliveries.parcels(marks):
            pace = self.pace(parcel, now)
            if pace is None:
                continue
            raw, look_after = marks[parcel.id]
            checked = datetime.fromisoformat(raw) if raw else None
            self._checked[parcel.id] = checked
            news = look_after and datetime.fromisoformat(look_after) <= now
            if self.by_page(parcel):
                if news and self.page_due(parcel, now, None):
                    found.append((0, datetime.min.replace(tzinfo=now.tzinfo), parcel))
                elif self.page_due(parcel, now, checked):
                    first = datetime.min.replace(tzinfo=now.tzinfo)
                    found.append((0 if checked is None else 1, checked or first, parcel))
                continue
            if not api_open:
                continue
            if checked is None or news:
                found.append((0, datetime.min.replace(tzinfo=now.tzinfo), parcel))
            elif now - checked >= pace:
                found.append((1, checked, parcel))
        found.sort(key=lambda f: (f[0], f[1], f[2].id))
        return [p for _, _, p in found]

    # ----- the job ------------------------------------------------------------------

    async def run(self) -> int:
        """Scheduler job: ask about what's due. Returns how many parcels were looked up."""
        now = clock.now()
        if now.astimezone(self.deliveries.tz()).time() < STARTS:
            return 0
        due = self.due(now)[:PER_RUN]
        pages = [p for p in due if self.by_page(p)]
        for parcel in due:
            if parcel not in pages:
                await self.look(parcel)
        if pages:
            await self.read_pages(pages)
        return len(due)

    async def read_pages(self, parcels: list[Parcel]) -> None:
        """PD2: read these parcels' tracking pages (renders batched), then mark them."""
        assert self.pages is not None
        now = clock.now()
        rendered = {p.id for p in parcels if self.morning_render(p, now)}
        try:
            await self.pages.look(parcels, rendered=rendered)
        finally:
            for parcel in parcels:
                self.db.execute(
                    "UPDATE parcels SET checked_at = ?, look_after = NULL WHERE id = ?",
                    (to_utc_iso(now), parcel.id),
                )

    async def look(self, parcel: Parcel) -> None:
        """Ask the parcel's carrier (each possible one, until one knows it)."""
        now = clock.now()
        try:
            for name in self.askable(parcel):
                try:
                    tracking = await self.carriers[name].track(parcel.number)
                except NotFound:
                    continue
                self._apply(parcel, name, tracking)
                return
        except CarrierError as exc:
            log.info("A carrier couldn't answer about parcel %s: %s", parcel.id, exc)
        finally:
            self.db.execute(
                "UPDATE parcels SET checked_at = ?, look_after = NULL WHERE id = ?",
                (to_utc_iso(now), parcel.id),
            )

    def _apply(self, parcel: Parcel, carrier: str, tracking: Tracking) -> None:
        fact = Fact(
            shop=parcel.shop,
            status=tracking.status,
            at=clock.now(),
            number=parcel.number,
            carriers=(carrier,),
            day=tracking.expected_day,
            problem=tracking.problem,
            source="lookup",
            window_start=tracking.window_start,
            window_end=tracking.window_end,
            delivered_at=tracking.delivered_at,
            left_at=tracking.left_at,
            signature=tracking.signature,
        )
        if says_nothing_new(parcel, fact):
            if parcel.carrier != carrier:  # settled: it was "fedex usps"
                self.db.execute("UPDATE parcels SET carrier = ? WHERE id = ?", (carrier, parcel.id))
            return
        self.deliveries.record(parcel.member_id, fact)
