"""IN10b: the household's calendar as a private link. The clock starts Wednesday 21 October
2026, 9 am."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, date, timedelta
from typing import Any

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.public_site import FakePublicSites
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_details import linked, local
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi.calendars import Draft, ics
from themi.calendars.event import Event
from themi.calendars.out import CalendarOut, about_health
from themi.core import keys
from themi.logs import redact

__all__ = ["linked"]  # the fixture, shared with the other calendar scenarios


class Admin:
    """Erin on the Accounts page."""

    def __init__(self, client: httpx.AsyncClient, csrf: str) -> None:
        self.client, self.csrf = client, csrf

    async def post(self, path: str = "", **form: str) -> str:
        answer = await self.client.post(
            f"/family/calendar-link{path}", data={"csrf": self.csrf, **form},
            follow_redirects=True,
        )  # fmt: skip
        return answer.text

    async def make(self) -> str:
        """The link's path, as its row shows it."""
        found = re.search(r'value="[^"]*(/calendar-link/[^"]+\.ics)"', await self.post())
        assert found is not None
        return found[1]


@pytest.fixture
async def admin(scenario: Scenario, linked: FakeGcal) -> AsyncIterator[Admin]:
    async with web_client(scenario) as client:
        await sign_in(scenario, client, "Erin")
        csrf = re.search(r'name="csrf" value="([^"]+)"', (await client.get("/accounts")).text)
        assert csrf is not None
        yield Admin(client, csrf[1])


@pytest.fixture
def shared(linked: FakeGcal) -> str:
    """The household's calendar, with one plain event."""
    calendar = linked.add_calendar(ERIN, "Themi")
    linked.add_event(
        ERIN, local(12, day=23), local(13, day=23), summary="Picnic", calendar=calendar,
        location="The park", description="Bring a blanket",
    )  # fmt: skip
    return calendar


def out(scenario: Scenario) -> CalendarOut:
    return scenario.app.services.get(keys.calendar_out)


async def at(scenario: Scenario, path: str) -> httpx.Response:
    """What an app that isn't signed in gets."""
    async with web_client(scenario) as app:
        return await app.get(path)


async def events(scenario: Scenario, path: str) -> list[Event]:
    answer = await at(scenario, path)
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("text/calendar")
    now = clock.now()
    tz = scenario.app.services.get(keys.calendar_hub).tz()
    found = ics.read(answer.content, now - timedelta(days=30), now + timedelta(days=400), tz)
    return sorted(found.events, key=lambda e: e.starts)


async def titles(scenario: Scenario, path: str) -> list[str]:
    await scenario.advance(minutes=16)  # past what's kept
    return [e.title for e in await events(scenario, path)]


async def test_it_says_busy_until_an_admin_chooses_titles(
    scenario: Scenario, admin: Admin, shared: str
) -> None:
    path = await admin.make()
    (event,) = await events(scenario, path)
    assert (event.title, event.starts.astimezone(UTC).hour) == ("Busy", 19)
    await admin.post("/titles", titles="titles")
    answer = await at(scenario, path)
    assert "Picnic" in answer.text
    assert "The park" not in answer.text and "blanket" not in answer.text
    await admin.post("/titles", titles="busy")
    assert "Picnic" not in (await at(scenario, path)).text


async def test_a_replaced_link_stops_working(scenario: Scenario, admin: Admin, shared: str) -> None:
    old = await admin.make()
    await admin.post("/titles", titles="titles")
    new = await admin.make()
    assert old != new
    assert (await at(scenario, old)).status_code == 404
    assert await titles(scenario, new) == ["Picnic"]  # as it was chosen
    await admin.post("/stop")
    assert (await at(scenario, new)).status_code == 404
    again = await admin.make()
    assert await titles(scenario, again) == ["Busy"]


async def test_only_an_admin_makes_one(scenario: Scenario, admin: Admin, shared: str) -> None:
    db = scenario.app.db
    db.execute("UPDATE members SET role = 'member' WHERE name = 'Erin'")
    await admin.post()
    assert out(scenario).link() is None
    with pytest.raises(PermissionError):
        out(scenario).make(scenario.member("Erin"))


async def test_private_and_health_events_are_never_in_it(
    scenario: Scenario, linked: FakeGcal, admin: Admin, shared: str
) -> None:
    left_out: list[tuple[str, dict[str, Any]]] = [
        ("Surprise party", {"visibility": "private"}),
        ("Dr. Lee", {}),
        ("June's dentist", {}),
        ("Pick up refills", {}),
        ("Meet Sam", {"location": "Mercy Hospital, 4th floor"}),
        ("Meet Ana", {"description": "Therapy intake forms"}),
    ]
    for title, more in left_out:
        linked.add_event(
            ERIN, local(9, day=24), local(10, day=24), summary=title, calendar=shared, **more
        )
    path = await admin.make()
    assert len(await events(scenario, path)) == 1  # not even as "Busy"
    await admin.post("/titles", titles="titles")
    assert await titles(scenario, path) == ["Picnic"]


