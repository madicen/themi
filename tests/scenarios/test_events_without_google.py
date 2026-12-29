"""IN9c: events from chat, copies and moves in a household whose only calendars are Fastmail's.
The clock starts Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from tests.fakes.caldav import FakeCalDav
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.wiring import family_modules
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_caldav import add, one, server, titles
from tests.scenarios.test_calendar_events import dentist, say, tool_result
from themi_google import keys

__all__ = ["server"]  # the fixture, shared with test_caldav


@pytest.fixture
async def home(
    family: SeededFamily, fake_telegram: FakeTelegram, server: FakeCalDav
) -> AsyncIterator[Scenario]:
    modules = family_modules({"caldav": (server.public(),)})
    scenario = Scenario(family, fake_telegram, modules=modules)
    await scenario.start()
    yield scenario
    await scenario.stop()


@pytest.fixture
async def web(home: Scenario) -> AsyncIterator[httpx.AsyncClient]:
    async with web_client(home) as client:
        yield client


async def linked(home: Scenario, web: httpx.AsyncClient, *read: str) -> int:
    aid, csrf = await add(home, web)
    form = {"csrf": csrf, "calendars_listed": "1", "calendar": "on", "read": list(read)}
    assert (await web.post(f"/accounts/{aid}/uses", data=form)).status_code == 303
    return aid


def on(server: FakeCalDav, calendar: str = "") -> str:
    return "\n".join(str(f) for f in server.calendars[calendar or server.main].files.values())


async def test_an_event_added_changed_and_removed_by_chat(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    names = {m.name for m in home.app.modules}
    assert {
        "calendar",
        "calendar_copies",
        "calendar_moves",
        "calendar_twins",
        "task_blocks",
    } <= names
    assert not {"google", "google_calendar"} & names
    asked = "Put the dentist on my calendar Tuesday at 3"
    await say(home, asked, "add_calendar_event", dentist())
    said = tool_result(home)
    assert "haven't added an account with a calendar" in said and "Google" not in said
    await linked(home, web, server.main)
    await say(home, asked, "add_calendar_event", dentist())
    assert "On your calendar: Dentist, Tue 27 Oct, 3-4 pm" in tool_result(home)
    assert "SUMMARY:Dentist" in on(server)
    await say(home, "Move the dentist to 4", "move_calendar_event",
              {"event": "dentist", "on": "", "date": "2026-10-27", "start": "16:00",
               "end": ""})  # fmt: skip
    assert "Moved: Dentist, Tue 27 Oct, 4-5 pm" in tool_result(home)
    assert "T160000" in on(server) or "T230000Z" in on(server)
    await say(home, "Cancel the dentist", "delete_calendar_event",
              {"event": "dentist", "on": "", "calendar": ""})  # fmt: skip
    assert "Dentist" not in on(server)


async def test_one_deleted_there_is_said_to_be_gone_from_there(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    await linked(home, web, server.main)
    await say(home, "Put the dentist on my calendar Tuesday at 3", "add_calendar_event", dentist())
    server.calendars[server.main].files.clear()
    await say(home, "Move the dentist to 4", "move_calendar_event",
              {"event": "dentist", "on": "", "date": "2026-10-27", "start": "16:00",
               "end": ""})  # fmt: skip
    assert "was deleted in Fastmail calendar" in tool_result(home)


async def test_an_event_moves_between_two_calendars_and_back(
    home: Scenario, web: httpx.AsyncClient, server: FakeCalDav
) -> None:
    club = server.calendar("Club")
    server.put("d.ics", one("d", "Dinner"))
    aid = await linked(home, web, server.main, club)
    assert titles(home) == ["Dinner"]
    moves, erin = home.app.services.get(keys.calendar_moves), home.member("Erin")
    row = home.app.db.one("SELECT calendar_id, event_id FROM calendar_entries")
    assert row is not None
    where = moves.where_to(erin.id, row["calendar_id"], row["event_id"])
    to = next(w for w in where if w.account_id == aid and not w.here)
    moved = await moves.move(erin.id, row["calendar_id"], row["event_id"], to.key, "one", erin)
    assert moved is not None
    assert "SUMMARY:Dinner" in on(server, club) and "Dinner" not in on(server)
    back = await moves.undo(moved.id, erin)
    assert back is not None and back.undone
    assert "SUMMARY:Dinner" in on(server) and "Dinner" not in on(server, club)
