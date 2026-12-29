"""MV1: an event moved to another calendar (the Move Events Plan's "How a move works").
The clock starts Wednesday 21 October 2026, 9 am; the events are the next Tuesday's."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_events import local
from tests.scenarios.test_triage import ERIN, link
from themi import clock
from themi_google import keys
from themi_google.calendar_moves import UNDO_FOR, CalendarMoves

MICHAEL = "husband@gmail.com"  # the seeded family's second adult
GUESTS = [{"email": ERIN, "self": True}, {"email": "coach@example.com"}]


class House:
    def __init__(self, scenario: Scenario, fake: FakeGcal, family: str) -> None:
        self.scenario, self.fake, self.family = scenario, fake, family

    @property
    def moves(self) -> CalendarMoves:
        found = self.scenario.app.services.maybe(keys.calendar_moves)
        assert found is not None
        return found

    def erin(self) -> Any:
        return self.scenario.member("Erin")

    def account(self, name: str) -> int:
        return int(self.scenario.app.db.scalar(
            "SELECT id FROM linked_accounts WHERE member_id = ?", (self.scenario.member(name).id,)
        ))  # fmt: skip

    async def read(self) -> None:
        await self.scenario.run_periodic("calendar.busy")

    def where(self, event_id: str) -> str | None:
        """Which calendar of whose the event is on now: "erin:primary", "erin:family"..."""
        for who, address in (("erin", ERIN), ("husband", MICHAEL)):
            found = self.fake.find(address, event_id)
            if found is not None:
                return f"{who}:{'family' if found[0] == self.family else found[0]}"
        return None

    def on(self, address: str, calendar: str = "primary") -> list[dict[str, Any]]:
        return self.fake.live(address, self.family if calendar == "family" else calendar)


@pytest.fixture
async def house(
    scenario: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal, site: httpx.AsyncClient
) -> House:
    """Erin and Michael linked; the family calendar on Erin's account, read with her own."""
    await link(scenario, site, fake_google, "Erin", ERIN)
    await link(scenario, site, fake_google, "Husband", MICHAEL)
    sync = scenario.app.services.maybe(keys.household_calendar)
    assert sync is not None
    target = await sync.target()
    reader = scenario.app.services.maybe(keys.calendars)
    assert reader is not None
    reader.choose(target.account.id, [("primary", "primary"), (target.calendar_id, "Themi")])
    return House(scenario, fake_gcal, target.calendar_id)


async def test_within_one_account_its_googles_own_move(house: House) -> None:
    cake = house.fake.add_event(ERIN, local(16, 30, day=27), local(17, day=27),
                                summary="Pick up the cake", location="Rosie's")  # fmt: skip
    await house.read()
    erin = house.erin()
    assert house.moves.why_not(erin.id, "primary", cake, None) == ""
    where = {w.key: w for w in house.moves.where_to(erin.id, "primary", cake)}
    assert where[ERIN].here and where[house.family].same_account
    moved = await house.moves.move(erin.id, "primary", cake, house.family, "one", erin)
    assert moved is not None and moved.to_event == cake
    assert house.where(cake) == "erin:family"
    assert house.fake.calls_to("move") == 1 and house.fake.calls_to("insert") == 0
    row = house.scenario.app.db.one("SELECT * FROM calendar_moves")
    assert row is not None and "cake" not in repr(row).lower()  # ids and calendars only
    # what's kept follows at once
    shown = house.scenario.app.db.scalar(
        "SELECT calendar_id FROM calendar_entries WHERE event_id = ?", (cake,)
    )
    assert shown == house.family
    back = await house.moves.undo(moved.id, erin)
    assert back is not None and back.undone
    assert house.where(cake) == "erin:primary"


async def test_to_another_account_its_a_copy_then_a_delete_and_guests_hear(
    house: House,
) -> None:
    swim = house.fake.add_event(ERIN, local(17, 30, day=27), local(18, 15, day=27),
                                summary="Swim lessons", attendees=GUESTS,
                                description="Bring goggles")  # fmt: skip
    await house.read()
    erin = house.erin()
    where = {w.key: w for w in house.moves.where_to(erin.id, "primary", swim)}
    michaels = next(w for w in where.values() if w.account_id == house.account("Husband"))
    assert not michaels.same_account
    assert await house.moves.guests(erin.id, "primary", swim) == 1
    moved = await house.moves.move(erin.id, "primary", swim, michaels.key, "one", erin)
    assert moved is not None
    (copy,) = house.on(MICHAEL)
    assert (copy["summary"], copy["description"]) == ("Swim lessons", "Bring goggles")
    assert copy["attendees"] == [{"email": "coach@example.com"}]
    assert house.where(swim) is None  # the original is gone
    assert ("insert", "all") in house.fake.sent_updates
    assert ("delete", "all") in house.fake.sent_updates
    back = await house.moves.undo(moved.id, erin)
    assert back is not None
    assert house.on(MICHAEL) == []
    assert [e["summary"] for e in house.on(ERIN)] == ["Swim lessons"]


