"""PD3: when Themi looks at a parcel's tracking page, and the month's Tavily share (the
Themi Parcel Lookup and Doorstep Plan, "When Themi looks" and "The monthly budget")."""

from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.modules import bare_services
from tests.fixtures.family import SeededFamily
from themi import clock
from themi_google.deliveries import Deliveries, Fact, Parcel
from themi_google.parcel_checks import ParcelChecks
from themi_google.parcel_pages import (
    DAY_CAP,
    PAGES_METER_KEY,
    SEARCH_METER_KEY,
    PageBudget,
    ParcelPages,
)

LA = ZoneInfo("America/Los_Angeles")
DAY = date(2026, 11, 28)  # a Saturday; the family is in Los Angeles
PLAIN = "https://track.flexport.com/UUS6BJ0000000017209"
RENDERED = "https://track.shipveho.com/#/trackingId/VHA6DDPPWDQXZG"


def at(hhmm: str, day: date = DAY) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=LA).astimezone(UTC)


def hhmm(moment: datetime) -> str:
    return f"{moment.astimezone(LA):%H:%M}"


class Recorder(ParcelPages):
    """A page reader that plays the drawn day: out for delivery from 9 am, delivered at
    3:42 pm. It records each look: when, which parcel, and whether it was rendered."""

    def __init__(self, deliveries: Deliveries, renders: set[str]) -> None:
        super().__init__(deliveries, None)
        self.render_hosts = renders
        self.looks: list[tuple[str, int, bool]] = []

    def needs_render(self, host: str) -> bool:
        return host in self.render_hosts

    async def look(
        self, parcels: list[Parcel], *, render: bool = True, rendered: Collection[int] = ()
    ) -> int:
        now = clock.now()
        for p in parcels:
            by_tavily = self.needs_render(self.page_host(p)) or p.id in rendered
            self.looks.append((hhmm(now), p.id, by_tavily))
            status = (
                "delivered"
                if now >= at("15:42")
                else ("out_for_delivery" if now >= at("09:00") else "on_the_way")
            )
            if status != p.status:
                self.deliveries.record(
                    p.member_id,
                    Fact(
                        shop=p.shop,
                        status=status,
                        at=now,
                        number=p.number,
                        carriers=tuple(p.carriers),
                        day=DAY,
                        source="page",
                        delivered_at=at("15:42") if status == "delivered" else None,
                    ),
                )
        return len(parcels)


@pytest.fixture
def deliveries(family: SeededFamily) -> Deliveries:
    clock.freeze(at("06:00"))
    return Deliveries(bare_services(family.store))


def add(deliveries: Deliveries, family: SeededFamily, number: str, url: str, **kw: Any) -> Parcel:
    fact = Fact(
        shop=kw.pop("shop", "Heavys"),
        status=kw.pop("status", "on_the_way"),
        at=kw.pop("since", at("06:00") - timedelta(days=2)),
        number=number,
        carriers=(kw.pop("carrier", "uniuni"),),
        link=url,
        **kw,
    )
    found = deliveries.record(family.erin.id, fact)
    assert found is not None
    return found


def mark_looked(deliveries: Deliveries, parcel: Parcel, moment: datetime) -> None:
    deliveries.db.execute(
        "UPDATE parcels SET checked_at = ?, look_after = NULL WHERE id = ?",
        (moment.isoformat(), parcel.id),
    )


async def test_the_drawn_delivery_day(deliveries: Deliveries, family: SeededFamily) -> None:
    """The plan's picture: a page needing Tavily, and one that reads plainly, both out for
    delivery by 9 am and delivered at 3:42 pm."""
    rendered = add(deliveries, family, "VHA6DDPPWDQXZG", RENDERED, carrier="shipveho", day=DAY)
    plain = add(deliveries, family, "UUS6BJ0000000017209", PLAIN, day=DAY)
    for p in (rendered, plain):
        mark_looked(deliveries, p, at("20:00", DAY - timedelta(days=1)))
    reader = Recorder(deliveries, {"track.shipveho.com"})
    checks = ParcelChecks(deliveries, {}, reader)
    moment = at("06:55")
    while moment <= at("16:30"):
        clock.freeze(moment)
        await checks.run()
        moment += timedelta(minutes=5)

    looks = {
        pid: [(t, r) for t, p, r in reader.looks if p == pid] for pid in (rendered.id, plain.id)
    }
    assert [t for t, _ in looks[rendered.id]] == [
        "07:00", "09:00", "09:45", "10:30", "11:15", "12:00",
        "12:45", "13:30", "14:15", "15:00", "15:45",
    ]  # fmt: skip
    assert all(r for _, r in looks[rendered.id])  # 11 renders: 22 credits
    plain_times = [t for t, _ in looks[plain.id]]
    assert plain_times[:4] == ["07:00", "08:00", "09:00", "09:20"]
    assert plain_times[-2:] == ["15:40", "16:00"]
    assert [t for t, r in looks[plain.id] if r] == ["07:00"]  # one render, for the window
    for pid, seen in ((rendered.id, "15:45"), (plain.id, "16:00")):
        p = deliveries.get(pid)
        assert p is not None and p.status == "delivered"
        assert [t for t, _ in looks[pid]][-1] == seen  # and no look after


def page_due(checks: ParcelChecks, p: Parcel, now: str, last: str | None, day: date = DAY) -> bool:
    return checks.page_due(p, at(now), at(last, day) if last else None)


