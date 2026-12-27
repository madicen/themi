"""CH7: a household can be set up and used with no Telegram: an invite's link signs someone in
on the website, and the Family page says where each person talks with Themi."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest

from tests.fakes.telegram_api import FakeTelegram
from tests.fixtures.family import SeededFamily
from tests.fixtures.surfaces import signed_in, the_wall, website, with_surfaces, words
from tests.fixtures.web import web_client
from tests.scenarios.harness import Scenario
from themi import clock
from themi.modules.report import StartReport
from themi.web.site import finish_setting_up


async def invited(s: Scenario, name: str = "Grandma") -> tuple[str, str]:
    """The page an admin gets for a new person, and the link on it."""
    async with signed_in(s, "Erin") as (site, csrf):
        form = {"csrf": csrf, "name": name, "role": "member"}
        page = (await site.post("/family/members", data=form)).text
    link = re.search(r'id="invite-link">http://themi\.test(/join/[A-Z0-9-]+)<', page)
    assert link is not None
    return page, link[1]


@pytest.fixture
def s(family: SeededFamily, fake_telegram: FakeTelegram) -> Scenario:
    clock.freeze(clock.now())
    return with_surfaces(family, fake_telegram, "web_chat", "wall")


async def test_an_invites_link_signs_them_in_once(s: Scenario) -> None:
    page, link = await invited(s)
    assert "Telegram" not in words(page) and "/start" not in page
    async with web_client(s) as phone:
        for _ in range(2):  # a preview fetching it uses nothing up
            assert "Continue" in (await phone.get(link)).text
        came_in = await phone.post(link)
        assert came_in.status_code == 303 and came_in.headers["location"] == "/chat"
        assert (await phone.get("/chat")).status_code == 200
    grandma = s.app.store.member_by_name("Grandma")
    assert grandma is not None and grandma.reachable and not grandma.is_admin
    async with web_client(s) as other:
        assert (await other.get(link)).status_code == 410
        again = await other.post(link)
        assert again.status_code == 410 and "set-cookie" not in again.headers


async def test_an_old_or_made_up_link_doesnt(s: Scenario) -> None:
    _, link = await invited(s)
    clock.advance(timedelta(hours=25))
    async with web_client(s) as phone:
        for path in (link, "/join/AAAA-BBBB"):
            assert (await phone.get(path)).status_code == 410
            assert (await phone.post(path)).status_code == 410


async def test_a_new_code_stops_the_old_link(s: Scenario) -> None:
    _, link = await invited(s)
    grandma = s.app.store.member_by_name("Grandma")
    assert grandma is not None
    async with signed_in(s, "Erin") as (site, csrf):
        await site.post(f"/family/members/{grandma.id}/invite", data={"csrf": csrf})
    async with web_client(s) as phone:
        assert (await phone.post(link)).status_code == 410


async def test_the_family_page_says_where_each_person_is(s: Scenario) -> None:
    website(s).join(s.member("Erin"))
    the_wall(s).join(s.member("Erin"))
    async with signed_in(s, "Erin") as (site, _):
        page = (await site.get("/family")).text
    cards = {
        name: words(page.partition(f"<h3>{name}</h3>")[2].partition("</article>")[0])
        for name in ("Erin", "Husband")
    }
    titles = {type(m).name: type(m).title for m in s.app.modules}
    assert titles["web_chat"] in cards["Erin"] and titles["wall"] in cards["Erin"]
    # paired with a Telegram this Themi doesn't have now: they can be invited again
    assert "Not on any chat yet" in cards["Husband"] and "New invite code" in cards["Husband"]


def test_any_one_surface_is_enough_to_finish_setting_up() -> None:
    def steps(*chats: str) -> str:
        return " ".join(what for what, _ in finish_setting_up(StartReport(), chats))

    assert "way to chat" in steps()
    for alone in ("telegram", "web_chat", "wall", "slack"):
        assert "way to chat" not in steps(alone)
