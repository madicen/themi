"""F87 (Michael): each person's pronouns, adult and child, and Themi's words using them."""

from __future__ import annotations

import re
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import httpx
import pytest

from tests.fixtures.family import adults, guardian_boxes
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_little import chore, cues_now
from themi import clock
from themi.accounts import Child, InvalidValue, PermissionDenied
from themi.storage import migrations
from themi.storage.db import Database
from themi_home import keys

PACIFIC = ZoneInfo("America/Los_Angeles")
HER = re.compile(r"\b(?:she|her|hers|herself)\b", re.I)


def a_child(scenario: Scenario, pronouns: str = "they") -> Child:
    erin = scenario.member("Erin")
    return scenario.app.store.create_child(
        erin, "Sam", date(2024, 1, 5), pronouns=pronouns, guardians=adults(scenario.app.store)
    )


async def system_for(scenario: Scenario, name: str) -> str:
    scenario.primary.queue_text("Morning!")
    await scenario.say(name, "hi")
    return scenario.primary.requests[-1].system


async def test_nobody_is_guessed_and_the_prompt_lists_everyone(scenario: Scenario) -> None:
    assert scenario.member("Erin").pronouns == "they"  # until they say
    a_child(scenario, "he")
    erin = scenario.member("Erin")
    scenario.app.store.update_settings(erin, erin.id, pronouns="she")
    system = await system_for(scenario, "Husband")
    assert "Erin: she/her" in system and "Husband: they/them" in system
    assert "Sam: he/him" in system  # their child


