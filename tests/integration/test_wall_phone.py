"""WL12 (Michael, 2026-12-03): the wall on a phone, Today, Lists and People. The server draws
the tab the address asks for (`?tab=`), and on People whose page (`?who=`); the tab bar's
links work without the script. The same household screen as the frame, with the same rules:
a private event is "Busy" in Today's list too, and nothing private, no email, no scores."""

from __future__ import annotations

import re

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.web import sign_in, web_client
from tests.integration.test_wall_alerts import at, leaving, local, share
from tests.integration.test_wall_screen import frame, wall, words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_triage import ERIN

__all__ = ["leaving", "wall"]  # the fixtures


def html_tag(page: str) -> str:
    found = re.search(r"<html[^>]*>", page)
    assert found is not None
    return found.group(0)


def current_tab(page: str) -> str:
    found = re.search(
        r'<a class="wall-tab" href="[^"]*" data-tab="(\w+)" aria-current="page"', page
    )
    assert found is not None
    return found.group(1)


def view_loads(page: str) -> str:
    found = re.search(r'<div id="wall-view"([^>]*)>', page)
    assert found is not None
    opens = re.search(r'hx-get="([^"]+)"', found.group(1))
    return opens.group(1) if opens else ""


async def test_each_tab_is_drawn_from_the_address(wall: Scenario) -> None:
    async with web_client(wall) as phone:
        await sign_in(wall, phone, "Erin")
        for tab in ("today", "lists", "people"):
            page = (await phone.get(f"/wall?tab={tab}")).text
            assert f'data-tab="{tab}"' in html_tag(page)
            assert current_tab(page) == tab
        page = (await phone.get("/wall?tab=somewhere")).text
        assert 'data-tab="today"' in html_tag(page) and current_tab(page) == "today"
        page = (await phone.get("/wall")).text
        assert current_tab(page) == "today" and view_loads(page) == ""


async def test_people_opens_whose_page_the_address_says(wall: Scenario) -> None:
    erin, husband = wall.member("Erin"), wall.member("Husband")
    async with web_client(wall) as phone:
        await sign_in(wall, phone, "Erin")
        mine = (await phone.get("/wall?tab=people")).text
        assert view_loads(mine) == f"/wall/view/person/{erin.id}"  # their own, by default
        assert re.search(rf'class="wall-who-pick tone-\w+ on" href="[^"]*who={erin.id}"', mine)
        his = (await phone.get(f"/wall?tab=people&who={husband.id}")).text
        assert view_loads(his) == f"/wall/view/person/{husband.id}"
        assert f'href="/wall?tab=people&amp;who={husband.id}" data-tab="people"' in his
        ours = (await phone.get("/wall?tab=people&who=together")).text
        assert view_loads(ours) == "/wall/view/together"
        nobody = (await phone.get("/wall?tab=people&who=999")).text
        assert view_loads(nobody) == f"/wall/view/person/{erin.id}"
        # the switcher, in the columns' order, each to its own page
        names = re.findall(r'<a class="wall-who-pick[^"]*"[^>]*>([^<]+)</a>', mine)
        assert sorted(names) == ["Erin", "Husband", "Together"]


async def test_a_frame_on_people_opens_the_first_column(wall: Scenario) -> None:
    async with web_client(wall) as tv:
        await frame(wall, tv)
        page = (await tv.get("/wall?tab=people")).text
    first = re.search(r'data-opens="([^"]+)"', page)
    assert first is not None and view_loads(page) == first.group(1)


async def test_todays_list_has_everyones_events_and_keeps_private_ones_busy(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    fake_gcal.add_event(ERIN, local(12), local(13), summary="Therapy", location="")
    fake_gcal.add_event(ERIN, local(17), local(18), summary="Gym", location="")
    await at(leaving, 14, 0)
    async with web_client(leaving) as phone:
        await sign_in(leaving, phone, "Erin")
        page = (await phone.get("/wall?tab=today")).text
    agenda = page[page.index('<ol class="wall-agenda">') : page.index("</ol>")]
    assert "Therapy" not in page and "Gym" not in page  # Erin keeps her details private
    items = re.findall(r'<li class="(agenda-item[^"]*|agenda-now)"', agenda)
    assert items == [
        "agenda-item tone-p0 past",
        "agenda-now",
        "agenda-item tone-p0",
    ]  # Erin's colour
    assert words(agenda) == "noon\u20131 pm Busy Erin now 5\u20136 pm Busy Erin"


async def test_todays_list_shows_shared_titles_in_order(
    leaving: Scenario, fake_gcal: FakeGcal
) -> None:
    share(leaving)
    fake_gcal.add_event(ERIN, local(17), local(18), summary="Gym", location="")
    fake_gcal.add_event(ERIN, local(9), local(10), summary="Standup", location="")
    await at(leaving, 19, 30)
    async with web_client(leaving) as phone:
        await sign_in(leaving, phone, "Erin")
        page = (await phone.get("/wall?tab=today")).text
    agenda = words(page[page.index('<ol class="wall-agenda">') : page.index("</ol>")])
    assert agenda == "9\u201310 am Standup Erin 5\u20136 pm Gym Erin now"


async def test_no_tab_shows_anything_private(wall: Scenario) -> None:
    async with web_client(wall) as phone:
        await sign_in(wall, phone, "Erin")
        for tab in ("today", "lists", "people"):
            page = (await phone.get(f"/wall?tab={tab}")).text
            assert "@" not in words(page).replace("@media", "")
            for word in ("energy", "score", "points", "late"):
                assert word not in words(page).lower().split()