async def test_no_guests_nobody_is_told(house: House) -> None:
    cake = house.fake.add_event(ERIN, local(16, day=27), local(17, day=27), summary="Cake")
    await house.read()
    erin = house.erin()
    michaels = next(w for w in house.moves.where_to(erin.id, "primary", cake)
                    if w.account_id == house.account("Husband"))  # fmt: skip
    await house.moves.move(erin.id, "primary", cake, michaels.key, "one", erin)
    assert {u for _, u in house.fake.sent_updates} == {"none"}


async def test_a_refused_delete_leaves_it_only_where_it_was(house: House) -> None:
    cake = house.fake.add_event(ERIN, local(16, day=27), local(17, day=27), summary="Cake")
    await house.read()
    erin = house.erin()
    michaels = next(w for w in house.moves.where_to(erin.id, "primary", cake)
                    if w.account_id == house.account("Husband"))  # fmt: skip
    house.fake.fail("delete", 500)
    moved = await house.moves.move(erin.id, "primary", cake, michaels.key, "one", erin)
    assert moved is None
    assert house.where(cake) == "erin:primary"
    assert house.on(MICHAEL) == []  # the copy went back out
    assert house.scenario.app.db.scalar("SELECT COUNT(*) FROM calendar_moves") == 0
    status = house.scenario.app.db.scalar(
        "SELECT status FROM pending_actions WHERE category = 'calendar_move'"
    )
    assert status == "done"  # told at once, not left to try again


async def test_what_cant_move_says_why(house: House) -> None:
    erin = house.erin()
    m = house.moves
    assert m.why_not(erin.id, "primary", "x", "copy:e1") == "copy"
    assert m.why_not(erin.id, "primary", "x", "task:12") == "kept"
    assert m.why_not(erin.id, "primary", "x", "task-block:3") == "kept"
    assert m.why_not(erin.id, "primary", "x", "maintenance:4") == "kept"
    cake = house.fake.add_event(ERIN, local(16, day=27), local(17, day=27), summary="Cake")
    await house.read()
    assert m.why_not(erin.id, "primary", cake, "event:7") == ""  # made from chat: it moves
    assert m.why_not(erin.id, "primary", cake, None, private=True) == "private"
    assert m.why_not(erin.id, "primary", cake, None, private=True, by=erin) == ""
    michael = house.scenario.member("Husband")
    assert m.why_not(erin.id, "primary", cake, None, private=True, by=michael) == "private"
    book = house.fake.add_event(ERIN, local(19, day=27), local(21, day=27), summary="Book club",
                                organizer={"email": "priya@example.com"})  # fmt: skip
    await house.read()
    assert await m.invite(erin.id, "primary", book)
    assert not await m.invite(erin.id, "primary", cake)


async def test_a_calendar_themi_can_only_read_isnt_offered_and_cant_be_moved_from(
    house: House,
) -> None:
    school = house.fake.add_calendar(ERIN, "School", access_role="reader")
    reader = house.scenario.app.services.maybe(keys.calendars)
    assert reader is not None
    account = house.account("Erin")
    reader.choose(account, [("primary", "primary"), (house.family, "Themi"), (school, "School")])
    day = house.fake.add_event(ERIN, local(8, day=27), local(15, day=27), summary="Field trip",
                               calendar=school)  # fmt: skip
    cake = house.fake.add_event(ERIN, local(16, day=27), local(17, day=27), summary="Cake")
    await house.read()
    erin = house.erin()
    assert reader.access(account, school) == "reader"
    assert school not in {w.calendar_id for w in house.moves.where_to(erin.id, "primary", cake)}
    assert house.moves.why_not(erin.id, school, day, None) == "read_only"


