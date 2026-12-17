"""BD6b: step by step on the body double's page: the rail of steps, a tap on one of them, the
picture and its Redo, the list Themi proposes, and a run of two tasks. Chat's card follows."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import httpx

from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.scenarios.test_body_double import card, kitchen, laundry, start
from themi.core import keys as core_keys
from themi_home import keys
from themi_home.body_double import BodyDouble


class Page:
    """Erin's session page, tapped as its script does."""

    def __init__(self, site: httpx.AsyncClient, csrf: str) -> None:
        self.site, self.csrf = site, csrf

    async def state(self) -> dict[str, Any]:
        return dict((await self.site.get("/session/state")).json())

    async def html(self) -> str:
        return (await self.site.get("/session/view")).text

    async def tap(self, action: str, seq: int | None = None) -> dict[str, Any]:
        now = await self.state()
        answer = await self.site.post(
            f"/session/{now['id']}/act", headers={"X-Requested-With": "fetch"},
            data={"csrf": self.csrf, "action": action, "seq": now["seq"] if seq is None else seq},
        )  # fmt: skip
        assert answer.status_code == 200
        return dict(answer.json())


async def page_of(scenario: Scenario, site: httpx.AsyncClient) -> Page:
    return Page(site, await sign_in(scenario, site, "Erin"))


def rail(state: dict[str, Any]) -> list[str]:
    return [("✓" if s["done"] else "*" if s["current"] else "") + s["title"] for s in state["rail"]]


