"""CK1: the chat's card and the cook screen are two views of one session: a step typed in
Telegram shows on the page at its next poll. The clock starts Wednesday 21 October 2026,
9 am."""

from __future__ import annotations

import httpx

from tests.fixtures.cookbook import load, recipe
from tests.fixtures.web import sign_in
from tests.scenarios.harness import Scenario
from tests.unit.test_cook_screen import ALFREDO, lines
from themi import __version__
from themi_home import keys


async def test_next_typed_in_telegram_shows_on_the_page(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    load(scenario.app.services)
    await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "alfredo sauce", "scale": ""})
    scenario.primary.queue_structured(lines(ALFREDO))
    await scenario.say("Erin", "Let's make the alfredo sauce")
    polled = (await site.get("/session/state")).json()
    assert (polled["phase"], polled["ahead"][0]["text"]) == ("ready", "soak the cashews (10 min)")
    await scenario.say("Erin", "done")  # the soak's done: on to gathering
    again = (await site.get("/session/state")).json()
    assert again["phase"] == "gather" and again["seq"] > polled["seq"]
    assert again["drawn"] != polled["drawn"]  # the page redraws
    page = (await site.get("/session/cook/view")).text
    assert "What it uses" in page and "1 Cup cashews" in page


PANCAKES = [
    "white whole wheat flour", "all-purpose flour", "baking powder", "cinnamon", "kosher salt",
    "almond milk", "applesauce", "vanilla extract",
]  # fmt: skip
# CF1: step 3's "dry ingredients" and "wet ingredients" are a gap, asked once, every line
PANCAKE_LINKS = {
    "steps": [{"step": 3, "lines": [{"line": n, "item": item}
                                    for n, item in enumerate(PANCAKES, start=1)]}]
}  # fmt: skip


async def test_pancakes_with_two_timers_at_once(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CK3: the last step's two times, both started from the page, fire in order on the
    frozen clock; both show on the page, and each is cleared by a tap."""
    load(scenario.app.services)
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "pancakes", "scale": ""})
    scenario.primary.queue_structured(lines(PANCAKES))
    await scenario.say("Erin", "Let's make pancakes")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("skip", "all here", "skip prep", "go to step 5"):
        await scenario.say("Erin", said)
    scenario.primary.queue_structured(PANCAKE_LINKS)
    state = (await site.get("/session/state")).json()
    assert state["step"]["words"] == "Step 5 of 5"
    assert [o["label"] for o in state["offers"]] == ["Timer 2 min (2-3)", "Timer 1 min (1-2)"]

    async def act(action: str, **form: str) -> dict:
        seq = (await site.get("/session/state")).json()["seq"]
        response = await site.post(
            f"/session/cook/{state['id']}/act",
            headers={"X-Requested-With": "fetch"},
            data={"csrf": csrf, "action": action, "seq": str(seq), **form},
        )
        return response.json()

    for offer in state["offers"]:
        await act("timer", minutes=str(offer["minutes"]), step=offer["step"])
    shown = (await site.get("/session/state")).json()["timers"]
    assert [(t["label"], t["fired"]) for t in shown] == [("Step 5", False), ("Step 5", False)]
    await scenario.advance(minutes=1)
    await scenario.run_jobs()
    await scenario.app.outbox.flush()
    assert scenario.inbox("Erin")[-1] == "Time's up: 1 min for step 5 of Pancakes."
    shown = (await site.get("/session/state")).json()["timers"]
    assert [t["fired"] for t in shown] == [True, False]  # the 1 minute one first
    await scenario.advance(minutes=1)
    await scenario.run_jobs()
    await scenario.app.outbox.flush()
    assert scenario.inbox("Erin")[-1] == "Time's up: 2 min for step 5 of Pancakes."
    shown = (await site.get("/session/state")).json()["timers"]
    assert [t["fired"] for t in shown] == [True, True]
    page = (await site.get("/session/cook/view")).text
    assert page.count('data-fired="1"') == 2 and page.count("Time's up") == 2
    for timer in shown:
        await act("timer_clear", timer=str(timer["id"]))
    assert (await site.get("/session/state")).json()["timers"] == []


async def test_alfredo_preheat_offered_early_and_back_after_later(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CK4: Alfredo Sauce baked over pasta. The oven in step 4 is offered from the start;
    [Later] hides it until step 3, where it comes back; [Done] and it's gone."""
    from tests.unit.test_cooking_look_ahead import BAKED, items

    load(scenario.app.services, BAKED)
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "alfredo sauce", "scale": ""})
    scenario.primary.queue_structured(items())
    await scenario.say("Erin", "Let's make the alfredo sauce")
    await scenario.tap("Erin", "Skip")  # "before anything else": not now
    state = (await site.get("/session/state")).json()
    assert state["strip"]["text"] == "Step 4 wants the oven at 400°F. Start it now?"
    page = (await site.get("/session/cook/view")).text
    assert "Step 4 wants the oven at 400°F" in page and 'value="ahead_later"' in page
    await site.post(
        f"/session/cook/{state['id']}/act",
        headers={"X-Requested-With": "fetch"},
        data={"csrf": csrf, "action": "ahead_later", "seq": str(state["seq"]),
              "key": state["strip"]["key"]},
    )  # fmt: skip
    scenario.primary.queue_structured({"jobs": []})
    for said, label in (("all here", "1"), ("next", "2")):
        await scenario.say("Erin", said)
        state = (await site.get("/session/state")).json()
        assert (state["step"]["label"], state["strip"]) == (label, None)
    await scenario.say("Erin", "next")
    state = (await site.get("/session/state")).json()
    assert state["step"]["label"] == "3" and state["strip"]["key"] == "preheat:3"
    await site.post(
        f"/session/cook/{state['id']}/act",
        headers={"X-Requested-With": "fetch"},
        data={"csrf": csrf, "action": "ahead_done", "seq": str(state["seq"]), "key": "preheat:3"},
    )
    assert (await site.get("/session/state")).json()["strip"] is None