@pytest.mark.parametrize(
    ("kw", "now", "last", "plain", "rendered"),
    [
        # on its way, due after tomorrow: plain at 8 am; rendered at 8 am every other day
        ({"day": DAY + timedelta(days=3)}, "08:00", "08:00@-1", True, False),
        ({"day": DAY + timedelta(days=3)}, "08:00", "08:00@-2", True, True),
        ({"day": DAY + timedelta(days=3)}, "12:00", "08:00", False, False),
        # due tomorrow: plain at 8 am and 6 pm; rendered at 6 pm
        ({"day": DAY + timedelta(days=1)}, "08:05", "18:00@-1", True, False),
        ({"day": DAY + timedelta(days=1)}, "18:00", "08:05", True, True),
        # due today, not out yet: plain at 7 then hourly; rendered at 7, 9, 11 and 1
        ({"day": DAY}, "08:00", "07:00", True, False),
        ({"day": DAY}, "09:00", "08:00", True, True),
        ({"day": DAY}, "14:00", "13:00", True, False),
        # out for delivery: plain every 20 minutes, rendered every 45
        ({"day": DAY, "status": "out_for_delivery"}, "10:20", "10:00", True, False),
        ({"day": DAY, "status": "out_for_delivery"}, "10:45", "10:00", True, True),
        # out, inside a window of 3 hours or less: plain every 15, rendered every 30
        (
            {
                "day": DAY,
                "status": "out_for_delivery",
                "window_start": "14:00",
                "window_end": "16:00",
            },
            "14:30",
            "14:00",
            True,
            True,
        ),
        # a problem: plain every 2 hours; rendered at 8 am and 2 pm
        ({"day": DAY, "status": "problem"}, "10:00", "08:00", True, False),
        ({"day": DAY, "status": "problem"}, "14:00", "10:00", True, True),
        # before 7 and after 9: never
        ({"day": DAY, "status": "out_for_delivery"}, "06:50", "06:00@-1", False, False),
        ({"day": DAY, "status": "out_for_delivery"}, "21:00", "20:00", False, False),
        # ...unless a window runs later: looks go on 30 minutes past it
        (
            {"day": DAY, "status": "out_for_delivery", "window_end": "22:00"},
            "22:15",
            "21:40",
            True,
            False,
        ),
        (
            {"day": DAY, "status": "out_for_delivery", "window_end": "22:00"},
            "22:20",
            "21:30",
            True,
            True,
        ),
    ],
)
def test_each_row_of_the_pace(
    deliveries: Deliveries,
    family: SeededFamily,
    kw: dict[str, Any],
    now: str,
    last: str,
    plain: bool,
    rendered: bool,
) -> None:
    clock.freeze(at(now))
    when, _, back = last.partition("@")
    day = DAY + timedelta(days=int(back)) if back else DAY
    reader = Recorder(deliveries, {"track.shipveho.com"})
    checks = ParcelChecks(deliveries, {}, reader)
    p_plain = add(deliveries, family, "UUS6BJ0000000017209", PLAIN, **dict(kw))
    p_render = add(deliveries, family, "VHA6DDPPWDQXZG", RENDERED, carrier="shipveho", **dict(kw))
    assert page_due(checks, p_plain, now, when, day) is plain
    assert page_due(checks, p_render, now, when, day) is rendered


def test_the_share_slows_then_stops_renders(deliveries: Deliveries, family: SeededFamily) -> None:
    usage = deliveries.services.usage
    budget = PageBudget(usage, 200)
    assert budget.allows(2) and not budget.slow()
    clock.freeze(at("12:00", DAY - timedelta(days=1)))  # earlier this month
    usage.count(PAGES_METER_KEY, 150)
    clock.freeze(at("11:00"))
    assert budget.slow() and budget.allows(2)
    reader = Recorder(deliveries, {"track.shipveho.com"})
    checks = ParcelChecks(deliveries, {}, reader, budget)
    later = add(
        deliveries,
        family,
        "VHA6DDPPWDQXZG",
        RENDERED,
        carrier="shipveho",
        day=DAY + timedelta(days=3),
    )
    out = add(
        deliveries, family, "VHA6DDPPWDQXZ0", RENDERED + "0", carrier="shipveho",
        day=DAY, status="out_for_delivery",
    )  # fmt: skip
    clock.freeze(at("11:00"))
    two_days_ago = DAY - timedelta(days=2)
    assert not page_due(checks, later, "11:00", "08:00", two_days_ago)  # only today's now
    assert not page_due(checks, out, "11:00", "10:00")  # every 90 minutes now, not 45
    assert page_due(checks, out, "11:30", "10:00")
    clock.freeze(at("12:00", DAY - timedelta(days=1)))
    usage.count(PAGES_METER_KEY, 50)
    clock.freeze(at("11:00"))
    assert not budget.allows(2)  # the share is used


def test_a_days_ceiling_and_the_accounts_last_hundred(deliveries: Deliveries) -> None:
    usage = deliveries.services.usage
    budget = PageBudget(usage, 200)
    usage.count(PAGES_METER_KEY, DAY_CAP - 1)
    assert not budget.allows(2)
    clock.freeze(at("12:00", DAY + timedelta(days=1)))
    assert budget.allows(2)  # a new day
    usage.count(SEARCH_METER_KEY, 900 - DAY_CAP)
    assert not budget.allows(2)  # search's and parcels' month reach 900


async def test_email_news_brings_a_look_forward(
    deliveries: Deliveries, family: SeededFamily
) -> None:
    clock.freeze(at("12:10"))
    p = add(deliveries, family, "UUS6BJ0000000017209", PLAIN, day=DAY + timedelta(days=3))
    mark_looked(deliveries, p, at("08:00"))
    reader = Recorder(deliveries, set())
    checks = ParcelChecks(deliveries, {}, reader)
    assert p.id not in [x.id for x in checks.due(clock.now())]
    deliveries.record(  # a "shipped" email with the number
        family.erin.id,
        Fact(shop="Heavys", status="on_the_way", at=clock.now(), number=p.number),
    )
    assert p.id in [x.id for x in checks.due(clock.now())]