async def test_just_this_one_of_a_series(house: House) -> None:
    series = house.fake.add_series(ERIN, _week(0), _week(0, end=True),
                                   "RRULE:FREQ=WEEKLY;COUNT=4", summary="Swim")  # fmt: skip
    await house.read()
    erin = house.erin()
    second = house.fake.instance_id(series, _week(1))
    assert house.where(second) == "erin:primary"
    moved = await house.moves.move(erin.id, "primary", second, house.family, "this", erin)
    assert moved is not None and moved.part == "this"
    assert house.where(second) is None  # cancelled on the series
    (one_off,) = house.on(ERIN, "family")
    assert "recurrence" not in one_off and one_off["summary"] == "Swim"
    assert house.where(house.fake.instance_id(series, _week(0))) == "erin:primary"
    back = await house.moves.undo(moved.id, erin)
    assert back is not None
    assert house.where(second) == "erin:primary"
    assert house.on(ERIN, "family") == []


async def test_every_one_after_from_the_first_moves_the_whole_series(house: House) -> None:
    series = house.fake.add_series(ERIN, _week(0), _week(0, end=True),
                                   "RRULE:FREQ=WEEKLY;COUNT=4", summary="Swim")  # fmt: skip
    await house.read()
    erin = house.erin()
    first = house.fake.instance_id(series, _week(0))
    moved = await house.moves.move(erin.id, "primary", first, house.family, "following", erin)
    assert moved is not None and moved.to_event == first
    assert house.fake.calls_to("move") == 1
    assert [e["id"] for e in house.on(ERIN, "family")] == [series]
    back = await house.moves.undo(moved.id, erin)
    assert back is not None
    assert [e["id"] for e in house.on(ERIN)] == [series]


async def test_every_one_after_from_a_later_one_to_another_account(house: House) -> None:
    series = house.fake.add_series(ERIN, _week(0), _week(0, end=True),
                                   "RRULE:FREQ=WEEKLY;COUNT=6", summary="Swim")  # fmt: skip
    await house.read()
    erin = house.erin()
    # the fifth was changed on its own, the fourth cancelled
    reader = house.scenario.app.services.get(keys.calendar)
    client = reader.client(house.account("Erin"))
    fifth = house.fake.instance_id(series, _week(4))
    got = await client.get_event("primary", fifth)
    await client.update_event("primary", fifth, {**got, "summary": "Swim (pool closed: gym)"})
    await client.delete_event("primary", house.fake.instance_id(series, _week(3)))
    await house.read()
    third = house.fake.instance_id(series, _week(2))
    michaels = next(w for w in house.moves.where_to(erin.id, "primary", third)
                    if w.account_id == house.account("Husband"))  # fmt: skip
    moved = await house.moves.move(erin.id, "primary", third, michaels.key,
                                   "following", erin)  # fmt: skip
    assert moved is not None
    (old,) = house.on(ERIN)
    assert old["recurrence"] == ["RRULE:FREQ=WEEKLY;COUNT=2"]
    new_series, one_off = sorted(house.on(MICHAEL), key=lambda e: "recurrence" in e,
                                 reverse=True)  # fmt: skip
    assert new_series["start"]["dateTime"] == _week(2)
    assert new_series["recurrence"][0] == "RRULE:FREQ=WEEKLY;COUNT=4"
    assert len(new_series["recurrence"]) == 3  # the cancelled and the changed one left out
    assert one_off["summary"] == "Swim (pool closed: gym)"
    listed = await house.scenario.app.services.get(keys.calendar).client(
        house.account("Husband")).instances("primary", new_series["id"])  # fmt: skip
    assert len(listed) == 2  # the third and the sixth; the fifth is the one-off
    assert house.where(moved.to_event) == "husband:primary"
    back = await house.moves.undo(moved.id, erin)
    assert back is not None
    assert house.on(MICHAEL) == []
    (old,) = house.on(ERIN)
    assert old["recurrence"] == ["RRULE:FREQ=WEEKLY;COUNT=6"]


async def test_an_event_themi_made_keeps_its_record(house: House) -> None:
    db = house.scenario.app.db
    cake = house.fake.add_event(ERIN, local(16, day=27), local(17, day=27), summary="Cake",
                                extendedProperties={"private": {"themi": "event:1"}})  # fmt: skip
    db.execute(
        "INSERT INTO themi_events (id, member_id, account_id, calendar_id, event_id, title, "
        "starts_at, ends_at, source, created_at) VALUES (1, ?, ?, 'primary', ?, 'Cake', "
        "'2026-10-27T23:00:00+00:00', '2026-10-28T00:00:00+00:00', 'chat', "
        "'2026-10-21T16:00:00+00:00')",
        (house.erin().id, house.account("Erin"), cake),
    )
    await house.read()
    erin = house.erin()
    michaels = next(w for w in house.moves.where_to(erin.id, "primary", cake)
                    if w.account_id == house.account("Husband"))  # fmt: skip
    moved = await house.moves.move(erin.id, "primary", cake, michaels.key, "one", erin)
    assert moved is not None
    row = db.one("SELECT account_id, calendar_id, event_id FROM themi_events WHERE id = 1")
    assert row is not None
    assert (row["account_id"], row["event_id"]) == (house.account("Husband"), moved.to_event)
    (copy,) = house.on(MICHAEL)
    assert copy["extendedProperties"]["private"]["themi"] == "event:1"