async def test_how_much_garlic_asked_in_the_drawer(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CK5: Ask Themi on the cook screen goes to the agent as typed chat does, with the
    recipe at the session's scale in its context as data; the answer shows in the drawer
    and in Telegram."""
    load(scenario.app.services)
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call(
        "start_cooking", {"recipe": "alfredo sauce", "scale": "double"}
    )
    scenario.primary.queue_structured(lines(ALFREDO))
    await scenario.say("Erin", "Let's make a double batch of the alfredo sauce")
    page = (await site.get("/session")).text
    assert "Ask Themi" in page and 'action="/session/cook/chat"' in page
    scenario.primary.queue_text("From the recipe: 4 garlic cloves, peeled and left whole.")
    state = (
        await site.post(
            "/session/cook/chat",
            headers={"X-Requested-With": "fetch"},
            data={"csrf": csrf, "text": "how much garlic?"},
        )
    ).json()
    asked = scenario.primary.requests[-1]
    context = str(asked.system) + str(getattr(asked, "messages", ""))
    assert '<data source="recipe Alfredo Sauce">' in context
    assert "4 garlic cloves, peeled and left whole" in context  # the scaled line
    assert [c["text"] for c in state["chat"]].count("how much garlic?") == 1  # logged once
    assert state["chat"][-2:] == [
        {"who": "you", "text": "how much garlic?"},
        {"who": "themi", "text": "From the recipe: 4 garlic cloves, peeled and left whole."},
    ]
    assert scenario.inbox("Erin")[-1] == "From the recipe: 4 garlic cloves, peeled and left whole."


async def test_pancakes_end_with_almond_milk_used_up_and_cleanup_company(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CK6: after [All done], "Anything used up?" (the almond milk, out in the pantry), then
    company for cleanup: a Sprint Partner session, and /session turns to it."""
    load(scenario.app.services)
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "pancakes", "scale": ""})
    scenario.primary.queue_structured(lines(PANCAKES))
    await scenario.say("Erin", "Let's make pancakes")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("skip", "all here", "go to step 5"):
        await scenario.say("Erin", said)
    state = (await site.get("/session/state")).json()

    async def act(action: str, **form: str) -> dict:
        seq = scenario.app.db.scalar("SELECT seq FROM cooking_sessions WHERE id = ?",
                                     (state["id"],))  # fmt: skip
        response = await site.post(
            f"/session/cook/{state['id']}/act",
            headers={"X-Requested-With": "fetch"},
            data={"csrf": csrf, "action": action, "seq": str(seq), **form},
        )
        return response.json()

    done = await act("finish")
    assert (done["phase"], done["line"], done["scene"]) == ("done", "All done. Enjoy it!",
                                                            "cheering")  # fmt: skip
    assert done["wrap"]["text"] == "Anything used up? A tap adds it to the grocery list."
    page = (await site.get("/session/cook/view")).text
    assert "Anything used up?" in page and 'value="almond milk"' in page
    used = await act("wrap_used", name="almond milk")
    # bug #342: not a staple, and on its way to the list all the same (their yes is in chat)
    assert used["said"].startswith("Almond milk: out. ")
    groceries = scenario.app.services.maybe(keys.groceries)
    assert groceries is not None and groceries.awaiting_approval() == {"almond milk"}
    await scenario.tap("Erin", "Go ahead")
    assert groceries.is_needed("almond milk")
    pantry = scenario.app.services.maybe(keys.pantry)
    assert pantry is not None and pantry.item("almond milk").status == "out"  # type: ignore[union-attr]
    offer = await act("wrap_used_done")
    assert offer["wrap"] == {"kind": "cleanup", "text": "Want company for cleanup?"}
    turned = await act("wrap_cleanup")
    assert turned.get("kind") != "cooking" and turned["label"] == "Clean up after Pancakes"
    assert turned["mode"] == "sprint"
    assert "cook-page" not in (await site.get("/session")).text  # the sprint's page now
    assert scenario.inbox("Erin")[-1].startswith("Sprint on: 25 minutes")  # the sprint's start


