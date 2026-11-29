"""PD5: after Not there (the Themi Parcel Lookup and Doorstep Plan, "Not there: the
follow-up"). Saturday 28 November 2026 in Los Angeles."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.web import web_client
from tests.integration.test_wall_doorstep import deliver, local, parcels, tap
from tests.integration.test_wall_screen import frame, with_wall
from tests.scenarios.harness import Scenario
from themi import clock
from themi.localtime import to_utc_iso
from themi_google import parcel_words
from themi_google.parcel_follow_up import ParcelFollowUp
from themi_google.parcel_pages import Reading
from themi_home.wall_view import WallView

if TYPE_CHECKING:
    from themi.autonomy.engine import ExecutionContext


class Pages:
    """The tracking page, as the one more look reads it."""

    def __init__(self) -> None:
        self.answer: Reading | None = None
        self.read: list[int] = []

    async def read_now(self, parcel: Any) -> Reading | None:
        self.read.append(parcel.id)
        return self.answer


@pytest.fixture
async def door(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
) -> AsyncIterator[Scenario]:
    s = with_wall(family, fake_telegram, google=fake_google, gmail=fake_gmail)
    await s.start()
    clock.freeze(local(15, 50))  # after start, which sets the scenario's own clock
    try:
        yield s
    finally:
        await s.stop()


def follow(s: Scenario) -> ParcelFollowUp:
    return s.app.services.get(ParcelFollowUp)


async def not_there(s: Scenario, parcel_id: int) -> None:
    async with web_client(s) as client:
        await frame(s, client)
        await tap(s, client, f"parcel:{parcel_id}", "not_there")


async def test_not_there_tells_erin_once_with_where_it_was_left(door: Scenario) -> None:
    p = deliver(door, at=local(15, 42))
    follow(door).pages = Pages()  # type: ignore[assignment]
    await not_there(door, p.id)
    sent = [t for t in door.inbox("Erin") if "Heavys" in t]
    assert len(sent) == 1
    assert "says it was delivered at 3:42 pm, but someone at home tapped Not there" in sent[0]
    assert "UniUni's page says it was left at the front door" in sent[0]
    assert "Want a reminder to ask Heavys tomorrow morning" in sent[0]
    row = door.app.db.one("SELECT priority FROM outbox WHERE dedupe_key LIKE 'parcel-missing:%'")
    assert row is not None and row["priority"] == "normal"  # quiet hours hold it
    later = door.app.db.one("SELECT follow_up_at FROM parcels WHERE id = ?", (p.id,))
    assert later is not None and later["follow_up_at"] is not None


async def test_remind_me_is_staged_and_found_it_ends_it(door: Scenario) -> None:
    p = deliver(door, at=local(15, 42))
    await not_there(door, p.id)
    await door.tap("Erin", "Remind me")
    staged = door.app.db.one(
        "SELECT summary, executor FROM pending_actions WHERE category = 'parcel_remind'"
    )
    assert staged is not None and staged["executor"] == "parcels.remind"
    assert "ask Heavys about the missing parcel, tomorrow at 9 am" in staged["summary"]
    await door.tap("Erin", "Found it")
    kept = parcels(door).get(p.id)
    assert kept is not None and kept.collected_at is not None and kept.missing_at is None


async def test_the_later_look_says_only_whats_new(door: Scenario) -> None:
    p = deliver(door, at=local(15, 42))
    pages = Pages()
    follow(door).pages = pages  # type: ignore[assignment]
    await not_there(door, p.id)
    before = len(door.inbox("Erin"))
    clock.advance(timedelta(hours=1))
    assert await follow(door).run() == 0  # not yet: about 3 hours on
    clock.advance(timedelta(hours=2, minutes=5))
    pages.answer = Reading("delivered", left_at="Front door")  # the same
    assert await follow(door).run() == 1
    assert len(door.inbox("Erin")) == before
    assert await follow(door).run() == 0  # once only


async def test_the_later_look_tells_a_new_place(door: Scenario) -> None:
    p = deliver(door, at=local(15, 42))
    pages = Pages()
    pages.answer = Reading("delivered", left_at="Side gate")
    follow(door).pages = pages  # type: ignore[assignment]
    await not_there(door, p.id)
    clock.advance(timedelta(hours=3, minutes=5))
    await follow(door).run()
    await door.advance(hours=16)  # past quiet hours
    news = [t for t in door.inbox("Erin") if t.startswith("News on the missing parcel")]
    assert news == [
        "News on the missing parcel from Heavys: "
        "UniUni's page now says it was left at the side gate."
    ]


async def test_a_late_not_there_looks_again_in_the_morning(door: Scenario) -> None:
    clock.freeze(local(20, 40))
    p = deliver(door, at=local(20, 30))
    follow(door).pages = Pages()  # type: ignore[assignment]
    await not_there(door, p.id)
    row = door.app.db.one("SELECT follow_up_at FROM parcels WHERE id = ?", (p.id,))
    assert row is not None and row["follow_up_at"] == to_utc_iso(local(8, 0, day=29))


async def test_the_wall_note_and_chat_until_found_or_three_days(door: Scenario) -> None:
    p = deliver(door, at=local(15, 42))
    await not_there(door, p.id)
    note = WallView(door.app.services).note()
    assert note is not None
    assert note.text == "The parcel from Heavys wasn't at the door. Themi's looking into it."
    kept = parcels(door).get(p.id)
    assert kept is not None
    assert parcel_words.describe(kept, local(16).date(), kept.delivered_at.tzinfo) == (  # type: ignore[union-attr]
        "The delivery from Heavys says delivered, but it was marked not there today."
    )
    clock.advance(timedelta(days=3, minutes=1))
    after = WallView(door.app.services).note()
    assert after is None or "wasn't at the door" not in after.text


async def test_the_approved_reminder_is_a_task_for_nine_tomorrow(door: Scenario) -> None:
    p = deliver(door, at=local(15, 42))
    await not_there(door, p.id)
    said = await follow(door)._remind(
        {"parcel": p.id}, cast("ExecutionContext", SimpleNamespace(member=door.member("Erin")))
    )
    assert said == "I'll remind you tomorrow at 9 am to ask Heavys about it."
    task = door.app.db.one("SELECT title, due_on, due_time FROM tasks ORDER BY id DESC LIMIT 1")
    assert task is not None
    assert (task["title"], task["due_on"]) == ("Ask Heavys about the missing parcel", "2026-11-29")
    assert str(task["due_time"]).startswith("09:00")
    parcels(door).collected([p.id])
    again = await follow(door)._remind(
        {"parcel": p.id}, cast("ExecutionContext", SimpleNamespace(member=door.member("Erin")))
    )
    assert again == "The parcel from Heavys turned up, so no reminder."