async def test_undo_lasts_two_minutes(house: House) -> None:
    cake = house.fake.add_event(ERIN, local(16, day=27), local(17, day=27), summary="Cake")
    await house.read()
    erin = house.erin()
    moved = await house.moves.move(erin.id, "primary", cake, house.family, "one", erin)
    assert moved is not None
    await house.scenario.advance(minutes=3)
    assert await house.moves.undo(moved.id, erin) is None
    assert house.where(cake) == "erin:family"


def _week(n: int, *, end: bool = False) -> str:
    """The Tuesday n weeks from the 27th, 5:30 pm (or its 6:15 end), as Google writes it."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    start = datetime(2026, 10, 27, 17, 30, tzinfo=ZoneInfo("America/Los_Angeles"))
    at = start + timedelta(weeks=n) + (timedelta(minutes=45) if end else timedelta(0))
    return at.isoformat()


# ----- MV4: the owner's note -------------------------------------------------------------


def notes(house: House) -> list[tuple[str, str, str]]:
    """What's waiting in the outbox from moves: (to whom, priority, words)."""
    names = {m.id: m.name for m in house.scenario.app.store.list_members()}
    return [
        (names[int(r["member_id"])], str(r["priority"]), str(r["text"]))
        for r in house.scenario.app.db.query(
            "SELECT member_id, priority, text FROM outbox WHERE kind = 'calendar' ORDER BY id"
        )
    ]


async def when_undo_ends(house: House) -> list[tuple[str, str, str]]:
    clock.advance(UNDO_FOR + timedelta(seconds=1))
    await house.scenario.run_jobs()
    return notes(house)


async def swim(house: House, address: str = ERIN) -> str:
    swim = house.fake.add_event(address, local(17, 30, day=27), local(18, 15, day=27),
                                summary="Swim lessons")  # fmt: skip
    await house.read()
    return swim


async def test_from_a_frame_the_owner_hears_once_undo_ends(house: House) -> None:
    lessons = await swim(house)
    erin = house.erin()
    await house.moves.move(erin.id, "primary", lessons, house.family, "one", erin,
                           from_wall="Kitchen")  # fmt: skip
    assert notes(house) == []  # not while Undo is there
    assert await when_undo_ends(house) == [
        ("Erin", "low", "Swim lessons moved from your calendar to the family calendar, "
                        "from the Kitchen frame.")
    ]  # fmt: skip


async def test_from_a_phone_the_one_who_moved_it_isnt_told_but_the_other_is(
    house: House,
) -> None:
    lessons = await swim(house)
    erin, husband = house.erin(), house.scenario.member("Husband")
    await house.moves.move(erin.id, "primary", lessons, MICHAEL, "one", erin)  # Erin's phone
    assert await when_undo_ends(house) == [
        ("Husband", "low", "Swim lessons moved from Erin's calendar to your calendar, "
                           "from Erin's phone.")
    ]  # fmt: skip
    moved = house.scenario.app.db.one("SELECT to_event FROM calendar_moves")
    assert moved is not None
    await house.read()
    await house.moves.move(husband.id, "primary", str(moved["to_event"]), ERIN, "one", husband)
    assert (await when_undo_ends(house))[1:] == [
        ("Erin", "low", "Swim lessons moved from Husband's calendar to your calendar, "
                        "from Husband's phone.")
    ]  # fmt: skip


async def test_nobody_is_told_for_the_family_calendar(house: House) -> None:
    picnic = house.fake.add_event(ERIN, local(12, day=27), local(14, day=27), summary="Picnic",
                                  calendar=house.family)  # fmt: skip
    await house.read()
    erin = house.erin()
    moved = await house.moves.move(erin.id, house.family, picnic, ERIN, "one", erin,
                                   from_wall="Kitchen")  # fmt: skip
    assert moved is not None
    assert await when_undo_ends(house) == [
        ("Erin", "low", "Picnic moved from the family calendar to your calendar, "
                        "from the Kitchen frame.")
    ]  # fmt: skip  # Erin's own calendar it joined: her; the family's: nobody
    await house.read()
    await house.moves.move(erin.id, "primary", picnic, house.family, "one", erin)
    assert len(await when_undo_ends(house)) == 1  # from her phone, to the family's: none