async def test_two_recipes_on_the_go_have_a_chip_each_and_a_tap_switches(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """F64f (idea #270): the screen shows each recipe on the go; a chip brings one forward,
    on the screen and in the chat. A tap made for the other recipe acts on that one."""
    load(scenario.app.services)
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "pancakes", "scale": ""})
    scenario.primary.queue_structured(lines(PANCAKES))
    await scenario.say("Erin", "Let's make pancakes")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("skip", "all here", "skip prep", "go to step 3"):
        await scenario.say("Erin", said)
    alone = (await site.get("/session/state")).json()
    assert alone["going"] == []  # one recipe: no chip row
    pancakes = alone["id"]
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "alfredo sauce", "scale": ""})
    scenario.primary.queue_structured(lines(ALFREDO))
    await scenario.say("Erin", "and the alfredo sauce")
    state = (await site.get("/session/state")).json()
    assert state["recipe"] == "Alfredo Sauce"
    assert [(g["name"], g["where"], g["front"]) for g in state["going"]] == [
        ("Alfredo Sauce", "getting ready", True), ("Pancakes", "3/5", False),
    ]  # fmt: skip
    page = (await site.get("/session/cook/view")).text
    assert 'class="cook-going"' in page and "Go to Pancakes, 3/5" in page

    chip = next(g for g in state["going"] if g["name"] == "Pancakes")
    sent_before = len(scenario.inbox("Erin"))
    tapped = await site.post(
        f"/session/cook/{pancakes}/act",
        data={"csrf": csrf, "action": "front", "seq": str(chip["seq"])},
        headers={"X-CSRF-Token": csrf},
    )
    assert tapped.status_code < 400
    now = (await site.get("/session/state")).json()
    assert now["id"] == pancakes and now["step"]["words"] == "Step 3 of 5"
    # F65f (bug #279): a switch on the screen sends nothing new; the cards are edited
    assert len(scenario.inbox("Erin")) == sent_before
    edits = [c[1]["text"] for c in scenario.telegram.calls_in_order("editMessageText")]
    assert any(e.startswith("Pancakes: step 3 of 5") and "Also going: Alfredo Sauce" in e
               for e in edits[-2:])  # fmt: skip
    assert any(e.startswith("Set aside: Alfredo Sauce") for e in edits[-2:])

    behind = next(g for g in now["going"] if g["name"] == "Alfredo Sauce")
    await site.post(  # a tap for the Alfredo, from a page drawn before the switch
        f"/session/cook/{behind['id']}/act",
        data={"csrf": csrf, "action": "next", "seq": str(behind["seq"])},
        headers={"X-CSRF-Token": csrf},
    )
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None
    alfredo = cooking.get(behind["id"])
    assert alfredo is not None and alfredo.phase == "gather"  # that one moved
    pancakes_now = cooking.get(pancakes)
    assert pancakes_now is not None and pancakes_now.step == 2  # this one didn't


