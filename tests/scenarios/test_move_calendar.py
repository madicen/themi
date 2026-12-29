"""IN15: a calendar moved from Google to Fastmail and back, with the household's calendar on it.
The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import httpx
import pytest

from tests.fakes.caldav import FakeCalDav
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import connector_options, family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_accounts_page import account_id, text
from tests.scenarios.test_caldav import ADDRESS, PASSWORD, server
from tests.scenarios.test_calendar_events import local
from tests.scenarios.test_series_across import AS_IT_WAS, choir, dates
from tests.scenarios.test_triage import ERIN, link
from themi import clock
from themi.calendars import Draft
from themi.calendars.carry import JOB
from themi.calendars.followed import FollowedEvents
from themi_google import keys

__all__ = ["server"]  # the fixture, shared with test_caldav


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, server: FakeCalDav,
    fake_google: FakeGoogle, fake_gmail: FakeGmail, fake_gcal: FakeGcal,
) -> AsyncIterator[Scenario]:  # fmt: skip
    clients = connector_options(google=fake_google, gmail=fake_gmail, gcal=fake_gcal)
    scenario = Scenario(
        family, fake_telegram, modules=family_modules({**clients, "caldav": (server.public(),)})
    )
    await scenario.start()
    async with web_client(scenario) as web:
        await link(scenario, web, fake_google, "Erin", ERIN)
    yield scenario
    await scenario.stop()


class Moving:
    def __init__(
        self, home: Scenario, web: httpx.AsyncClient, google: FakeGcal, fastmail: FakeCalDav
    ) -> None:
        self.home, self.web, self.google, self.fastmail = home, web, google, fastmail
        self.db = home.app.db
        assert home.app.scheduler is not None
        self.jobs = home.app.scheduler
        self.csrf = ""

    async def begin(self) -> None:
        self.csrf = await sign_in(self.home, self.web, "Erin")
        await self.post("/accounts/add/fastmail", address=ADDRESS, password=PASSWORD)
        self.old, self.new = account_id(self.home), account_id(self.home, ADDRESS)
        self.at = f"/accounts/{self.old}"

    async def post(self, path: str, **form: str) -> httpx.Response:
        response = await self.web.post(path, data={"csrf": self.csrf, **form})
        assert response.status_code == 303, response.text
        return response

    async def page(self, path: str) -> str:
        page = (await self.web.get(path, follow_redirects=True)).text
        return " ".join(text(page).split())

    async def start(self) -> None:
        await self.post(f"{self.at}/move", to=str(self.new), calendar="on")

    async def work(self, times: int = 4) -> None:
        """What's queued, in the background."""
        for _ in range(times):
            await self.home.advance(minutes=6)
            await self.jobs.run_due()

    async def end(self, what: str) -> None:
        await self.post(f"{self.at}/moving/{what}")
        await self.work()

    def there(self, calendar: str = "Home") -> list[str]:
        """The titles on one of the Fastmail calendars."""
        files = next((c.files for c in self.fastmail.calendars.values() if c.name == calendar), {})
        return sorted(
            next(x for x in body.splitlines() if x.startswith("SUMMARY"))[8:]
            for _, body in files.values()
        )

    def at_google(self, calendar: str = "primary") -> list[str]:
        return sorted(str(e["summary"]) for e in self.google.live(ERIN, calendar))

    async def shown(self) -> list[str]:
        """What Themi says Erin has on in the next two weeks."""
        await self.home.run_periodic("calendar.busy")
        reader, now = self.home.app.services.get(keys.calendars), clock.now()
        return sorted(e.title for e in reader.entries(self.home.member("Erin"), now,
                                                      now.replace(month=11, day=4)))  # fmt: skip


@pytest.fixture
async def moving(home: Scenario, fake_gcal: FakeGcal, server: FakeCalDav) -> AsyncIterator[Moving]:
    async with web_client(home) as web:
        moving = Moving(home, web, fake_gcal, server)
        await moving.begin()
        yield moving


def event(fake: FakeGcal, title: str, day: int = 23, **more: Any) -> str:
    return fake.add_event(
        ERIN, local(10, day=day), local(11, day=day), summary=title,
        iCalUID=f"{title.lower()}@google.com", **more,
    )  # fmt: skip


GUESTS = [{"email": ERIN, "self": True}, {"email": "gran@mail.example"}]