async def test_a_chore_finished_on_the_page_with_chats_card_following(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    task = await kitchen(scenario, ["Clear the counter", "Wipe the shelves (Optional/Bonus)",
                                    "Put back everything that lives on the counter"])  # fmt: skip
    await start(scenario, "walk me through the kitchen", mode="steps", task_id=task.id)
    page = await page_of(scenario, site)
    html = await page.html()
    assert "Step 1 of 3" in html and "Next: Wipe the shelves" in html
    assert "I&#39;m done with all of it" in html  # [Done] is in the menu, not in the dock
    dock = html[html.index('<footer class="shell-dock') : html.index("</footer>")]
    assert re.findall(r'name="action" value="([\w:]+)"', dock) == ["next"]

    state = await page.tap("next")
    assert rail(state) == ["✓Clear the counter", "*Wipe the shelves", "Put back everything"]
    assert (state["headline"], state["optional"]) == ("Wipe the shelves", True)
    html = await page.html()
    assert "(optional)" in html and ">Skip<" in html and 'aria-label="Back"' in html
    assert card(scenario).startswith("Step 2 of 3 (optional)")
    await page.tap("skip")
    assert card(scenario).startswith("Step 3 of 3")
    html = await page.html()
    assert ">All done<" in html and "done with all of it" not in html
    assert (await page.tap("all_done"))["active"] is False
    assert card(scenario).startswith("Marked done: Clean the kitchen.")
    assert scenario.app.services.get(core_keys.taskboard).get(task.id).status == "done"


async def test_a_tap_on_the_rail_moves_and_ticks_nothing(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    routines = scenario.app.services.get(keys.routines)
    evening = routines.find(scenario.member("Erin"), "Evening")
    assert evening is not None
    items = [routines.add_item(evening, t) for t in ("Brush teeth", "Feed the cats", "Lock up")]
    await start(scenario, "body double my evening routine", what="my evening routine")
    page = await page_of(scenario, site)

    def ticked() -> list[bool]:
        return [routines.ticked(i, date(2026, 10, 21)) for i in items]

    old = (await page.state())["seq"]
    state = await page.tap("goto:3")
    assert (state["step"], state["line"]) == (3, "Lock up") and ticked() == [False] * 3
    assert card(scenario) == "Step 3 of 3:\n> Lock up"
    assert (await page.tap("goto:1", seq=old))["step"] == 3  # an older page's tap
    assert (await page.tap("goto:2"))["step"] == 2
    for nowhere in ("goto:0", "goto:4", "goto:-1", "goto:x", "goto:"):
        assert (await page.tap(nowhere))["step"] == 2, nowhere
    assert ticked() == [False] * 3
    await page.tap("next")  # this is what says it's done
    assert ticked() == [False, True, False]


async def test_the_steps_proposed_first_and_their_choices(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    board = scenario.app.services.get(core_keys.taskboard)
    proposed = {"steps": [{"text": "Spray the shower", "optional": False},
                          {"text": "Mop the floor", "optional": False}]}  # fmt: skip
    page = await page_of(scenario, site)

    async def propose() -> tuple[int, dict[str, Any]]:
        task = await kitchen(scenario, steps=None)
        scenario.primary.queue_structured(proposed)
        double: BodyDouble = scenario.app.services.get(keys.body_double)
        await double.start(scenario.member("Erin"), mode="guided", task=board.get(task.id))
        return task.id, await page.state()

    task_id, state = await propose()
    assert state["proposal"]["steps"] == ["Spray the shower", "Mop the floor"]
    assert "rail" not in state  # nothing to go through yet
    html = await page.html()
    asked = html[html.index('<div class="session-answers"') : html.index("</section>")]
    assert re.findall(r"<button[^>]*>([^<]+)</button>", asked) == [
        "Go", "Change them", "Keep these steps", "No steps",
    ]  # fmt: skip
    assert "<li>Spray the shower</li>" in html
    state = await page.tap("go")
    assert rail(state) == ["*Spray the shower", "Mop the floor"] and not board.get(task_id).steps

    task_id, _ = await propose()
    assert (await page.tap("keep"))["step"] == 1
    assert list(board.get(task_id).steps) == ["Spray the shower", "Mop the floor"]

    await propose()
    changing = await page.tap("change")
    assert changing["buttons"] == [] and "your own words" in changing["line"]
    scenario.primary.queue_structured({"steps": [{"text": "Mop first", "optional": False}]})
    await scenario.say("Erin", "just the floor")
    assert (await page.state())["proposal"]["steps"] == ["Mop first"]

    await propose()
    assert (await page.tap("no_steps"))["mode"] == "silent"


async def test_the_steps_picture_and_redo(scenario: Scenario, site: httpx.AsyncClient) -> None:
    task = await kitchen(scenario)
    await start(scenario, "walk me through the kitchen", mode="steps", task_id=task.id)
    page = await page_of(scenario, site)
    html = await page.html()
    assert "Drawing this step…" in html and 'class="session-change"' not in html
    await scenario.run_jobs()
    first = (await page.state())["picture"]
    assert first["status"] == "ready"
    html = await page.html()
    assert f'data-url="{first["url"]}"' in html and 'class="session-change"' in html
    form = html[html.index('class="session-redo') :]
    assert '<input type="hidden" name="step" value="1" data-hold>' in form  # this step's
    await page.site.post("/session/pictures/redo",
                         data={"csrf": page.csrf, "step": "1", "words": "from above"})  # fmt: skip
    await scenario.run_jobs()
    assert (await page.state())["picture"]["url"] != first["url"]
    scenario.app.db.execute("UPDATE step_images SET status = 'failed'")
    assert (await page.state())["picture"]["status"] == "none"  # the scene stays, Redo too
    html = await page.html()
    assert 'class="session-change"' in html and "Drawing this step" not in html


async def test_a_run_of_two_says_which_part(scenario: Scenario, site: httpx.AsyncClient) -> None:
    first, second = await kitchen(scenario, ["Clear the counter"]), await laundry(scenario)
    await start(scenario, "the kitchen then the laundry", mode="steps",
                task_id=first.id, then=[f"task {second.id}"])  # fmt: skip
    page = await page_of(scenario, site)
    assert "Part 1 of 2 · Step 1 of 1" in await page.html()
    state = await page.tap("all_done")
    assert (state["label"], state["part"]) == ("Put the laundry away", "Part 2 of 2")
    assert rail(state) == ["*Fold", "Put away"]