def test_a_street_and_a_tablecloth_arent_health() -> None:
    assert not about_health("Picnic", "12 Oak Dr")
    assert not about_health("Return the tablecloth")
    assert not about_health("Healing garden tour")
    assert about_health("Dr Lee") and about_health("Hold for appt")


async def test_a_medicines_task_stays_out_whatever_its_called(
    scenario: Scenario, linked: FakeGcal, admin: Admin, shared: str
) -> None:
    path = await admin.make()
    await admin.post("/titles", titles="titles")
    erin, board = scenario.member("Erin"), scenario.app.services.get(keys.taskboard)
    due = clock.now().date() + timedelta(days=2)
    task = await board.create(erin, "The blue ones", "physical", 1, due)
    await scenario.app.services.get(keys.calendar_hub).write(
        f"task:{task.id}", "themi0t1", *await where(scenario), draft(task.title)
    )
    assert await titles(scenario, path) == ["Picnic", "The blue ones"]
    scenario.app.db.execute("UPDATE tasks SET medicine = 1 WHERE id = ?", (task.id,))
    assert [e.title for e in await events(scenario, path)] == ["Picnic"]  # at once
    scenario.app.db.execute("UPDATE tasks SET medicine = 0 WHERE id = ?", (task.id,))
    assert await titles(scenario, path) == ["Picnic", "The blue ones"]


async def test_a_copy_goes_by_the_event_it_was_made_from(
    scenario: Scenario, linked: FakeGcal, admin: Admin, shared: str
) -> None:
    """Shown on the family calendar as "Busy", Erin's therapy is still therapy."""
    hub = scenario.app.services.get(keys.calendar_hub)
    made = {
        "Therapy": linked.add_event(ERIN, local(9, day=26), local(10, day=26), summary="Therapy"),
        "Gift": linked.add_event(
            ERIN, local(9, day=26), local(10, day=26), summary="Gift", visibility="private"
        ),
        "Lunch": linked.add_event(ERIN, local(9, day=26), local(10, day=26), summary="Lunch"),
    }
    await scenario.run_periodic("calendar.busy")
    for number, (title, source) in enumerate(made.items()):
        await hub.write(
            f"copy:{source}", f"themi0c{number}", *await where(scenario), draft(f"Busy {title}")
        )
    await hub.write("copy:gone", "themi0c9", *await where(scenario), draft("Busy unknown"))
    path = await admin.make()
    await admin.post("/titles", titles="titles")
    assert await titles(scenario, path) == ["Picnic", "Busy Lunch"]


async def test_themi_knows_its_own_events_when_they_come_back(
    scenario: Scenario, linked: FakeGcal, admin: Admin, shared: str
) -> None:
    path = await admin.make()
    await admin.post("/titles", titles="titles")
    body = (await at(scenario, path)).content
    (event,) = await events(scenario, path)
    # Erin's phone put the link on her Google calendar, which keeps the shared ids
    linked.add_event(
        ERIN, local(12, day=23), local(13, day=23), summary="Picnic", iCalUID=event.uid
    )
    # and she added it as a calendar link too
    sites, links = FakePublicSites(), scenario.app.services.get(keys.calendar_links)
    links.public = sites.public()
    sites.has("https://themi.example/calendar.ics", body)
    reader, erin = scenario.app.services.get(keys.calendars), scenario.member("Erin")
    await links.add(
        erin, "https://themi.example/calendar.ics", "", plans=True, about=None, reader=reader
    )
    now = clock.now()
    assert reader.entries(erin, now, now + timedelta(days=9)) == []
    assert reader.blocks(erin, now, now + timedelta(days=9)) == []


async def test_apps_asking_often_dont_ask_google_each_time(
    scenario: Scenario, linked: FakeGcal, admin: Admin, shared: str
) -> None:
    path = await admin.make()
    await events(scenario, path)
    asked = linked.calls_to("list_events")
    for _ in range(5):
        await events(scenario, path)
    assert linked.calls_to("list_events") == asked
    linked.fail("list_events", 500, times=20)
    assert await titles(scenario, path) == ["Busy"]  # the last read, while Google is down


async def test_with_nothing_to_show_yet_the_app_is_told_to_ask_later(
    scenario: Scenario, linked: FakeGcal, admin: Admin, shared: str
) -> None:
    path = await admin.make()
    linked.fail("list_events", 500, times=20)
    answer = await at(scenario, path)
    assert answer.status_code == 503 and answer.headers["retry-after"]


async def test_the_link_stays_out_of_the_logs_and_the_database(
    scenario: Scenario, admin: Admin, shared: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="themi"):
        path = await admin.make()
        await at(scenario, path)
    token = path.removeprefix("/calendar-link/").removesuffix(".ics")
    assert len(token) >= 40
    assert token not in caplog.text
    assert token not in redact(f"GET {path} HTTP/1.1")
    assert token not in repr(scenario.app.db.query("SELECT * FROM calendar_out"))


async def where(scenario: Scenario) -> tuple[int, str]:
    target = await scenario.app.services.get(keys.household_calendar).target()
    return target.account.id, target.calendar_id


def draft(title: str) -> Draft:
    return Draft(title, date(2026, 10, 27), date(2026, 10, 28))
