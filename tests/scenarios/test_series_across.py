"""IN9d: a whole series moved between Google and Fastmail: its rule, a date skipped and a date
changed go with it. The clock starts Wednesday 21 October 2026, 9 am, and it changes on 1
November."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

import pytest

from tests.fakes.caldav import FakeCalDav
from tests.fakes.gcal_api import FakeGcal, _get_event
from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_caldav import add, server
from tests.scenarios.test_calendar_events import PACIFIC, local
from tests.scenarios.test_triage import ERIN, link
from themi.core import keys as core
from themi_google import keys
from themi_google.calendar_moves import Moved
from themi_google.connectors.gcal.client import CalendarClient, CalendarError

__all__ = ["server"]  # the fixture, shared with test_caldav


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, server: FakeCalDav,
    fake_google: FakeGoogle, fake_gmail: FakeGmail, fake_gcal: FakeGcal,
) -> AsyncIterator[Scenario]:  # fmt: skip
    clients = connector_options(google=fake_google, gmail=fake_gmail, gcal=fake_gcal)
    modules = family_modules({**clients, "caldav": (server.public(),)})
    scenario = Scenario(family, fake_telegram, modules=modules)
    await scenario.start()
    async with web_client(scenario) as web:
        await link(scenario, web, fake_google, "Erin", ERIN)
        aid, csrf = await add(scenario, web)
        form = {"csrf": csrf, "calendars_listed": "1", "calendar": "on", "read": server.main}
        await web.post(f"/accounts/{aid}/uses", data=form)
    yield scenario
    await scenario.stop()


def choir(fake: FakeGcal, **more: Any) -> str:
    """Tuesdays at 7 pm from 20 October: not on the 27th, and at 8 in the hall on 3 November."""
    series = fake.add_series(
        ERIN, local(19, day=20), local(20, day=20), "RRULE:FREQ=WEEKLY;BYDAY=TU;COUNT=6",
        summary="Choir", location="The church", **more,
    )  # fmt: skip
    box = fake._box(ERIN)["primary"]
    for day, month, change in ((27, 10, None), (3, 11, "The hall")):
        at = datetime(2026, month, day, 19, tzinfo=PACIFIC)
        one = fake.instance_id(series, at.isoformat())
        event = dict(_get_event(box, one) or {})
        if change is None:
            event["status"] = "cancelled"
        else:
            later = at.replace(hour=20)
            event |= {
                "location": change,
                "start": {**event["start"], "dateTime": later.isoformat()},
                "end": {**event["end"], "dateTime": later.replace(hour=21).isoformat()},
            }
        box.exceptions.setdefault(series, {})[one] = event
    return series


async def dates(home: Scenario) -> list[tuple[str, str, str]]:
    """Every date of it as Themi reads it, wherever it is."""
    reader, erin = home.app.services.get(core.calendars), home.member("Erin")
    start = datetime(2026, 10, 12, tzinfo=PACIFIC)
    found = await reader.entries_between(erin, start, start.replace(month=12, day=31))
    return [(f"{e.starts_at.astimezone(PACIFIC):%d %b %H}", e.title, e.location) for e in found]


AS_IT_WAS = [
    ("20 Oct 19", "Choir", "The church"),
    ("03 Nov 20", "Choir", "The hall"),
    ("10 Nov 19", "Choir", "The church"),
    ("17 Nov 19", "Choir", "The church"),
    ("24 Nov 19", "Choir", "The church"),
]


async def move(home: Scenario, part: str = "series") -> Moved | None:
    """The first date still to come, to the other service."""
    await home.run_periodic("calendar.busy")
    moves, erin = home.app.services.get(keys.calendar_moves), home.member("Erin")
    row = home.app.db.one(
        "SELECT * FROM calendar_entries WHERE title = 'Choir' ORDER BY starts_at DESC LIMIT 1"
    )
    assert row is not None
    event = (erin.id, row["calendar_id"], row["event_id"])
    to = next(w for w in moves.where_to(*event) if w.crosses and not w.here)
    assert to.series
    return await moves.move(*event, to.key, part, erin)


async def test_a_series_goes_to_fastmail_and_comes_back(
    home: Scenario, fake_gcal: FakeGcal, server: FakeCalDav
) -> None:
    choir(fake_gcal)
    assert await dates(home) == AS_IT_WAS
    moved = await move(home)
    assert moved is not None and moved.part == "series"
    assert not fake_gcal.live(ERIN)
    (name,) = server.calendars[server.main].files
    assert "TZID=America/Los_Angeles:20261020T190000" in server.text(name)  # keeps its hour
    assert moved.to_event.partition(":")[2].startswith(f"{name}#")
    assert await dates(home) == AS_IT_WAS
    back = await home.app.services.get(keys.calendar_moves).undo(moved.id, home.member("Erin"))
    assert back is not None and back.undone and not server.calendars[server.main].files
    assert await dates(home) == AS_IT_WAS
    assert await move(home) is not None  # and there again, for good
    assert await dates(home) == AS_IT_WAS and not fake_gcal.live(ERIN)


async def test_one_that_started_at_fastmail_goes_to_google(
    home: Scenario, fake_gcal: FakeGcal, server: FakeCalDav
) -> None:
    choir(fake_gcal)
    assert await move(home) is not None
    assert await move(home) is not None  # the other way, as a move of its own
    assert not server.calendars[server.main].files
    assert await dates(home) == AS_IT_WAS


async def test_a_move_stopped_halfway_leaves_one_after_another_try(
    home: Scenario, fake_gcal: FakeGcal, server: FakeCalDav
) -> None:
    choir(fake_gcal)
    server.lose = "PUT"  # it's there, and Themi never hears so
    assert await move(home) is None
    assert fake_gcal.live(ERIN)  # nothing's lost
    assert await move(home) is not None
    assert len(server.calendars[server.main].files) == 1 and not fake_gcal.live(ERIN)
    assert await dates(home) == AS_IT_WAS


async def test_google_never_keeps_a_series_without_its_changed_date(
    home: Scenario, fake_gcal: FakeGcal, server: FakeCalDav, monkeypatch: pytest.MonkeyPatch
) -> None:
    choir(fake_gcal)
    assert await move(home) is not None
    update = CalendarClient.update_event

    async def refuses(self: Any, calendar: str, event: str, *args: Any, **more: Any) -> Any:
        if "_" in event:
            raise CalendarError("no")
        return await update(self, calendar, event, *args, **more)

    monkeypatch.setattr(CalendarClient, "update_event", refuses)
    assert await move(home) is None
    assert len(server.calendars[server.main].files) == 1 and not fake_gcal.live(ERIN)
    monkeypatch.undo()
    assert await move(home) is not None and await dates(home) == AS_IT_WAS


async def test_one_with_guests_on_any_date_stays(
    home: Scenario, fake_gcal: FakeGcal, server: FakeCalDav
) -> None:
    choir(fake_gcal, attendees=[{"email": ERIN, "self": True}, {"email": "ana@friends.example"}])
    assert await move(home) is None
    assert fake_gcal.live(ERIN) and not server.calendars[server.main].files
