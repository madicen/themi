"""KG1-KG4: her milestones and firsts, one private record for the parents and the
pediatrician. Never a score, never a comparison."""

from __future__ import annotations

import io
import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pypdf
import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fixtures.web import sign_in, web_client
from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, result
from tests.scenarios.test_baby_wall import golden
from tests.scenarios.test_day_summary import linked
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi.accounts import Role
from themi.core import keys
from themi_home.baby import BabySettings
from themi_home.milestones import Milestones, MilestonesSettings
from themi_home.milestones_checklists import checklists
from themi_home.milestones_visit import BeforeVisit, ChecklistPage, Row

PACIFIC = ZoneInfo("America/Los_Angeles")

__all__ = ["linked"]


@pytest.fixture
def afternoon() -> None:
    clock.freeze(datetime(2026, 12, 13, 15, 30, tzinfo=PACIFIC))


def milestones(scenario: Scenario) -> Milestones:
    found = scenario.app.services.maybe(keys.milestones)
    assert found is not None
    return found


async def noted(
    scenario: Scenario,
    who: str,
    words: str,
    when: str = "",
    *,
    router: str | None = None,
    **more: Any,
) -> str:
    """`router`: what the router answers, when the words alone don't match."""
    if router is not None:
        scenario.primary.queue_structured({"item": router})
    call = {"child": "", "action": "keep", "words": words, "when": when, **more}
    scenario.primary.queue_tool_call("note_milestone", call)
    scenario.primary.queue_text("Kept.")
    await scenario.say(who, words)
    return result(scenario)