CHANA = [
    ("T", "Madicen Family Cookbook"),
    ("H1", "Entrees"),
    *recipe(
        "Chana Masala",
        ["1 onion, diced", "## Spices", "1 tsp cumin", "1 tsp smoked paprika",
         "½ tsp chili powder", "1 tsp salt", "## For the pot", "1 can chickpeas"],
        ["Add the onion and spices and cook 2 minutes.", "Stir in the chickpeas."],
    ),
]  # fmt: skip


async def test_a_step_with_spices_shows_every_spice(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CF1 (the spices bug): "add the onion and spices" showed the onion and none of the
    lines under Spices."""
    load(scenario.app.services, CHANA)
    await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "chana masala", "scale": ""})
    scenario.primary.queue_structured(
        lines(["onion", "cumin", "smoked paprika", "chili powder", "salt", "chickpeas"])
    )
    await scenario.say("Erin", "Let's make chana masala")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("all here", "skip prep", "go to step 1"):
        await scenario.say("Erin", said)
    state = (await site.get("/session/state")).json()
    assert state["step"]["words"] == "Step 1 of 2"
    assert [a["line"] for a in state["amounts"]["uses"]] == [
        "1 onion, diced", "1 tsp cumin", "1 tsp smoked paprika", "½ tsp chili powder", "1 tsp salt",
    ]  # fmt: skip


async def test_notes_left_while_cooking_ask_nothing(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CF2: a [Note] chip on step 3 and "note: less salt next time" in chat are both saved
    on the right steps, with nothing asked."""
    load(scenario.app.services)
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "alfredo sauce", "scale": ""})
    scenario.primary.queue_structured(lines(ALFREDO))
    await scenario.say("Erin", "Let's make the alfredo sauce")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("done", "all here", "skip prep", "go to step 3"):
        await scenario.say("Erin", said)
    state = (await site.get("/session/state")).json()
    assert state["step"]["label"] == "3"
    tapped = await site.post(
        f"/session/cook/{state['id']}/act", headers={"X-Requested-With": "fetch"},
        data={"csrf": csrf, "action": "note", "seq": str(state["seq"]),
              "chip": "Split this step", "label": "3"},
    )  # fmt: skip
    assert tapped.json()["said"] == "Noted for after."
    await scenario.say("Erin", "go to step 2")
    await scenario.say("Erin", "note: less salt next time")
    assert scenario.inbox("Erin")[-1] == "Noted for after."
    cooking = scenario.app.services.maybe(keys.cooking)
    assert cooking is not None and cooking.notes is not None
    notes = cooking.notes.for_session(state["id"])
    assert [(n.step_label, n.words) for n in notes] == [
        ("3", "Split this step"), ("2", "less salt next time")]  # fmt: skip
    assert not [t for t in scenario.inbox("Erin") if t.endswith("?")]


