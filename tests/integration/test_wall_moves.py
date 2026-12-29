"""MV2: Move to another calendar, from an event's card on the wall (the Move Events Plan's
"What the family sees"). The scenario's day is Wednesday 21 October 2026, 9 am, Los Angeles."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import timedelta
from typing import Any

import httpx
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.google_oauth import FakeGoogle
from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_screen import calendar, frame, share, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_calendar_two_services import Work
from tests.scenarios.test_day_summary import local
from tests.scenarios.test_triage import ERIN, link
from themi import clock
from themi.calendars import Can
from themi.calendars.series import Series
from themi.core.calendar_view import CalendarPreferences
from themi.storage.secrets import Secret
from themi_google import keys

__all__ = ["calendar"]  # the fixture
HUSBAND = "husband@gmail.com"
UNDO = r'hx-post="(/wall/view/event/undo\?[^"]+)" hx-vals=\'\{"move": "(\d+)"\}'


@pytest.fixture
async def house(calendar: Scenario, fake_google: FakeGoogle, fake_gcal: FakeGcal) -> Scenario:
    """Erin's and her husband's calendars, and the family calendar (read with Erin's)."""
    async with web_client(calendar) as site:
        await link(calendar, site, fake_google, "Husband", HUSBAND)
    sync = calendar.app.services.maybe(keys.household_calendar)
    assert sync is not None
    target = await sync.target()
    reader = calendar.app.services.maybe(keys.calendars)
    assert reader is not None
    reader.choose(target.account.id, [("primary", "primary"), (target.calendar_id, "Themi")])
    fake_gcal.share(ERIN, target.calendar_id, HUSBAND)  # both adults read the family calendar
    husband = int(calendar.app.db.scalar(
        "SELECT id FROM linked_accounts WHERE member_id = ?", (calendar.member("Husband").id,)
    ))  # fmt: skip
    reader.choose(husband, [("primary", "primary"), (target.calendar_id, "Themi")])
    share(calendar)
    calendar.family_calendar = target.calendar_id  # type: ignore[attr-defined]
    return calendar


class Frame:
    """A paired frame's client, with its CSRF token."""

    def __init__(self, s: Scenario, client: httpx.AsyncClient, csrf: str) -> None:
        self.s, self.client, self.csrf = s, client, csrf

    async def get(self, path: str) -> httpx.Response:
        return await self.client.get(path, headers={"HX-Request": "true"})

    async def post(self, path: str, **data: str) -> httpx.Response:
        return await self.client.post(
            path, data=data, headers={"X-CSRF-Token": self.csrf, "HX-Request": "true"}
        )


async def on_a_phone(s: Scenario, name: str) -> Any:
    """`name` signed in on their phone: the wall as they see it there (MV3)."""
    client = web_client(s)
    opened = await client.__aenter__()
    await sign_in(s, opened, name)
    page = await opened.get("/wall")
    csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', page.text)
    assert csrf
    return client, Frame(s, opened, csrf[1])


async def on_the_frame(s: Scenario) -> Any:
    client = web_client(s)
    opened = await client.__aenter__()
    await frame(s, opened)
    page = await opened.get("/wall")
    csrf = re.search(r'"X-CSRF-Token": "([^"]+)"', page.text)
    assert csrf
    return client, Frame(s, opened, csrf[1])


async def card_of(f: Frame, title: str) -> str:
    """The Event view's address of the event the wall shows with `title`."""
    await f.s.run_periodic("calendar.busy")
    page = (await f.get("/wall")).text
    for found in re.finditer(r'hx-get="(/wall/view/event\?[^"]+)"', page):
        address = found[1].replace("&amp;", "&")
        if title in (await f.get(address)).text:
            return address
    raise AssertionError(f"no card for {title}")


def moving(address: str, to: str = "") -> str:
    path = address.replace("/wall/view/event?", "/wall/view/event/move?")
    return f"{path}&to={to}" if to else path


def vals(page: str, name: str) -> dict[str, str]:
    """The hx-vals of the picker's row (or button) whose words start with `name`."""
    for found in re.finditer(r"<button[^>]*?hx-vals='([^']+)'[^>]*>(.*?)</button>", page, re.S):
        if words(found[2]).startswith(name):
            return dict(json.loads(found[1].replace("&#34;", '"')))
    raise AssertionError(f"no button {name}")


@pytest.fixture
async def wall_frame(house: Scenario) -> Any:
    client, f = await on_the_frame(house)
    yield f
    await client.__aexit__(None, None, None)


def moves_staged(s: Scenario) -> list[dict[str, Any]]:
    return [
        {**json.loads(r["payload"]), "by": r["member_id"]}
        for r in s.app.db.query(
            "SELECT member_id, payload FROM pending_actions WHERE category = 'calendar_move'"
        )
    ]


async def test_the_card_offers_move_and_the_phones_line_goes(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    card = await wall_frame.get(await card_of(wall_frame, "Pick up the cake"))
    shown = words(card.text)
    assert "Move to another calendar" in shown
    assert "Events are changed from your phones" not in shown


async def test_the_picker_lists_every_calendar_it_can_go_to(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    picker = await wall_frame.get(moving(await card_of(wall_frame, "Pick up the cake")))
    shown = words(picker.text)
    assert "Which calendar should it be on? Its time, place and guests stay the same." in shown
    assert "Erin's calendar Here now" in shown.replace("&#39;", "'")
    assert "The family calendar Shows in the Family row, for everyone" in shown
    assert "Husband's calendar Shows in Husband's row" in shown.replace("&#39;", "'")
    assert "Keep it where it is" in shown
    assert 'aria-current="true"' in picker.text  # the one it's on, ticked, not tappable


async def test_a_move_says_so_with_undo_and_redraws_the_wall(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    s = wall_frame.s
    cake = fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    address = await card_of(wall_frame, "Pick up the cake")
    picker = (await wall_frame.get(moving(address))).text
    moved = await wall_frame.post(moving(address), **vals(picker, "The family calendar"))
    assert "Moved to the family calendar." in words(moved.text)
    assert "Undo" in words(moved.text)
    assert moved.headers.get("HX-Trigger") == "wall-refresh"
    assert fake_gcal.find(ERIN, cake)[0] == s.family_calendar  # type: ignore[attr-defined,index]
    (staged,) = moves_staged(s)
    assert staged["by"] == s.member("Erin").id  # on a frame: whose calendar it left
    assert staged["from_wall"]  # the frame's name, for the audit
    today = (await wall_frame.get("/wall/part/today")).text
    assert "Pick up the cake" in today
    undo = re.search(UNDO, moved.text)
    assert undo
    back = await wall_frame.post(undo[1].replace("&amp;", "&"), move=undo[2])
    assert "Back on Erin&#39;s calendar." in words(back.text)
    assert fake_gcal.find(ERIN, cake)[0] == "primary"  # type: ignore[index]


async def test_undo_is_gone_once_its_too_late(wall_frame: Frame, fake_gcal: FakeGcal) -> None:
    cake = fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    address = await card_of(wall_frame, "Pick up the cake")
    picker = (await wall_frame.get(moving(address))).text
    moved = await wall_frame.post(moving(address), **vals(picker, "The family calendar"))
    undo = re.search(UNDO, moved.text)
    assert undo
    clock.advance(timedelta(minutes=3))
    late = await wall_frame.post(undo[1].replace("&amp;", "&"), move=undo[2])
    assert "That can't be undone now, so it stays here." in words(late.text).replace("&#39;", "'")
    assert fake_gcal.find(ERIN, cake)[0] != "primary"  # type: ignore[index]


async def test_a_repeating_event_asks_which_ones(wall_frame: Frame, fake_gcal: FakeGcal) -> None:
    series = fake_gcal.add_series(ERIN, local(17, 30), local(18, 15), "RRULE:FREQ=WEEKLY;COUNT=4",
                                  summary="Swim lessons")  # fmt: skip
    address = await card_of(wall_frame, "Swim lessons")
    picker = (await wall_frame.get(moving(address))).text
    assert "hx-post" not in picker.split("sheet-moves")[1].split("</ul>")[0]  # rows ask first
    family = wall_frame.s.family_calendar  # type: ignore[attr-defined]
    which = await wall_frame.get(moving(address, family))
    shown = words(which.text).replace("&#39;", "'")
    assert "Move to the family calendar" in shown and "This one repeats." in shown
    assert "Just this one The other Wednesdays stay on Erin's calendar" in shown
    assert "This one and every one after Earlier ones stay where they are" in shown
    assert "Pick another calendar" in shown
    moved = await wall_frame.post(moving(address), **vals(which.text, "Just this one"))
    assert ("This one moved to the family calendar. The other Wednesdays stay on Erin's "
            "calendar.") in words(moved.text).replace("&#39;", "'")  # fmt: skip
    first = fake_gcal.instance_id(series, local(17, 30))
    assert fake_gcal.find(ERIN, first) is None
    assert [e["summary"] for e in fake_gcal.live(ERIN, family)] == ["Swim lessons"]


async def test_what_cant_move_says_why_instead(wall_frame: Frame, fake_gcal: FakeGcal) -> None:
    fake_gcal.add_event(ERIN, local(13), local(14), summary="Fix the gate",
                        extendedProperties={"private": {"themi": "routine:4"}})  # fmt: skip
    card = words((await wall_frame.get(await card_of(wall_frame, "Fix the gate"))).text)
    assert "Move to another calendar" not in card
    assert (
        "Themi keeps this in step with something else it looks after, so it stays where it is."
        in card
    )


async def test_an_invite_someone_else_sent_says_so_in_the_picker(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(19, 30), local(21), summary="Book club",
                        organizer={"email": "priya@example.com"})  # fmt: skip
    picker = words((await wall_frame.get(moving(await card_of(wall_frame, "Book club")))).text)
    assert "Someone else sent this invite, so only they can move it." in picker
    assert "Back to the event" in picker


async def test_a_gmail_event_says_it_moves_as_a_copy(  # F102a
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    flight = fake_gcal.add_event(ERIN, local(17, 15), local(18, 45), summary="Flight to Denver",
                                 eventType="fromGmail")  # fmt: skip
    address = await card_of(wall_frame, "Flight to Denver")
    picker = (await wall_frame.get(moving(address))).text
    shown = words(picker)
    assert ("Gmail added this one, so it moves as a copy, and Gmail won't update the copy if "
            "the booking changes.") in shown.replace("&#39;", "'")  # fmt: skip
    moved = await wall_frame.post(moving(address), **vals(picker, "The family calendar"))
    assert "Moved to the family calendar." in words(moved.text)
    assert fake_gcal.find(ERIN, flight) is None
    family = wall_frame.s.family_calendar  # type: ignore[attr-defined]
    assert [e["summary"] for e in fake_gcal.live(ERIN, family)] == ["Flight to Denver"]


@pytest.mark.parametrize(
    ("kind", "said"),
    [
        ("birthday", "Google adds birthdays from contacts, so this one stays where it is."),
        ("focusTime", "Google keeps focus time on Erin's own calendar, so it stays there."),
        (
            "outOfOffice",
            "Google keeps out-of-office time on Erin's own calendar, so it stays there.",
        ),
        (
            "workingLocation",
            "Google keeps a working location on Erin's own calendar, so it stays there.",
        ),
    ],
)
async def test_what_google_wont_move_says_why_in_the_picker(  # F102a
    wall_frame: Frame, fake_gcal: FakeGcal, kind: str, said: str
) -> None:
    fake_gcal.add_event(ERIN, local(13), local(14), summary="Special", eventType=kind)
    picker = words((await wall_frame.get(moving(await card_of(wall_frame, "Special")))).text)
    assert said in picker.replace("&#39;", "'")
    assert "Back to the event" in picker


async def test_a_private_event_on_the_frame_says_where_to_move_it_from(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    s = wall_frame.s
    erin = s.member("Erin")
    s.app.store.save_preferences(
        erin, erin.id, CalendarPreferences, calendar_details="me", wall_details=False
    )
    fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Therapy")
    await s.run_periodic("calendar.busy")
    page = (await wall_frame.get("/wall")).text
    address = re.search(r'hx-get="(/wall/view/event\?[^"]+)"', page)
    assert address
    card = words((await wall_frame.get(address[1].replace("&amp;", "&"))).text)
    assert "This one's private. It can be moved from Erin's phone." in card.replace("&#39;", "'")


async def test_google_refusing_says_so_and_nothing_moves(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    cake = fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    address = await card_of(wall_frame, "Pick up the cake")
    picker = (await wall_frame.get(moving(address))).text
    fake_gcal.fail("move", 500)
    moved = await wall_frame.post(moving(address), **vals(picker, "The family calendar"))
    shown = words(moved.text).replace("&#39;", "'")
    assert "Google didn't take that move, so it's still on Erin's calendar." in shown
    assert "Undo" not in shown
    assert fake_gcal.find(ERIN, cake)[0] == "primary"  # type: ignore[index]


async def test_a_move_needs_the_frames_token(wall_frame: Frame, fake_gcal: FakeGcal) -> None:
    cake = fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    address = await card_of(wall_frame, "Pick up the cake")
    family = wall_frame.s.family_calendar  # type: ignore[attr-defined]
    forged = await wall_frame.client.post(
        moving(address), data={"to": family, "part": "one"}, headers={"X-CSRF-Token": "forged"}
    )
    assert forged.status_code == 403
    assert fake_gcal.find(ERIN, cake)[0] == "primary"  # type: ignore[index]
    assert moves_staged(wall_frame.s) == []


async def test_after_a_move_to_the_family_calendar_both_can_have_it(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    address = await card_of(wall_frame, "Pick up the cake")
    picker = (await wall_frame.get(moving(address))).text
    moved = words((await wall_frame.post(moving(address),
                                         **vals(picker, "The family calendar"))).text)  # fmt: skip
    assert "Send to Erin's phone" in moved.replace("&#39;", "'")
    assert "Send to Husband's phone" in moved.replace("&#39;", "'")


# ----- F104a: further ahead than what's kept ---------------------------------------------


async def far_card(f: Frame, title: str, day: str = "2026-11-17") -> str:
    """The Event view's address of an event on the calendar screen's `day`."""
    await f.s.run_periodic("calendar.busy")
    page = (await f.get(f"/wall/calendar?day={day}")).text
    for found in re.finditer(r'hx-get="(/wall/view/event\?[^"]+)"', page):
        if title in page:
            return found[1].replace("&amp;", "&")
    raise AssertionError(f"no card for {title}")


def far(hour: int) -> str:
    return local(hour).replace("2026-10-21", "2026-11-17").replace("-07:00", "-08:00")


async def test_an_event_weeks_ahead_opens_moves_and_comes_back(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    s = wall_frame.s
    trip = fake_gcal.add_event(ERIN, far(15), far(16), summary="Dentist for all")
    address = await far_card(wall_frame, "Dentist for all")
    card = words((await wall_frame.get(address)).text)
    assert "Dentist for all" in card and "Move to another calendar" in card
    picker = (await wall_frame.get(moving(address))).text
    moved = await wall_frame.post(moving(address), **vals(picker, "The family calendar"))
    assert "Moved to the family calendar." in words(moved.text)
    assert "Send to Husband's phone" in words(moved.text).replace("&#39;", "'")  # its new place
    assert fake_gcal.find(ERIN, trip)[0] == s.family_calendar  # type: ignore[attr-defined,index]
    undo = re.search(UNDO, moved.text)
    assert undo
    back = await wall_frame.post(undo[1].replace("&amp;", "&"), move=undo[2])
    assert "Back on Erin&#39;s calendar." in words(back.text)
    assert fake_gcal.find(ERIN, trip)[0] == "primary"  # type: ignore[index]


async def test_a_copy_weeks_ahead_still_says_why_it_stays(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, far(15), far(16), summary="Recital",
                        extendedProperties={"private": {"themi": "copy:gone"}})  # fmt: skip
    card = words((await wall_frame.get(await far_card(wall_frame, "Recital"))).text)
    assert "Themi copied this" in card
    assert "Move to another calendar" not in card


# ----- F104b: all-day events open, and a card goes back to the day it was opened from ------


def chip_of(page: str, title: str) -> str:
    """The address an all-day event's chip opens."""
    found = re.search(rf'<button[^>]*class="pill[^>]*hx-get="([^"]+)"[^>]*>{title}</button>', page)
    assert found, f"{title} can't be tapped"
    return found[1].replace("&amp;", "&")


async def test_an_all_day_event_opens_moves_and_goes_back_to_its_day(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    s = wall_frame.s
    trip = fake_gcal.add_event(
        ERIN, "2026-11-17", "2026-11-18", summary="Grandma visits", all_day=True
    )
    await s.run_periodic("calendar.busy")
    here = "/wall/calendar?day=2026-11-17"
    address = chip_of((await wall_frame.get(here)).text, "Grandma visits")
    card = (await wall_frame.get(address)).text
    assert "Back to Tuesday, November 17" in words(card)
    assert card.count(f'hx-get="{here}"') == 3  # the button, the X and the dimmed screen
    assert "data-close>" not in card and "data-close aria" not in card
    picker = (await wall_frame.get(moving(address))).text
    assert f'hx-get="{here}"' in picker
    moved = (await wall_frame.post(moving(address), **vals(picker, "The family calendar"))).text
    assert "Moved to the family calendar." in words(moved)
    assert "Back to Tuesday, November 17" in words(moved)
    assert fake_gcal.find(ERIN, trip)[0] == s.family_calendar  # type: ignore[attr-defined,index]
    sent = await wall_frame.post(
        address.replace("/wall/view/event?", "/wall/view/event/send?"), to=str(s.member("Erin").id)
    )
    # it's on another calendar now, so the old address finds nothing to send
    assert sent.text == ""


async def test_all_day_events_open_from_today_and_the_day_view(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, "2026-10-21", "2026-10-22", summary="Bin day", all_day=True)
    await wall_frame.s.run_periodic("calendar.busy")
    home = chip_of((await wall_frame.get("/wall")).text, "Bin day")
    assert "Back to the wall" in (await wall_frame.get(home)).text
    day = chip_of((await wall_frame.get("/wall/view/day/2026-10-21")).text, "Bin day")
    card = (await wall_frame.get(day)).text
    assert 'hx-get="/wall/view/day/2026-10-21"' in card
    assert "Back to Wednesday, October 21" in words(card)


async def test_a_timed_event_goes_back_to_its_day_after_sending_too(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, far(15), far(16), summary="Dentist for all")
    address = await far_card(wall_frame, "Dentist for all")
    assert "Back to Tuesday, November 17" in words((await wall_frame.get(address)).text)
    sent = await wall_frame.post(
        address.replace("/wall/view/event?", "/wall/view/event/send?"),
        to=str(wall_frame.s.member("Erin").id),
    )
    assert "Sent to Erin" in words(sent.text)
    assert "Back to Tuesday, November 17" in words(sent.text)
    page = (await wall_frame.get("/wall/calendar?day=2026-11-17")).text
    buttons = re.findall(r'hx-get="(/wall/view/event\?[^"]+)"', page)
    assert len(buttons) == 2 and all("back=" in b for b in buttons)  # the planner, the phone's list
    nonsense = await wall_frame.get(
        re.sub("back=.*", "back=/wall/calendar?day=2026-13-45", address)
    )
    assert "Back to the wall" in nonsense.text


# ----- MV3: on a phone ---------------------------------------------------------------------


async def test_on_a_phone_the_move_is_the_signed_in_persons(
    house: Scenario, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    client, phone = await on_a_phone(house, "Husband")
    try:
        address = await card_of(phone, "Pick up the cake")
        picker = (await phone.get(moving(address))).text
        moved = await phone.post(moving(address), **vals(picker, "The family calendar"))
    finally:
        await client.__aexit__(None, None, None)
    assert "Moved to the family calendar." in words(moved.text)
    (staged,) = moves_staged(house)
    assert staged["by"] == house.member("Husband").id and not staged["from_wall"]


async def test_a_private_event_moves_only_from_its_owners_phone(
    house: Scenario, fake_gcal: FakeGcal
) -> None:
    erin = house.member("Erin")
    house.app.store.save_preferences(
        erin, erin.id, CalendarPreferences, calendar_details="me", wall_details=False
    )
    fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Therapy")
    await house.run_periodic("calendar.busy")
    shown: dict[str, str] = {}
    for name in ("Erin", "Husband"):
        client, phone = await on_a_phone(house, name)
        try:
            page = (await phone.get("/wall")).text
            found = re.search(r'hx-get="(/wall/view/event\?[^"]+)"', page)
            assert found
            card = await phone.get(found[1].replace("&amp;", "&"))
            shown[name] = words(card.text).replace("&#39;", "'")
        finally:
            await client.__aexit__(None, None, None)
    assert "Move to another calendar" in shown["Erin"]
    assert "Move to another calendar" not in shown["Husband"]
    assert "This one's private. It can be moved from Erin's phone." in shown["Husband"]


async def test_a_persons_day_opens_the_card_and_back_goes_to_their_day(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    erin = wall_frame.s.member("Erin").id
    fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    await wall_frame.s.run_periodic("calendar.busy")
    day = (await wall_frame.get(f"/wall/view/person/{erin}")).text
    found = re.search(r'class="page-ev[^"]*" hx-get="(/wall/view/event\?[^"]+)"', day)
    assert found
    address = found[1].replace("&amp;", "&")
    assert f"back=/wall/view/person/{erin}" in address
    nobody = await wall_frame.get(address.replace(f"/person/{erin}", "/person/999"))
    assert "Back to the wall" in nobody.text  # not a page that's there
    card = await wall_frame.get(address)
    assert "Back to Erin&#39;s day" in card.text
    assert f'hx-get="/wall/view/person/{erin}"' in card.text
    picker = (await wall_frame.get(moving(address))).text
    assert "back=/wall/view/person/" in picker  # its buttons keep the way back
    moved = await wall_frame.post(moving(address), **vals(picker, "The family calendar"))
    assert "Back to Erin&#39;s day" in moved.text


# ----- MV4: the owner's note -------------------------------------------------------------


async def test_a_whole_move_from_the_frame_and_the_note_after_two_minutes(
    wall_frame: Frame, fake_gcal: FakeGcal
) -> None:
    s = wall_frame.s
    s.app.store.save_preferences(s.member("Husband"), s.member("Husband").id,
                                 CalendarPreferences, wall_details=True)  # fmt: skip
    cake = fake_gcal.add_event(HUSBAND, local(16, 30), local(17), summary="Pick up the cake")
    address = await card_of(wall_frame, "Pick up the cake")
    picker = (await wall_frame.get(moving(address))).text
    moved = await wall_frame.post(moving(address), **vals(picker, "The family calendar"))
    assert "Moved to the family calendar." in words(moved.text)
    assert fake_gcal.find(ERIN, cake) is not None  # on the family calendar, in Erin's account
    today = (await wall_frame.get("/wall/part/today")).text
    assert 'data-row="family"' in today and "Pick up the cake" in today
    assert await s.advance(minutes=1) == []  # Undo's still there: no note yet
    clock.advance(timedelta(minutes=1, seconds=1))
    await s.run_jobs()
    (note,) = s.app.db.query("SELECT member_id, priority, text FROM outbox WHERE kind = 'calendar'")
    assert note["member_id"] == s.member("Husband").id and note["priority"] == "low"
    assert note["text"] == (
        "Pick up the cake moved from your calendar to the family calendar, from the wall."
    )


# ----- IN6b: a calendar at another service --------------------------------------------------


@pytest.fixture
def works(house: Scenario) -> Work:
    """Erin's work calendar, at another service, which Themi can write to."""
    service = Work()
    service.can = Can(write=True)
    house.app.services.get(keys.calendar_hub).register(service)
    erin = house.member("Erin")
    house.app.store.add_linked_account(
        erin, erin.id, "work", "erin@work.example", Secret("password"), uses=("calendar",)
    )
    return service


async def test_an_event_goes_to_another_service_from_the_wall(
    wall_frame: Frame, works: Work, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(16, 30), local(17), summary="Pick up the cake")
    address = await card_of(wall_frame, "Pick up the cake")
    picker = (await wall_frame.get(moving(address))).text
    assert "Erin&#39;s Work calendar" in words(picker)
    card = await wall_frame.post(moving(address), **vals(picker, "Erin&#39;s Work calendar"))
    assert "Moved to Erin&#39;s Work calendar." in words(card.text)
    assert [e.title for e in works.events.values()] == ["Pick up the cake"]


async def test_one_with_guests_says_why_it_cant_go_there(
    wall_frame: Frame, works: Work, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(
        ERIN, local(16, 30), local(17), summary="Game night",
        attendees=[{"email": ERIN, "self": True}, {"email": "ana@friends.example"}],
    )  # fmt: skip
    address = await card_of(wall_frame, "Game night")
    picker = (await wall_frame.get(moving(address))).text
    assert "Not for one with guests" in words(picker)
    card = await wall_frame.post(moving(address), **vals(picker, "Erin&#39;s Work calendar"))
    assert "It has guests" in words(card.text) and not works.events
    assert len(fake_gcal.live(ERIN, "primary")) == 1


async def test_a_repeating_one_offers_only_this_date(
    wall_frame: Frame, works: Work, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(
        ERIN, local(16, 30), local(17), summary="Swim", recurrence=["RRULE:FREQ=WEEKLY"]
    )
    address = await card_of(wall_frame, "Swim")
    account = wall_frame.s.app.db.scalar("SELECT id FROM linked_accounts WHERE provider = 'work'")
    which = words((await wall_frame.get(moving(address, f"{account}:primary"))).text)
    assert "Just this one" in which and "every one after" not in which


async def test_all_of_a_repeating_one_goes_where_a_service_keeps_series(  # IN9d
    wall_frame: Frame, works: Work, fake_gcal: FakeGcal, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole: dict[str, Series] = {}

    async def series(_: str, event_id: str) -> Series:
        return whole[event_id.partition("#")[0]]

    async def add_series(_: str, key: str, said: Series) -> str:
        whole[key] = replace(said, id=key)
        return key

    monkeypatch.setattr(works, "series", series, raising=False)
    monkeypatch.setattr(works, "add_series", add_series, raising=False)
    monkeypatch.setattr(works, "date_id", lambda key, day: f"{key}#{day}", raising=False)
    works.can = Can(write=True, series=True)
    fake_gcal.add_series(ERIN, local(16, 30), local(17), "RRULE:FREQ=WEEKLY", summary="Swim")
    address = await card_of(wall_frame, "Swim")
    account = wall_frame.s.app.db.scalar("SELECT id FROM linked_accounts WHERE provider = 'work'")
    which = (await wall_frame.get(moving(address, f"{account}:primary"))).text
    assert "All of them Earlier ones move too" in words(which)
    assert "every one after" not in words(which)
    card = await wall_frame.post(moving(address), **vals(which, "All of them"))
    assert "Moved to Erin&#39;s Work calendar, all of them." in words(card.text)
    (moved,) = whole.values()
    assert (moved.first.title, moved.rule) == ("Swim", "FREQ=WEEKLY")
    assert not fake_gcal.live(ERIN)