async def test_an_undone_move_sends_nothing(house: House) -> None:
    lessons = await swim(house)
    erin = house.erin()
    moved = await house.moves.move(erin.id, "primary", lessons, house.family, "one", erin,
                                   from_wall="Kitchen")  # fmt: skip
    assert moved is not None
    assert await house.moves.undo(moved.id, erin, from_wall="Kitchen") is not None
    assert await when_undo_ends(house) == []


async def test_two_moves_in_the_window_send_one_note_or_none(house: House) -> None:
    lessons = await swim(house)
    erin = house.erin()
    await house.moves.move(erin.id, "primary", lessons, house.family, "one", erin,
                           from_wall="Kitchen")  # fmt: skip
    clock.advance(timedelta(minutes=1))
    await house.read()
    await house.moves.move(erin.id, house.family, lessons, MICHAEL, "one", erin,
                           from_wall="Kitchen")  # fmt: skip
    clock.advance(timedelta(minutes=2))
    await house.scenario.run_jobs()
    assert notes(house) == [  # from where it started to where it ended
        ("Erin", "low", "Swim lessons moved from your calendar to Husband's calendar, "
                        "from the Kitchen frame."),
        ("Husband", "low", "Swim lessons moved from Erin's calendar to your calendar, "
                           "from the Kitchen frame."),
    ]  # fmt: skip


async def test_moved_and_moved_back_in_the_window_sends_none(house: House) -> None:
    lessons = await swim(house)
    erin = house.erin()
    await house.moves.move(erin.id, "primary", lessons, house.family, "one", erin,
                           from_wall="Kitchen")  # fmt: skip
    clock.advance(timedelta(minutes=1))
    await house.read()
    await house.moves.move(erin.id, house.family, lessons, ERIN, "one", erin,
                           from_wall="Kitchen")  # fmt: skip
    assert await when_undo_ends(house) == []


# ----- F102a: what Google won't move -------------------------------------------------------


async def test_a_gmail_event_moves_as_a_copy_and_a_delete_within_one_account(
    house: House,
) -> None:
    flight = house.fake.add_event(ERIN, local(17, 15, day=27), local(18, 45, day=27),
                                  summary="Flight to Denver", location="Grand Junction GJT",
                                  eventType="fromGmail")  # fmt: skip
    await house.read()
    erin = house.erin()
    details = await house.moves.details(erin.id, "primary", flight)
    assert details.kind == "fromGmail"
    moved = await house.moves.move(erin.id, "primary", flight, house.family, "one", erin)
    assert moved is not None
    assert house.fake.calls_to("move") == 0  # Google refuses to move these
    (copy,) = house.on(ERIN, "family")
    assert (copy["summary"], copy["location"]) == ("Flight to Denver", "Grand Junction GJT")
    assert copy.get("eventType", "default") == "default"
    assert house.where(flight) is None  # the original is gone
    back = await house.moves.undo(moved.id, erin)
    assert back is not None
    assert house.on(ERIN, "family") == []
    assert [e["summary"] for e in house.on(ERIN)] == ["Flight to Denver"]


async def test_a_gmail_event_whose_delete_is_refused_stays_only_where_it_was(
    house: House,
) -> None:
    flight = house.fake.add_event(ERIN, local(17, day=27), local(18, day=27),
                                  summary="Flight", eventType="fromGmail")  # fmt: skip
    await house.read()
    erin = house.erin()
    house.fake.fail("delete", 500)
    moved = await house.moves.move(erin.id, "primary", flight, house.family, "one", erin)
    assert moved is None
    assert house.where(flight) == "erin:primary"
    assert house.on(ERIN, "family") == []


async def test_googles_refusal_logs_its_reason_code(
    house: House, caplog: pytest.LogCaptureFixture
) -> None:
    flight = house.fake.add_event(ERIN, local(17, day=27), local(18, day=27),
                                  summary="Flight", eventType="focusTime")  # fmt: skip
    await house.read()
    client = house.moves._client(house.account("Erin"))  # pyright: ignore[reportPrivateUsage]
    with caplog.at_level("INFO"), pytest.raises(Exception, match="HTTP 400"):
        await client.move_event("primary", flight, house.family, send_updates="none")
    assert "eventTypeRestriction" in caplog.text
    assert "Flight" not in caplog.text