async def test_the_spices_noted_missing_are_added_while_cooking(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CF3: a step the rule left without its spices (no model answer yet); "note: the spices
    aren't here" adds them while Erin is still on the step, and the report is in the
    feedback book."""
    from tests.unit.test_cooking_note_sort import CHANA, ITEMS, answer
    from themi.standard.feedback import FeedbackBook

    load(scenario.app.services, CHANA)
    await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "chana masala", "scale": ""})
    scenario.primary.queue_structured(lines(ITEMS))
    await scenario.say("Erin", "Let's make chana masala")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("all here", "skip prep", "go to step 2"):
        await scenario.say("Erin", said)
    state = (await site.get("/session/state")).json()
    assert [a["line"] for a in state["amounts"]["uses"]] == ["1 onion, diced"]
    scenario.primary.queue_structured(answer(
        "display", report="bug", bug="'spices' left unlinked",
        links={"add": [{"line": 2, "item": "cumin"}, {"line": 3, "item": "smoked paprika"}],
               "remove": []}))  # fmt: skip
    await scenario.say("Erin", "note: the spices aren't here")
    assert scenario.inbox("Erin")[-1] == "Noted for after."
    await scenario.run_jobs()  # sorted in the background
    state = (await site.get("/session/state")).json()
    assert [a["line"] for a in state["amounts"]["uses"]] == [
        "1 onion, diced", "1 tsp cumin", "1 tsp smoked paprika"]  # fmt: skip
    assert state["line"] == "Added the cumin and smoked paprika to step 2."
    report = FeedbackBook(scenario.app.db).report(FeedbackBook(scenario.app.db).items())
    assert "Cooking: 'spices' left unlinked (Chana Masala, step 2)" in report
    assert "from Erin, Wed 21 Oct 2026 09:00 PDT" in report  # F101k
    assert f"Sent via the cook screen. Themi {__version__}." in report
    assert "**Ingredients shown:** 1 onion, diced\n" in report
    assert "**Themi's fix:** Added the cumin and smoked paprika to step 2." in report


async def test_the_wrap_up_offers_the_notes_first(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CF5: after [All done], Erin sees her split before and after, changes the recipe,
    keeps "less salt" as a note, and then gets CK6's offers (here RC5's save, a web recipe)."""
    from tests.unit.test_cook_wrap_notes import SPLIT
    from tests.unit.test_cooking_note_sort import CHANA, ITEMS, answer

    load(scenario.app.services, CHANA)
    scenario.app.db.execute("UPDATE recipes SET source = 'web' WHERE name = 'Chana Masala'")
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "chana masala", "scale": ""})
    scenario.primary.queue_structured(lines(ITEMS))
    await scenario.say("Erin", "Let's make chana masala")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("all here", "skip prep", "go to step 3"):
        await scenario.say("Erin", said)
    scenario.primary.queue_structured(SPLIT)
    await scenario.say("Erin", "note: this is two steps")
    scenario.primary.queue_structured(answer("note", note="less salt next time"))
    await scenario.say("Erin", "next time less salt")
    await scenario.run_jobs()  # both sorted in the background

    async def act(action: str, **form: str) -> dict:
        state = (await site.get("/session/state")).json()
        response = await site.post(
            f"/session/cook/{state['id']}/act", headers={"X-Requested-With": "fetch"},
            data={"csrf": csrf, "action": action, "seq": str(state["seq"]), **form},
        )  # fmt: skip
        return response.json()

    scenario.primary.queue_structured({"steps": []})  # the step links, asked on the page
    scenario.primary.queue_structured({"titles": []})
    await act("all_done")
    page = (await site.get("/session/cook/view")).text
    assert "Your note: &ldquo;this is two steps&rdquo;" in page
    assert "<mark>" in page and "Change the recipe" in page and "Keep as a note" in page
    state = (await site.get("/session/state")).json()
    done = await act("wrap_note_change", note=str(state["wrap"]["note"]))
    assert done["said"] == "Changed Chana Masala in Themi's copy."
    assert done["wrap"]["choice"] == "note"
    done = await act("wrap_note_keep", note=str(done["wrap"]["note"]))
    assert done["said"] == "Added the note to Chana Masala in Themi's copy."
    assert done["wrap"]["kind"] != "note"
    assert not [t for t in scenario.inbox("Erin") if "Your note" in t]  # the screen had it


