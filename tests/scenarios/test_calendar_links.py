"""IN10a: a school's, a team's or a work calendar, read by its link. The clock starts
Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from datetime import date, timedelta

import httpx
import pytest

from tests.fakes.public_site import FakePublicSites
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.unit.test_ics import event, file
from themi import clock
from themi.calendars.links import CalendarLinks
from themi.core import keys

SCHOOL = "https://school.example/calendar.ics?key=s3cret"


def school(*more: str, head: str = "X-WR-CALNAME:Maple Street\r\n") -> bytes:
    return file(
        event("UID:fair", "SUMMARY:Book fair", "LOCATION:12 Main St",
              "DTSTART:20261022T130000", "DTEND:20261022T150000"),
        event("UID:off", "SUMMARY:No school", "DTSTART;VALUE=DATE:20261026"),
        *more, head=head,
    )  # fmt: skip


class Page:
    """Erin on the Accounts page."""

    def __init__(self, scenario: Scenario, client: httpx.AsyncClient, csrf: str) -> None:
        self.scenario, self.client, self.csrf = scenario, client, csrf

    async def post(self, path: str, **form: str) -> str:
        answer = await self.client.post(
            f"/accounts/calendar-links{path}",
            data={"csrf": self.csrf, **form},
            follow_redirects=True,
        )
        return answer.text.replace("&#39;", "'")

    async def add(self, link: str = SCHOOL, plans: str = "see", **form: str) -> str:
        return await self.post("", link=link, plans=plans, **form)


@pytest.fixture
def sites(scenario: Scenario) -> FakePublicSites:
    found = FakePublicSites()
    links(scenario).public = found.public()
    found.has(SCHOOL, school())
    return found


@pytest.fixture
async def page(scenario: Scenario, sites: FakePublicSites) -> AsyncIterator[Page]:
    async with web_client(scenario) as client:
        await sign_in(scenario, client, "Erin")
        shown = (await client.get("/accounts")).text
        csrf = re.search(r'name="csrf" value="([^"]+)"', shown)
        assert csrf is not None and "Calendars by link" in shown
        yield Page(scenario, client, csrf[1])


def links(scenario: Scenario) -> CalendarLinks:
    return scenario.app.services.get(keys.calendar_links)


def on(scenario: Scenario) -> list[str]:
    now = clock.now()
    reader = scenario.app.services.get(keys.calendars)
    return [e.title for e in reader.entries(scenario.member("Erin"), now, now + timedelta(days=9))]


def busy(scenario: Scenario) -> int:
    now = clock.now()
    reader = scenario.app.services.get(keys.calendars)
    return len(reader.blocks(scenario.member("Erin"), now, now + timedelta(days=9)))


async def test_a_school_calendar_just_to_see(scenario: Scenario, page: Page) -> None:
    said = await page.add()
    assert "Added Maple Street." in said and "Just to see" in said
    assert on(scenario) == ["Book fair", "No school"]
    assert busy(scenario) == 0
    read = scenario.app.services.get(keys.calendars).context(scenario.member("Erin"))
    assert "Book fair" in read  # tomorrow's: the model sees it like any other event


async def test_their_own_plans_are_busy_time_and_that_can_change(
    scenario: Scenario, page: Page
) -> None:
    await page.add(plans="plans", name="Work")
    assert busy(scenario) == 1
    account = scenario.app.db.scalar("SELECT account_id FROM calendar_links")
    assert "Work is just to see now." in await page.post(f"/{account}/plans", plans="see")
    assert busy(scenario) == 0 and on(scenario) == ["Book fair", "No school"]


async def test_which_it_is_is_asked_never_guessed(scenario: Scenario, page: Page) -> None:
    assert "say whether it's your own plans" in await page.add(plans="")
    assert not scenario.app.db.query("SELECT * FROM calendar_links")


async def test_one_just_to_see_starts_no_heads_ups(scenario: Scenario, page: Page) -> None:
    now = clock.now()
    reader, erin = scenario.app.services.get(keys.calendars), scenario.member("Erin")
    await page.add()
    assert [e.plans for e in reader.entries(erin, now, now + timedelta(days=2))] == [False]


async def test_webcal_links_and_wrong_ones(
    scenario: Scenario, page: Page, sites: FakePublicSites
) -> None:
    assert "Added" in await page.add(SCHOOL.replace("https", "webcal"))
    assert "has that link already" in await page.add()
    sites.has("https://a.example/page", b"<html>Sign in</html>")
    assert "isn't a calendar" in await page.add("https://a.example/page")
    assert "nothing at that link" in await page.add("https://a.example/none")
    assert "isn't a link Themi can use" in await page.add("the school one")
    sites.addresses["router.example"] = ["192.168.1.1"]
    assert "on your home network" in await page.add("https://router.example/")
    assert len(links(scenario).links(scenario.member("Erin"))) == 1


async def test_the_link_is_encrypted_and_never_shown_or_logged(
    scenario: Scenario, page: Page, sites: FakePublicSites, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        said = await page.add()
        sites.down = True
        await scenario.advance(hours=4)
        await scenario.run_periodic("calendar.busy")
    assert "s3cret" not in said and "s3cret" not in caplog.text
    row = scenario.app.db.one("SELECT * FROM linked_accounts WHERE provider = 'calendar_link'")
    assert row is not None and "s3cret" not in repr(row) and "school" not in repr(row)


async def test_its_read_every_three_hours_or_as_often_as_it_says(
    scenario: Scenario, page: Page, sites: FakePublicSites
) -> None:
    await page.add()
    assert len(sites.asked) == 1
    await scenario.run_periodic("calendar.busy")
    assert len(sites.asked) == 1  # not each time calendars are read
    sites.has(SCHOOL, school(head="REFRESH-INTERVAL;VALUE=DURATION:PT5M\r\n"))
    await scenario.advance(hours=3, minutes=1)
    await scenario.run_periodic("calendar.busy")
    asked = len(sites.asked)
    assert asked == 2
    await scenario.advance(minutes=30)
    await scenario.run_periodic("calendar.busy")
    assert len(sites.asked) == asked  # five minutes is too often: an hour at the soonest
    await scenario.advance(minutes=31)
    await scenario.run_periodic("calendar.busy")
    assert len(sites.asked) == asked + 1


async def test_a_link_that_stops_answering_keeps_its_last_read_and_says_so_once(
    scenario: Scenario, page: Page, sites: FakePublicSites
) -> None:
    await page.add()
    scenario.inbox("Erin")
    sites.pages.clear()
    await scenario.advance(hours=4)
    await scenario.run_periodic("calendar.busy")
    assert on(scenario) == ["Book fair", "No school"]
    assert not told(scenario)  # an hour or two down is nobody's worry
    for _ in range(3):
        await scenario.advance(hours=20)
        await scenario.run_periodic("calendar.busy")
    (said,) = told(scenario)
    assert "Maple Street" in said and "nothing at that link" in said
    shown = (await page.client.get("/accounts")).text
    assert "Needs a new link" in shown and "except Maple Street" in shown
    sites.has(SCHOOL, school())
    await scenario.advance(hours=2)
    await scenario.run_periodic("calendar.busy")
    assert "Needs a new link" not in (await page.client.get("/accounts")).text


async def test_one_with_more_than_themi_reads_says_so(
    scenario: Scenario, page: Page, sites: FakePublicSites
) -> None:
    every_second = event(
        "UID:s", "SUMMARY:Tick", "DTSTART:20261023T080000", "DURATION:PT1M", "RRULE:FREQ=SECONDLY"
    )
    sites.has(SCHOOL, school(every_second))
    assert "some of it won't show" in await page.add()
    assert on(scenario) == ["Book fair", "Tick", "No school"]


async def test_a_childs_school_says_whose(scenario: Scenario, page: Page) -> None:
    store, erin = scenario.app.store, scenario.member("Erin")
    child = store.create_child(erin, "June", date(2018, 5, 1))
    await page.add(about=str(child.id))
    assert on(scenario) == ["June: Book fair", "June: No school"]
    husband = scenario.member("Husband")
    with pytest.raises(ValueError, match="isn't one of theirs"):
        await links(scenario).add(
            husband, SCHOOL + "2", "", plans=False, about=child.id,
            reader=scenario.app.services.get(keys.calendars),
        )  # fmt: skip


async def test_removing_one_takes_its_events(scenario: Scenario, page: Page) -> None:
    await page.add()
    account = scenario.app.db.scalar("SELECT account_id FROM calendar_links")
    async with web_client(scenario) as other:
        await sign_in(scenario, other, "Husband")
        shown = (await other.get("/accounts")).text
        csrf = re.search(r'name="csrf" value="([^"]+)"', shown)
        assert csrf is not None and "calendar-link-" not in shown
        theirs = Page(scenario, other, csrf[1])
        assert "isn't one of yours" in await theirs.post(f"/{account}/remove")
    assert on(scenario)
    assert "doesn't read Maple Street any more" in await page.post(f"/{account}/remove")
    assert not on(scenario)
    assert not scenario.app.db.query("SELECT * FROM calendar_entries")


def told(scenario: Scenario) -> list[str]:
    return [
        str(r["text"])
        for r in scenario.app.db.query("SELECT text FROM outbox WHERE kind = 'calendar_link'")
    ]
