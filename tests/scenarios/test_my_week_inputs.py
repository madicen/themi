"""EM9: My week says what it learned from, in words, for every input that's on; a switch
turned on says once what it reads. The clock starts on Wednesday 21 October 2026, 9 am."""

from __future__ import annotations

import re

import httpx

from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_things_done import board
from themi.accounts import SYSTEM
from themi.energy.week import LearnedFrom


async def test_things_done_are_in_what_it_learned_from(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    erin = scenario.member("Erin")
    task = await board(scenario).create(erin, "Clean the bathroom", "physical", 3)
    await board(scenario).complete(task.id, erin)
    await sign_in(scenario, site, "Erin")
    page = (await site.get("/week")).text
    assert "Based on 1 thing you got done." in page


def test_the_words() -> None:
    learned = LearnedFrom(14, 3, 20, done=5, journal=2, devices=1)
    assert learned.parts == [
        "14 replies", "5 things you got done", "3 things you mentioned about your energy",
        "2 days from your journal", "1 chore the house noticed", "how 20 of its messages landed",
    ]  # fmt: skip
    assert LearnedFrom(0, 0, 0).nothing and not LearnedFrom(0, 0, 0, done=1).nothing


async def test_turning_a_switch_on_says_what_it_reads(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.update_settings(SYSTEM, erin.id, tracking={"journal_read": False})
    scenario.primary.queue_text("ok")
    await scenario.say("Erin", "/tracking")
    await scenario.tap("Erin", "Start journal read")
    text = scenario.edits("Erin")[-1]["text"]
    assert "Now noticing one word about your day, from your own journal entry" in text
    assert not re.search(r"\d", text.split("Now noticing")[1])


async def test_the_settings_page_says_it_too(scenario: Scenario, site: httpx.AsyncClient) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.update_settings(SYSTEM, erin.id, tracking={"rest_hints": False})
    csrf = await sign_in(scenario, site, "Erin")
    form = {"csrf": csrf, "quiet_start": "22:00", "quiet_end": "07:00", "daily_limit": "3",
            "pda_strength": "1", "track_rest_hints": "on"}  # fmt: skip
    response = await site.post("/settings", data=form, follow_redirects=True)
    assert "Now noticing: the time of your first and last message each day" in response.text