async def test_moving_it_finishing_and_taking_the_copies_off(
    moving: Moving, fake_gcal: FakeGcal
) -> None:
    event(fake_gcal, "Swim", location="The pool", visibility="private")
    event(fake_gcal, "Lunch", attendees=GUESTS)
    event(fake_gcal, "Birthday", eventType="birthday")
    event(fake_gcal, "Over", day=20)
    choir(fake_gcal, iCalUID="choir@google.com")
    was, before = await moving.shown(), await dates(moving.home)
    first = await moving.page(f"{moving.at}/move")
    assert "Coming events that Themi can write are copied." in first
    second = await moving.page(f"{moving.at}/move?to={moving.new}&calendar=on")
    assert "<dt>Coming events to copy</dt><dd>2</dd>" in second
    assert "<dt>Left where they are</dt><dd>2</dd>" in second
    assert "New things go to Fastmail" in second
    assert moving.there() == []

    await moving.start()
    await moving.work()
    assert moving.there() == ["Choir", "Swim"]
    (swim,) = [b for _, b in moving.fastmail.calendars[moving.fastmail.main].files.values()
               if "Swim" in b]  # fmt: skip
    assert "CLASS:PRIVATE" in swim and "LOCATION:The pool" in swim
    assert fake_gcal.sent_updates == [] or set(fake_gcal.sent_updates) <= {"none"}
    assert await moving.shown() == was  # each of them once
    assert [d for d in await dates(moving.home) if d[1] == "Choir"] == AS_IT_WAS
    assert len(before) == len(await dates(moving.home))
    check = await moving.page(f"{moving.at}/moving")
    assert "2 of 2" in check and "It has guests, or someone else organized it." in check

    await moving.end("finish")
    assert await moving.shown() == ["Choir", "Swim"]
    done = await moving.page(f"{moving.at}/moving")
    assert "Take the 2 copied events off Google?" in done
    assert moving.at_google() == ["Birthday", "Choir", "Lunch", "Over", "Swim"]
    await moving.end("events/off")
    assert moving.at_google() == ["Birthday", "Lunch", "Over"]
    assert "Undo is here for a day." in await moving.page(f"{moving.at}/moving")
    await moving.end("events/undo")
    assert moving.at_google() == ["Birthday", "Choir", "Lunch", "Over", "Swim"]
    await moving.end("events/off")
    await moving.home.advance(hours=25)
    await moving.home.run_periodic("calendars.carry")
    assert "Undo" not in await moving.page(f"{moving.at}/moving")
    assert await moving.shown() == ["Choir", "Swim"]


async def test_one_stopped_halfway_carries_on_without_doubles(
    moving: Moving, fake_gcal: FakeGcal
) -> None:
    for n in range(4):
        event(fake_gcal, f"Lesson {n}", day=22 + n)
    await moving.start()
    carry = moving.home.app.services.get(keys.calendar_carry)
    real, made = carry.hub.follow, []

    def stop(*args: Any) -> None:  # the copy is there, and Themi stops before it's written down
        made.append(args)
        if len(made) == 2:
            raise RuntimeError("stopped")
        real(*args)

    carry.hub.follow = stop  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        await carry.run()
    assert len(moving.there()) == 2
    carry.hub.follow = real  # type: ignore[method-assign]
    moving.fastmail.lose = "PUT"  # and then an answer is lost
    await moving.work()
    assert moving.there() == [f"Lesson {n}" for n in range(4)]
    assert await moving.shown() == [f"Lesson {n}" for n in range(4)]


async def test_a_change_on_the_old_one_reaches_the_copy(
    moving: Moving, fake_gcal: FakeGcal
) -> None:
    swim, gone = event(fake_gcal, "Swim"), event(fake_gcal, "Haircut")
    await moving.start()
    await moving.work()
    fake_gcal._box(ERIN)["primary"].events[swim]["summary"] = "Swimming"
    fake_gcal.delete_event(ERIN, gone)
    event(fake_gcal, "Added since")
    await moving.home.run_periodic("calendars.carry")
    assert moving.there() == ["Added since", "Swimming"]


async def test_going_back(moving: Moving, fake_gcal: FakeGcal) -> None:
    services = moving.home.app.services
    event(fake_gcal, "Swim")
    event(fake_gcal, "Haircut")
    choir(fake_gcal, iCalUID="choir@google.com")
    await moving.start()
    await moving.work()
    hub, events = services.get(keys.calendar_hub), services.get(keys.events)
    erin = moving.home.member("Erin")
    assert events.own_account(erin).id == moving.new  # new things go there
    at = clock.now().replace(day=24, hour=14)
    made = {"title": "Made since", "location": "", "starts": at.isoformat(),
            "ends": at.replace(hour=15).isoformat(), "all_day": False, "calendar": "own",
            "source": "chat"}  # fmt: skip
    await events.make(erin, made, "a-key")
    found = {c["title"]: c for c in moving.db.query("SELECT * FROM calendar_carried")}
    await hub.remove(moving.new, "primary", found["Haircut"]["new_event"])

    await moving.end("back")
    assert events.own_account(erin).id == moving.old
    assert moving.there() == []
    assert moving.at_google() == ["Choir", "Made since", "Swim"]
    row = moving.db.one("SELECT account_id FROM themi_events")
    assert row == {"account_id": moving.old}
    assert await moving.shown() == ["Choir", "Made since", "Swim"]
    assert not moving.db.query("SELECT * FROM calendar_carried")