async def test_pancakes_with_some_left_go_in_the_fridge(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """FR6: a batch that makes more than the two of them eat: "Any going in the fridge?"
    with Yes, 2 servings, then the fridge list has them, best by a guessed 3 days."""
    load(scenario.app.services)
    scenario.app.db.execute("UPDATE recipes SET yield_count = 4 WHERE name = 'Pancakes'")
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "pancakes", "scale": ""})
    scenario.primary.queue_structured(lines(PANCAKES))
    await scenario.say("Erin", "Let's make pancakes")
    scenario.primary.queue_structured({"jobs": []})
    for said in ("skip", "all here", "go to step 5"):
        await scenario.say("Erin", said)
    state = (await site.get("/session/state")).json()

    async def act(action: str, **form: str) -> dict:
        seq = scenario.app.db.scalar("SELECT seq FROM cooking_sessions WHERE id = ?",
                                     (state["id"],))  # fmt: skip
        response = await site.post(
            f"/session/cook/{state['id']}/act",
            headers={"X-Requested-With": "fetch"},
            data={"csrf": csrf, "action": action, "seq": str(seq), **form},
        )
        return response.json()

    await act("finish")
    offer = await act("wrap_used_done")
    assert offer["wrap"]["text"] == "Any going in the fridge?"
    page = (await site.get("/session/cook/view")).text
    assert "Yes, 2 servings" in page and ">No<" in page.replace("\n", "").replace(" ", "")
    put = await act("wrap_fridge")
    assert put["said"] == "In the fridge: Pancakes (2 servings), best by Saturday, a guess."
    found = scenario.app.services.maybe(keys.leftovers)
    assert found is not None
    assert "Pancakes (2 servings), best by Saturday" in found.listing(None, quiet_too=False)


async def test_pancakes_from_preheat_to_a_step_and_back_on_the_page(
    scenario: Scenario, site: httpx.AsyncClient
) -> None:
    """CK17: the rail's pills move the session from any phase, and the chat's card follows;
    "go to step 4" typed while gathering does the same."""
    load(scenario.app.services)
    csrf = await sign_in(scenario, site, "Erin")
    scenario.primary.queue_tool_call("start_cooking", {"recipe": "pancakes", "scale": ""})
    scenario.primary.queue_structured(lines(PANCAKES))
    await scenario.say("Erin", "Let's make pancakes")
    state = (await site.get("/session/state")).json()
    assert [p["title"] for p in state["rail"]][:3] == ["Preheat", "Gather", "Prep"]
    assert state["rail"][0]["current"] is True

    async def go(action: str, to: str) -> dict:
        now = (await site.get("/session/state")).json()
        response = await site.post(
            f"/session/cook/{state['id']}/act",
            headers={"X-Requested-With": "fetch"},
            data={"csrf": csrf, "action": action, "to": to, "seq": str(now["seq"])},
        )
        return response.json()

    assert (await go("goto", "2"))["step"]["words"] == "Step 2 of 5"
    assert "step 2 of 5" in scenario.edits("Erin")[-1]["text"]
    ready = await go("stage", "ready")
    assert ready["phase"] == "ready" and ready["ahead"][0]["done"] is False
    assert "Before anything else" in scenario.edits("Erin")[-1]["text"]
    assert (await go("stage", "gather"))["phase"] == "gather"
    await scenario.say("Erin", "go to step 4")
    assert (await site.get("/session/state")).json()["step"]["words"] == "Step 4 of 5"