async def test_a_first_is_kept_in_their_words(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    said = await noted(scenario, "Husband", "First time she grabbed Dad's glasses", router="none")
    assert said == (
        "Kept for Allie, today: \"First time she grabbed Dad's glasses\". It's kept as a first."
    )
    (entry,) = milestones(scenario).entries(scenario.member("Erin"), allie.id)
    assert entry.kind == "first" and entry.words == "First time she grabbed Dad's glasses"
    assert entry.by_name == "Husband" and entry.seen_on == date(2026, 12, 13)
    raw = scenario.app.store.db.one("SELECT * FROM milestones")
    assert raw is not None and b"glasses" not in bytes(raw["details"])


async def test_read_back_by_month(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    await noted(scenario, "Erin", "She laughed at the dog for the first time", "Oct 20")
    await noted(scenario, "Erin", "She rolled over at Grandma's, onto the rug", "yesterday")
    await noted(scenario, "Husband", "Found her toes", "", router="none")
    scenario.primary.queue_tool_call(
        "child_milestones", {"child": "", "action": "story", "about": ""}
    )
    scenario.primary.queue_text("Here they are.")
    await scenario.say("Erin", "what were her firsts?")
    assert result(scenario) == (
        'December 2026: "Found her toes" (Dec 13); "She rolled over at Grandma\'s, onto the '
        'rug" (Dec 12)\n'
        'October 2026: "She laughed at the dog for the first time" (Oct 20)'
    )  # November had nothing kept: it isn't there
    scenario.primary.queue_tool_call(
        "child_milestones", {"child": "", "action": "find", "about": "laugh"}
    )
    scenario.primary.queue_text("October 20.")
    await scenario.say("Husband", "when did she first laugh?")
    assert result(scenario) == 'Oct 20: "She laughed at the dog for the first time" (Erin).'


async def test_only_her_guardians_see_it(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    await noted(scenario, "Erin", "She rolled over!")
    grandma = scenario.app.store.create_member(scenario.member("Erin"), "Grandma", Role.MEMBER)
    with pytest.raises(PermissionError):
        milestones(scenario).entries(grandma, allie.id)
    assert milestones(scenario).kept_for(grandma) == []


# ----- KG2: the checklists ----------------------------------------------------------------

FORBIDDEN = re.compile(
    r"behind|on track|should|most babies|other (?:children|babies)|percentile|late\b|delay"
    r"|ahead|early\b|normal|worr",
    re.IGNORECASE,
)


async def test_a_match_and_just_a_first(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    said = await noted(scenario, "Erin", "She rolled over at Grandma's, onto the rug")
    assert said == (
        'Kept for Allie, today: "She rolled over at Grandma\'s, onto the rug". That\'s "Rolls '
        'from tummy to back" on the CDC\'s 6 months checklist. Say "just a first" to keep it '
        "as a first only."
    )
    assert not any(r.op == "structured" for r in scenario.primary.requests)  # no model
    scenario.primary.queue_tool_call(
        "note_milestone", {"child": "", "action": "just_first", "words": "", "when": ""}
    )
    scenario.primary.queue_text("Done.")
    await scenario.say("Erin", "just a first")
    assert (
        result(scenario) == '"She rolled over at Grandma\'s, onto the rug" is kept as a first only.'
    )
    (entry,) = milestones(scenario).entries(scenario.member("Erin"), allie.id)
    assert entry.kind == "first" and entry.item is None


async def test_the_router_gets_only_the_sentence_and_her_age(
    scenario: Scenario, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    await noted(scenario, "Erin", "First time she grabbed Dad's glasses", router="none")
    said = await noted(scenario, "Erin", "She said mama!", router="12m.language.2")
    assert "Calls a parent" in said
    asked = [r for r in scenario.primary.requests if r.op == "structured"][-1]
    assert asked.prompt.endswith("Her age: 3 months.")
    assert "She said mama!" in asked.prompt
    assert "glasses" not in asked.prompt and "glasses" not in (asked.system or "")
    assert "Allie" not in (asked.system or "") and "Alex" not in asked.prompt


async def test_a_lost_skill_gets_the_line_once(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    scenario.app.store.save_household(
        scenario.member("Erin"), BabySettings, contacts=("Bayside Pediatrics (555) 010-7700",)
    )
    await noted(scenario, "Erin", "She rolled over!", "Dec 1")
    first = await noted(scenario, "Erin", "She stopped rolling over", action="stopped")
    assert first == (
        'Kept for Allie: "She stopped rolling over". When a child stops doing something she '
        "did before, it's worth a call to her pediatrician soon, without waiting for the next "
        "visit. Bayside Pediatrics (555) 010-7700."
    )
    again = await noted(scenario, "Husband", "she stopped rolling over", action="stopped")
    assert again == 'Kept for Allie: "she stopped rolling over".'


async def test_no_forbidden_words_in_any_reply(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    said = [
        await noted(scenario, "Erin", "She rolled over!"),
        await noted(scenario, "Erin", "Allie sat up on her own"),
        await noted(scenario, "Erin", "She blew raspberries at me", router="6m.language.2"),
        await noted(scenario, "Erin", "Smiled at the cat", router="none"),
    ]
    for text in said:
        assert not FORBIDDEN.search(text), text


# ----- KG3: before the visit ---------------------------------------------------------------


def visit_at(month: int, day: int, year: int = 2026) -> datetime:
    return datetime(year, month, day, 10, tzinfo=PACIFIC)


async def a_visit(scenario: Scenario, gcal: FakeGcal, when: datetime) -> None:
    end = when.replace(hour=11)
    gcal.add_event(ERIN, when.isoformat(), end.isoformat(), summary="Allie well-baby visit")
    await scenario.run_periodic("calendar.busy")


async def asks(scenario: Scenario) -> list[str]:
    """Run the weekly asks' job; what it sent either parent."""
    before = {n: len(scenario.inbox(n)) for n in ("Erin", "Husband")}
    await scenario.run_periodic("calendar.busy")  # as the scheduler keeps it fresh
    await scenario.run_periodic("milestones.asks")
    await scenario.advance(hours=1)  # low priority: it goes at a good moment
    return [t for n in ("Erin", "Husband") for t in scenario.inbox(n)[before[n] :]]


def before_visit(scenario: Scenario) -> BeforeVisit:
    found = scenario.app.services.maybe(keys.before_visit)
    assert found is not None
    return found


async def test_the_asks_start_two_weeks_before_the_visit(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    await a_visit(scenario, linked, visit_at(1, 5, 2027))  # 4 months old on the day
    assert await asks(scenario) == []  # Dec 13: three weeks away
    clock.freeze(datetime(2026, 12, 22, 10, 30, tzinfo=PACIFIC))
    sent = await asks(scenario)
    golden(
        "milestone_ask.txt",
        "\n".join([*sent, " | ".join(scenario.last_buttons("Erin"))]),
    )
    assert scenario.last_buttons("Erin") == ["Yes", "Not yet", "Skip"]


async def test_at_most_one_ask_a_week(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    await a_visit(scenario, linked, visit_at(12, 27))
    assert len(await asks(scenario)) == 1
    assert await asks(scenario) == []
    clock.freeze(datetime(2026, 12, 19, 15, 30, tzinfo=PACIFIC))
    assert await asks(scenario) == []  # six days on
    clock.freeze(datetime(2026, 12, 20, 15, 30, tzinfo=PACIFIC))
    second = await asks(scenario)
    assert len(second) == 1
    assert scenario.inbox("Husband")[-1] == second[0]  # her guardians in turn


async def test_one_skip_ends_them_until_the_next_visit(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    await a_visit(scenario, linked, visit_at(12, 27))
    await asks(scenario)
    assert await scenario.tap("Erin", "Skip") == ["Okay. No more of these before her visit."]
    clock.freeze(datetime(2026, 12, 20, 15, 30, tzinfo=PACIFIC))
    assert await asks(scenario) == []
    await a_visit(scenario, linked, visit_at(1, 8, 2027))
    clock.freeze(datetime(2026, 12, 28, 9, 0, tzinfo=PACIFIC))  # that visit is done
    assert len(await asks(scenario)) == 1


async def test_the_asks_can_be_turned_off(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    assert scenario.app.store.household(MilestonesSettings).gentle_asks  # on by default
    scenario.app.store.save_household(
        scenario.member("Erin"), MilestonesSettings, gentle_asks=False
    )
    await a_visit(scenario, linked, visit_at(12, 27))
    assert await asks(scenario) == []


async def test_not_yet_can_go_on_the_visits_questions(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    await a_visit(scenario, linked, visit_at(12, 27))
    (ask,) = await asks(scenario)
    item = re.search(r'"(.+)"', ask)
    assert item is not None
    assert await scenario.tap("Erin", "Not yet") == [
        "Noted as not yet. Add it to the questions for Dec 27?"
    ]
    assert await scenario.tap("Erin", "Add to questions") == ["Added to the questions for Dec 27."]
    visits = scenario.app.services.get(keys.baby_visits)
    assert visits.questions(allie, visits.next_visit(allie)) == [f"{item[1]}: not yet"]
    page = before_visit(scenario).page(scenario.member("Erin"), allie)
    assert page is not None
    marks = {r.item.text: r.words for _, rows in page.sections for r in rows}
    assert marks[item[1]] == "not yet"
    assert "not marked" in marks.values()


async def test_the_checklist_page_and_its_export(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    await a_visit(scenario, linked, visit_at(12, 27))
    scenario.app.services.get(keys.baby_visits).ask(
        scenario.member("Erin"), allie, "Is the rash on her cheek from the new soap?"
    )
    async with web_client(scenario) as client:
        assert (await client.get(f"/children/{allie.id}/milestones")).status_code in (302, 303)
        csrf = await sign_in(scenario, client, "Erin")
        assert f"/children/{allie.id}/milestones" in (await client.get("/children")).text
        html = (await client.get(f"/children/{allie.id}/milestones")).text
        assert "Allie · 4-month checklist" in html and "Visit Dec 27, 2026" in html
        assert "Holds head steady without support when you are holding him" in html
        assert "Questions for Dec 27, 2026" in html and "the new soap?" in html
        assert "Source: CDC" in html and "cdc.gov/ActEarly" in html
        assert "endorsement" in html
        marked = await client.post(
            f"/children/{allie.id}/milestones",
            data={"csrf": csrf, "item": "4m.movement.1", "mark": "seen"},
        )
        assert marked.status_code == 303
        html = (await client.get(f"/children/{allie.id}/milestones")).text
        assert "seen Dec 13" in html
        pdf = await client.get(f"/children/{allie.id}/milestones.pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    reader = pypdf.PdfReader(io.BytesIO(pdf.content))
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text()
    for said in ("Allie · 4-month checklist", "seen Dec 13", "not marked", "the new soap?",
                 "Source: CDC", "cdc.gov/ActEarly"):  # fmt: skip
        assert said in text
    # every checklist fits on one page
    lists = checklists()
    for months, _ in lists.ages:
        rows = tuple(Row(i, "", "not marked") for i in lists.for_age(months))
        asked = ("A question that runs on for a while, as some do",) * 4
        page = ChecklistPage(allie, "5 years", "", "", (("S", rows),), asked, (lists.credit,))
        assert len(pypdf.PdfReader(io.BytesIO(before_visit(scenario).pdf(page))).pages) == 1


async def test_no_count_and_no_colour_on_the_page(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    await a_visit(scenario, linked, visit_at(12, 27))
    async with web_client(scenario) as client:
        await sign_in(scenario, client, "Erin")
        html = (await client.get(f"/children/{allie.id}/milestones")).text
    page = html[html.index("milestones-checklist") : html.index("</footer>")]
    assert not re.search(r"\d+ (?:of|/) \d+|behind|on track|should|percent|%|score", page, re.I)
    assert "color" not in page and "red" not in re.findall(r"\w+", page)