async def test_the_households_calendar_goes_too_with_what_themi_keeps_on_it(
    moving: Moving, fake_gcal: FakeGcal
) -> None:
    services = moving.home.app.services
    shared = services.get(keys.household_calendar)
    chores = FollowedEvents(moving.home.app.store, shared, "maintenance")
    day = date(2026, 10, 24)
    chores.follow(7)
    row = chores.get(7)
    assert row is not None
    await chores.write(
        row, Draft("Gutters", day, date(2026, 10, 25), free=True, mark="maintenance:7")
    )
    old_id = shared.known_at(moving.old)
    assert old_id is not None and moving.at_google(old_id) == ["Gutters"]
    assert "The family calendar, new events" in await moving.page(
        f"{moving.at}/move?to={moving.new}&calendar=on"
    )
    await moving.start()
    await moving.work()
    assert moving.there("Themi") == ["Gutters"]
    row = chores.get(7)
    assert row is not None and row["account_id"] == moving.new
    await chores.write(
        row, Draft("Clean the gutters", day, date(2026, 10, 25), mark="maintenance:7")
    )
    assert moving.there("Themi") == ["Clean the gutters"]
    assert moving.at_google(old_id) == ["Gutters"]

    await moving.end("back")
    account = shared.account()
    assert account is not None and account.id == moving.old
    row = chores.get(7)
    assert row is not None and row["account_id"] == moving.old
    assert moving.at_google(old_id) == ["Clean the gutters"] and moving.there("Themi") == []


async def test_one_thats_refused_can_be_tried_again(moving: Moving, fake_gcal: FakeGcal) -> None:
    event(fake_gcal, "Swim")
    await moving.start()
    moving.fastmail.failing["PUT"] = 99
    await moving.work(8)
    check = await moving.page(f"{moving.at}/moving")
    assert "0 of 1" in check and "<li>Swim</li>" in check
    moving.fastmail.failing.clear()
    await moving.end("events/again")
    assert moving.there() == ["Swim"] and "1 of 1" in await moving.page(f"{moving.at}/moving")
    assert not [j for j in moving.jobs.jobs("queued") if j["kind"] == JOB]


async def test_a_calendar_shown_on_the_family_one_still_is(
    moving: Moving, fake_gcal: FakeGcal
) -> None:
    services = moving.home.app.services
    copies, erin = services.get(keys.calendar_copies), moving.home.member("Erin")
    event(fake_gcal, "Swim")
    await copies.set_rule(erin, moving.old, "primary", "Erin", "title")
    await moving.shown()
    shared = services.get(keys.household_calendar)
    old_id = shared.known_at(moving.old)
    assert old_id is not None and moving.at_google(old_id) == ["Swim"]
    await moving.start()
    await moving.work()
    assert moving.there("Themi") == ["Swim"] and await moving.shown() == ["Swim"]
    await moving.end("finish")
    assert await moving.shown() == ["Swim"]
    assert moving.there("Themi") == ["Swim"]  # the same copy, of the event's new self
    assert len(moving.db.query("SELECT * FROM calendar_copies")) == 1
    assert copies.rules(erin)[0].account_id == moving.new


async def test_someone_else_who_reads_the_old_one_sees_the_same_event(
    moving: Moving, fake_gcal: FakeGcal, fake_google: FakeGoogle
) -> None:
    """The family calendar at Google is still read by his account: one event, not two."""
    services = moving.home.app.services
    reader, his = services.get(keys.calendars), "husband@gmail.com"
    target = await services.get(keys.household_calendar).target()
    event(fake_gcal, "Picnic", calendar=target.calendar_id)
    fake_gcal.share(ERIN, target.calendar_id, his)
    await link(moving.home, moving.web, fake_google, "Husband", his)
    reader.choose(account_id(moving.home, his), [(target.calendar_id, "Themi")])
    await moving.start()
    await moving.work()
    await moving.shown()
    now = clock.now()
    (hers,), (theirs,) = (
        reader.entries(moving.home.member(name), now, now.replace(day=30))
        for name in ("Erin", "Husband")
    )
    assert (hers.calendar_id, hers.event_id) == (theirs.calendar_id, theirs.event_id)