async def test_each_grown_up_sets_their_own_on_my_settings(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    assert 'name="pronouns"' in (await site.get("/settings")).text
    await site.post("/settings", data={"csrf": csrf, "pronouns": "she", "phrasing": "plain"})
    assert scenario.member("Erin").pronouns == "she"
    assert scenario.member("Husband").pronouns == "they"
    await site.post("/settings", data={"csrf": csrf, "phrasing": "plain"})
    assert scenario.member("Erin").pronouns == "she"  # a form without it changes nothing


async def test_a_guardian_sets_a_childs_on_the_children_page(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    csrf = await sign_in(scenario, site, "Erin")
    await site.post(
        "/family/children",
        data={
            "csrf": csrf,
            "name": "Sam",
            "birth_date": "2024-01-05",
            "pronouns": "he",
            **guardian_boxes(scenario.app.store),
        },
    )
    (sam,) = scenario.app.store.list_children()
    assert sam.pronouns == "he"
    assert "Type his name to confirm" in (await site.get("/children")).text
    url = f"/family/children/{sam.id}/pronouns"
    await site.post(url, data={"csrf": csrf, "pronouns": "she"})
    page = (await site.get("/children")).text
    assert scenario.app.store.get_child(sam.id).pronouns == "she"
    assert "Type her name to confirm" in page


async def test_only_a_guardian_changes_a_childs(scenario: Scenario) -> None:
    store, sam = scenario.app.store, a_child(scenario)
    husband = scenario.member("Husband")
    store.db.execute("DELETE FROM member_guardians WHERE adult_id = ?", (husband.id,))
    with pytest.raises(PermissionDenied):
        store.set_child_pronouns(husband, sam.id, "he")
    with pytest.raises(InvalidValue):
        store.set_child_pronouns(scenario.member("Erin"), sam.id, "it")


async def test_in_chat_for_themselves_and_their_child_but_nobody_else(scenario: Scenario) -> None:
    a_child(scenario)
    scenario.primary.queue_tool_call("set_pronouns", {"who": "", "pronouns": "he"})
    await scenario.say("Husband", "I use he/him")
    assert scenario.inbox("Husband")[-1] == "Done. You're he/him."
    scenario.primary.queue_tool_call("set_pronouns", {"who": "Sam", "pronouns": "she"})
    await scenario.say("Husband", "Sam is she/her")
    assert scenario.inbox("Husband")[-1] == "Done. Sam is she/her."
    assert scenario.app.store.list_children()[0].pronouns == "she"
    scenario.primary.queue_tool_call("set_pronouns", {"who": "Erin", "pronouns": "he"})
    scenario.primary.queue_text("Erin can set that herself.")
    await scenario.say("Husband", "Erin is he/him")
    assert scenario.member("Erin").pronouns == "they"


# ----- a son in the house ------------------------------------------------------------------


@pytest.fixture
def at_two() -> None:
    clock.freeze(datetime(2026, 2, 3, 15, 15, tzinfo=PACIFIC))  # Sam is two


def a_little_one(scenario: Scenario, pronouns: str) -> Child:
    child = a_child(scenario, pronouns)
    scenario.app.services.get(keys.children).turn_on(scenario.member("Erin"), child.id, "little")
    return child


@pytest.mark.parametrize(("pronouns", "said"), [("he", "He"), ("they", "They")])
async def test_a_cue_is_in_the_childs_pronouns(
    scenario: Scenario, at_two: None, pronouns: str, said: str
) -> None:
    a_little_one(scenario, pronouns)
    await chore(scenario, "Fold the laundry", at=time(16))
    assert await cues_now(scenario) == [f"Fold the laundry at 4. {said} could match the socks."]


async def test_the_pages_speak_of_him_and_a_save_keeps_the_line(
    scenario: Scenario, site: httpx.AsyncClient, at_two: None
) -> None:
    sam = a_little_one(scenario, "he")
    library = scenario.app.services.get(keys.help_library)
    csrf = await sign_in(scenario, site, "Erin")
    page = (await site.get("/children/help")).text
    assert "Ways he can help" in page and "He could match the socks." in page
    assert not HER.search(page)
    assert "Ways he can help" in (await site.get("/children")).text
    module = (await site.get("/modules/children_little")).text
    assert "bring him into the family" in module and "Bring-him-in cues" in module
    assert not HER.search(module)
    entry = next(e for e in library.entries() if e.line == "She could match the socks.")
    await site.post(
        "/children/help",
        data={"csrf": csrf, "action": "change", "id": entry.id, "pattern": entry.pattern,
              "from": "2", "to": "4", "line": "He could match the socks."},
    )  # fmt: skip
    kept = next(e for e in library.entries() if e.id == entry.id)
    assert kept.line == entry.line  # only the page's pronouns differed: the next child's own
    scenario.app.store.set_child_pronouns(scenario.member("Erin"), sam.id, "she")
    assert "She could match the socks." in (await site.get("/children/help")).text


async def test_a_pages_fixed_words_follow_a_change_of_pronouns(
    scenario: Scenario, site: httpx.AsyncClient, at_two: None
) -> None:
    """AR5a: Jinja works a filter on fixed words out once, as it compiles the page, so the
    heading kept the first pronouns until Themi started again."""
    sam = a_little_one(scenario, "he")
    await sign_in(scenario, site, "Erin")
    assert "Ways he can help" in (await site.get("/children/help")).text
    scenario.app.store.set_child_pronouns(scenario.member("Erin"), sam.id, "she")
    assert "Ways she can help" in (await site.get("/children/help")).text


def test_the_children_already_here_stay_she_and_the_grown_ups_are_they() -> None:
    db = Database(":memory:")
    every = migrations.discover()
    migrations.apply(db, [m for m in every if m.version < 218])
    for name, kind in (("Erin", "adult"), ("Alex", "child")):
        db.execute(
            "INSERT INTO members (name, role, kind, tracking, created_at, updated_at) "
            "VALUES (?, 'member', ?, '{}', '2026-12-01', '2026-12-01')",
            (name, kind),
        )
    migrations.apply(db, every)
    rows = db.query("SELECT name, pronouns FROM members ORDER BY id")
    assert [(r["name"], r["pronouns"]) for r in rows] == [("Erin", "they"), ("Alex", "she")]


@pytest.mark.parametrize(
    "said", ["You can go by she", "Call yourself he", "you're a she, by the way"]
)
async def test_words_about_themi_dont_change_their_own(scenario: Scenario, said: str) -> None:
    """EV9: "You can go by she" set Erin's own pronouns; it was about Themi."""
    scenario.primary.queue_tool_call("set_pronouns", {"who": "", "pronouns": "she"})
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", said)
    assert scenario.member("Erin").pronouns == "they"
    assert "set_themi_pronouns" in str(scenario.primary.last_request.messages[-1])


async def test_my_own_with_you_in_it_still_sets_mine(scenario: Scenario) -> None:
    scenario.primary.queue_tool_call("set_pronouns", {"who": "", "pronouns": "she"})
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "Can you use she for me?")
    assert scenario.member("Erin").pronouns == "she"
