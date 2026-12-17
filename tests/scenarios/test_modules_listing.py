"""MP12: a module's page as a listing: what it's like, what's good to know and more like it,
with every form and anchor still there; and the one bar for changes waiting."""

from __future__ import annotations

import html
import re

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_modules_page_helps import admin
from themi.config import available_modules, parse_config


def words(page: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


async def test_a_sample_chat_is_shown_as_an_example(scenario: Scenario) -> None:
    async with admin(scenario) as (site, _):
        page = (await site.get("/modules/leftovers")).text
        without = (await site.get("/modules/gmail")).text
    part = page.split('id="like"', 1)[1].split("</section>", 1)[0]
    sample = available_modules()["leftovers"].sample
    assert part.count('class="bubble') == len(sample)
    assert part.count('class="bubble me"') == sum(s.me for s in sample)
    said = words(part)
    assert "You: there's half a lasagna in the fridge" in said  # who says it, read aloud too
    assert "An example, not a real chat." in said
    assert "What it's like" not in html.unescape(without) and 'class="bubble' not in without


async def test_good_to_know_and_more_in_its_group(scenario: Scenario) -> None:
    async with admin(scenario) as (site, _):
        page = (await site.get("/modules/parcels")).text
    facts = words(page.split("Good to know</h2>", 1)[1].split("</section>", 1)[0])
    assert "Cost Free" in facts and "Builds on Email triage" in facts and "To set up" in facts
    more = page.split("More in Email</h2>", 1)[1].split("</nav>", 1)[0]
    assert 'href="/modules/gmail"' in more and 'href="/modules/parcels"' not in more


async def test_the_settings_come_after_the_steps_only_when_its_off(scenario: Scenario) -> None:
    async with admin(scenario) as (site, _):
        on = (await site.get("/modules/web_search")).text
        scenario.app.services.instance_config = parse_config({"template": "empty"})
        off = (await site.get("/modules/web_search")).text
    assert "To get it going" in off and "To get it going" not in on
    assert off.index("How to set it up") < off.index('id="server"')
    assert on.index('id="server"') < on.index("How to set it up")


@pytest.mark.parametrize(
    ("name", "anchors"),
    [
        ("travel", ("server", "household", "yours", "roles", "works-with")),
        ("spotify", ("server", "accounts", "works-with")),
        ("leftovers", ("household", "works-with")),
        ("talks", ("pages", "works-with")),
    ],
)
async def test_the_old_anchors_are_there(
    scenario: Scenario, name: str, anchors: tuple[str, ...]
) -> None:
    async with admin(scenario) as (site, _):
        page = (await site.get(f"/modules/{name}")).text
    for anchor in anchors:
        assert page.count(f'id="{anchor}"') == 1, anchor


async def test_the_bar_names_what_waits_and_undo_takes_back_the_last(scenario: Scenario) -> None:
    async with admin(scenario) as (site, csrf):
        for name in ("journal", "item_emoji", "habits", "reactions"):
            await site.post(f"/modules/{name}/switch", data={"csrf": csrf, "to": "off",
                                                             "confirmed": "1"})  # fmt: skip
        page = (await site.get("/modules/journal")).text
        bar = words(page.split('class="pending-foot"', 1)[1])
        assert "4 changes wait for a restart. Journal, Emoji for tasks and 2 more" in bar
        here = {"csrf": csrf, "back": "/modules/journal"}
        back = await site.post("/modules/undo-last", data=here)
        assert back.headers["location"] == "/modules/journal"
        after = words((await site.get("/modules")).text.split('class="pending-foot"', 1)[1])
        assert "3 changes wait for a restart. Journal, Emoji for tasks and Habits" in after
        away = await site.post("/modules/undo-last", data={"csrf": csrf, "back": "//example.com"})
    assert away.headers["location"] == "/modules"


async def test_one_bar_on_a_page_never_two(scenario: Scenario) -> None:
    async with admin(scenario) as (site, csrf):
        bars = ('class="pending-bar"', 'class="pending-foot"')
        none = (await site.get("/modules")).text
        assert not any(bar in none for bar in bars)
        await site.post(
            "/modules/journal/switch", data={"csrf": csrf, "to": "off", "confirmed": "1"}
        )
        for path, at_the_bottom in (
            ("/modules", True), ("/modules/browse", True), ("/modules/group/cooking", True),
            ("/modules/cooking", True), ("/settings", False), ("/", False),
        ):  # fmt: skip
            page = (await site.get(path)).text
            assert [page.count(bar) for bar in bars] == [not at_the_bottom, at_the_bottom], path
        restart = (await site.get("/modules/restart")).text
    assert 'class="pending-foot"' not in restart  # that page is the bar's own
