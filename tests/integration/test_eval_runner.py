"""A dry run of the eval runner: the real Gemini adapter, over HTTP, against a fake Gemini.

This proves the eval plumbing (backends, tool recording, reply capture, scoring)
without a key. `make evals` runs the same code against the real service.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.evals.household import AGES, LINKS, fakes, fakes_for
from tests.evals.providers import EvalBackend
from tests.evals.runner import apply_setup, run_case
from tests.evals.scoring import Case, load_cases
from tests.fakes.cozyla import FakeCozyla
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.gmail_api import FakeGmail
from tests.fakes.google_oauth import FakeGoogle
from tests.fakes.http_ai import FakeAIServer, gemini_function_call, gemini_text
from tests.fakes.telegram_api import FakeTelegram
from tests.fakes.travel import FakeTravel
from tests.fixtures.family import SeededFamily
from tests.scenarios.harness import Scenario
from themi.ai import PermanentError
from themi.storage.secrets import Secret
from themi_home import keys

GOLDEN_TOOLS = Path(__file__).parents[1] / "golden" / "tools.json"
CASES = {c.id: c for c in load_cases()}


def fake_gemini(fake_ai: FakeAIServer) -> EvalBackend:
    return EvalBackend("gemini", "gemini", base_url=fake_ai.url, api_key=Secret("test-key"))


async def test_a_case_runs_through_the_real_adapter_and_is_scored(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_ai: FakeAIServer
) -> None:
    fake_ai.queue(gemini_function_call("log_energy_note", {"effect": -2, "note": "client call"}))
    fake_ai.queue(gemini_text("That sounds draining. Hope the afternoon is gentler."))
    scenario = Scenario(family, fake_telegram, real_models=True)
    outcome = await run_case(scenario, CASES["energy-client-call"], fake_gemini(fake_ai))
    assert outcome.calls == [("log_energy_note", {"effect": -2, "note": "client call"})]
    assert outcome.replies == ["That sounds draining. Hope the afternoon is gentler."]
    assert outcome.passed, outcome.problems
    assert "generateContent" in fake_ai.requests[0].path


async def test_a_wrong_or_demanding_answer_fails(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_ai: FakeAIServer
) -> None:
    fake_ai.queue(gemini_text("You need to rest now. Your energy is at 20%."))
    scenario = Scenario(family, fake_telegram, real_models=True)
    # Not an energy case: Themi's backstop logs those itself when the model doesn't.
    outcome = await run_case(scenario, CASES["pantry-olive-oil"], fake_gemini(fake_ai))
    assert not outcome.tools_ok and not outcome.pda_ok
    assert "expected a update_pantry call" in outcome.problems
    assert any(p.startswith("looks like a score") for p in outcome.problems)


async def test_the_noise_setup_leaves_offers_waiting(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_ai: FakeAIServer,
    fake_google: FakeGoogle,
    fake_gmail: FakeGmail,
) -> None:
    # The #67 cases: emails waiting to be archived, then "archive the LOFT one".
    case = CASES["email-noise-archive-them"]
    assert fakes_for(case) == ["google", "gmail"]
    fake_ai.queue(
        gemini_function_call("archive_noise_emails", {"answer": "archive", "which": ["loft"]})
    )
    fake_ai.queue(gemini_text("Archived it."))
    scenario = Scenario(family, fake_telegram, fake_google, fake_gmail, real_models=True)
    outcome = await run_case(scenario, case, fake_gemini(fake_ai))
    assert outcome.passed, outcome.problems
    body = fake_ai.requests[0].json
    assert "Emails that look like noise, 2 waiting" in str(body)
    statuses = [r["status"] for r in family.db.query("SELECT status FROM pending_actions")]
    assert sorted(statuses) == ["done", "pending"]


async def test_the_routine_setup_puts_items_on_the_fake_wall(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_ai: FakeAIServer,
    fake_cozyla: FakeCozyla,
) -> None:
    # F18b's case: "What is my morning routine?" reads the wall (bugs #76, #78).
    case = CASES["wall-what-is-my-morning-routine"]
    assert fakes_for(case) == ["cozyla"]
    fake_ai.queue(gemini_function_call("show_routine", {"part": "Morning"}))
    fake_ai.queue(gemini_text("Your morning routine: walk the dog, then make the bed."))
    scenario = Scenario(family, fake_telegram, cozyla=fake_cozyla, real_models=True)
    outcome = await run_case(scenario, case, fake_gemini(fake_ai))
    assert outcome.passed, outcome.problems
    result = str(fake_ai.requests[1].json)
    assert "Morning routine on the wall, today: Walk dog, Make the bed" in result


async def test_each_model_call_is_timed_and_the_tools_counted(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_ai: FakeAIServer
) -> None:
    # P5: timings per case, and what the first call sent.
    fake_ai.queue(gemini_function_call("log_energy_note", {"effect": -2, "note": "client call"}))
    fake_ai.queue(gemini_text("That sounds draining."))
    scenario = Scenario(family, fake_telegram, real_models=True)
    outcome = await run_case(scenario, CASES["energy-client-call"], fake_gemini(fake_ai), run=2)
    assert outcome.run == 2
    assert len(outcome.model_seconds) == 2 and all(s >= 0 for s in outcome.model_seconds)
    declared = fake_ai.requests[0].json["tools"][0]["functionDeclarations"]
    assert outcome.tools_sent == len(declared)
    assert outcome.tools_chars > 1000


async def test_every_tool_routing_sends_them_all_without_more_tools(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_ai: FakeAIServer
) -> None:
    fake_ai.queue(gemini_text("Hi!"))
    every = Scenario(family, fake_telegram, real_models=True, tool_routing="all")
    outcome = await run_case(every, CASES["energy-client-call"], fake_gemini(fake_ai))
    names = [d["name"] for d in fake_ai.requests[-1].json["tools"][0]["functionDeclarations"]]
    assert "more_tools" not in names and "update_pantry" in names
    registry = every.app.services.tools
    assert len(names) == len(registry.specs()) - 1 > len(registry.specs(set()))
    assert outcome.tools_sent == len(names)


async def test_the_list_setup_makes_a_named_list(
    family: SeededFamily, fake_telegram: FakeTelegram, fake_ai: FakeAIServer
) -> None:
    # P6's twins cases: "add sunscreen to the packing list" needs the list to be there.
    fake_ai.queue(gemini_function_call("add_to_list", {"list": "packing", "items": ["sunscreen"]}))
    scenario = Scenario(family, fake_telegram, real_models=True)
    outcome = await run_case(scenario, CASES["twin-list-packing"], fake_gemini(fake_ai))
    assert outcome.passed, outcome.problems
    (request,) = fake_ai.requests  # P2b: the add's own reply, without a second round
    assert "Packing" in str(request.json)


# ----- F80h: messages that ask several things ---------------------------------------------


def event_args(title: str, day: str, start: str, location: str = "") -> dict[str, str]:
    return {"title": title, "date": day, "start": start, "end": "", "location": location,
            "calendar": "mine", "details": "", "unread": "", "before": ""}  # fmt: skip


def calendar_scenario(
    family: SeededFamily, telegram: FakeTelegram, google: FakeGoogle, gcal: FakeGcal,
    travel: FakeTravel,
) -> Scenario:  # fmt: skip
    return Scenario(family, telegram, google, gcal=gcal, travel=travel, real_models=True)


async def test_a_turns_case_says_each_turn_and_checks_the_state(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_ai: FakeAIServer,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
    fake_travel: FakeTravel,
) -> None:
    """'Add the dentist Tuesday at 3', then 'make it Wednesday': one event, on Wednesday."""
    case = CASES["multi-dentist-then-wednesday"]
    assert (
        fakes_for(case) == ["google", "gcal", "travel"]
        and case.said == tuple(case.turns)
        and len(case.said) == 2
    )
    fake_ai.queue(
        gemini_function_call("add_calendar_event", event_args("Dentist", "2026-10-27", "15:00"))
    )
    fake_ai.queue(gemini_text("On your calendar for Tuesday."))
    fake_ai.queue(
        gemini_function_call(
            "change_calendar_event",
            {"event": "Dentist", "on": "2026-10-27", "calendar": "", "date": "2026-10-28",
             "start": "", "end": "", "location": "", "title": "", "notes": "",
             "notes_mode": "", "before": ""},
        )
    )  # fmt: skip
    fake_ai.queue(gemini_text("Moved to Wednesday."))
    scenario = calendar_scenario(family, fake_telegram, fake_google, fake_gcal, fake_travel)
    outcome = await run_case(scenario, case, fake_gemini(fake_ai))
    assert [name for name, _ in outcome.calls] == ["add_calendar_event", "change_calendar_event"]
    assert outcome.passed, outcome.problems
    assert outcome.case.rung == 5


async def test_a_failing_state_says_which_part(
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_ai: FakeAIServer,
    fake_google: FakeGoogle,
    fake_gcal: FakeGcal,
    fake_travel: FakeTravel,
) -> None:
    """The drop-off goes on after the dentist (from the `event` setup) it should come before."""
    case = CASES["multi-dropoff-before-dentist"]
    in_laws = next(s["place"] for s in case.setup if "place" in s and "La Para" in s["place"])
    fake_ai.queue(
        gemini_function_call(
            "add_calendar_event",
            event_args("Drop off the kid at the in-laws", "2026-10-21", "16:30", in_laws),
        )
    )
    fake_ai.queue(gemini_text("Added the drop-off."))
    scenario = calendar_scenario(family, fake_telegram, fake_google, fake_gcal, fake_travel)
    outcome = await run_case(scenario, case, fake_gemini(fake_ai))
    assert not outcome.passed
    assert outcome.problems[0] == "events ok, order ✗, no_duplicates ok"
    assert "state: 'Drop off the kid at the in-laws' ends 17:30, after 'Dentist' starts 15:00" in (
        outcome.problems
    )


# ----- EV2: a household with what a case needs ---------------------------------------------

DID: list[tuple[str, dict]] = [
    ("create_list", {"name": "Packing", "personal": False}),
    ("add_to_things_to_buy", {"items": [{"name": "lamp", "store": "", "someday": False}]}),
    ("plan_trip", {"leaves": "the 24th", "back": "the 27th", "going": [], "destination": "Denver",
                   "minder": "", "leave_at": "", "home_at": "", "animals_away": []}),
    ("log_spending", {"amount": "42", "place": "Thai Place", "kind": "takeout",
                      "business": False, "date": ""}),
    ("set_routine", {"name": "Evening", "starts": "20:00", "ends": "21:00", "new_name": ""}),
    ("save_guide", {"name": "Rice cooker chart", "text": "Brown rice: 2 cups water",
                    "personal": False}),
    ("start_timer", {"minutes": 6, "label": "eggs"}),
    ("start_burnout", {}),
    ("start_break", {"minutes": 30}),
    ("start_talk", {"topic": "the mail piling up"}),
]  # fmt: skip


def setup_case(*steps: dict, having: tuple[str, ...] = ()) -> Case:
    return Case("setup", "setup", "hello", setup=steps, having=having)


async def build(
    case: Case, request: pytest.FixtureRequest, family: SeededFamily, telegram: FakeTelegram
) -> Scenario:
    built = fakes(case, request)
    scenario = Scenario(family, telegram, **built)

    async def down(*args: object, **kwargs: object) -> None:
        raise PermanentError("no model in a dry run")  # a step that would ask one goes without

    for model in (scenario.primary, scenario.fallback):
        model.structured = down  # type: ignore[method-assign,assignment]
    await scenario.start()
    await apply_setup(scenario, case, built)
    return scenario


@pytest.mark.parametrize("what", LINKS)
async def test_each_link_is_there(
    what: str, request: pytest.FixtureRequest, family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    case = setup_case({"linked": what})
    assert fakes_for(case) == list(LINKS[what])
    scenario = await build(case, request, family, fake_telegram)
    await scenario.stop()


@pytest.mark.parametrize("stage", AGES)
async def test_a_child_is_in_her_stage(
    stage: str, request: pytest.FixtureRequest, family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    scenario = await build(setup_case({"child": stage}), request, family, fake_telegram)
    wren = scenario.app.db.one("SELECT id FROM members WHERE kind = 'child'")
    assert wren is not None
    assert scenario.app.services.get(keys.children).in_stage(wren["id"], stage)
    await scenario.stop()


@pytest.mark.parametrize(
    ("step", "here"),
    [
        ({"adult": "Cal", "pronouns": "he"}, ["Erin", "Husband", "Cal"]),
        ({"alone": True}, ["Erin"]),
    ],
)
async def test_a_household_of_another_size(
    step: dict,
    here: list[str],
    request: pytest.FixtureRequest,
    family: SeededFamily,
    fake_telegram: FakeTelegram,
) -> None:
    scenario = await build(setup_case(step), request, family, fake_telegram)
    store = scenario.app.store
    assert [m.name for m in store.list_members()] == here
    assert [m.name for m in store.ties.partners(scenario.member("Erin"))] == here[1:]
    await scenario.stop()


@pytest.mark.parametrize(("tool", "arguments"), DID, ids=[name for name, _ in DID])
async def test_what_themi_did_earlier_runs_its_own_tool(
    tool: str,
    arguments: dict,
    request: pytest.FixtureRequest,
    family: SeededFamily,
    fake_telegram: FakeTelegram,
) -> None:
    case = setup_case({"did": [tool, arguments]})
    await (await build(case, request, family, fake_telegram)).stop()


async def test_a_setup_tool_that_fails_says_so(
    request: pytest.FixtureRequest, family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    case = setup_case({"did": ["add_to_list", {"list": "nope", "items": ["x"], "under": ""}]})
    with pytest.raises(AssertionError, match="setup: add_to_list"):
        await build(case, request, family, fake_telegram)


async def test_the_other_steps(
    request: pytest.FixtureRequest, family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    case = setup_case(
        {"linked": "gmail"},
        {"linked": "spotify"},
        {"cookbook": True},
        {"web": {"words": "soup", "title": "Soup", "url": "https://s.example", "snippet": "hot"}},
        {"songs": [["Willow", 200]]},
        {"parcel": {"shop": "Chewy", "status": "out_for_delivery"}},
        {"inbox": [{"sender": "Music <m@example.com>", "subject": "Recital", "text": "At 6."}]},
    )
    assert fakes_for(case) == ["google", "gmail", "spotify", "gdocs", "search"]
    scenario = await build(case, request, family, fake_telegram)
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM emails") == 1
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM recipes") > 3
    await scenario.stop()


async def test_what_the_setup_did_isnt_scored(
    request: pytest.FixtureRequest,
    family: SeededFamily,
    fake_telegram: FakeTelegram,
    fake_ai: FakeAIServer,
) -> None:
    fake_ai.queue(gemini_text("Hello."))
    case = setup_case({"did": ["create_list", {"name": "Packing", "personal": False}]})
    scenario = Scenario(family, fake_telegram, real_models=True)
    outcome = await run_case(scenario, case, fake_gemini(fake_ai), built={})
    assert outcome.calls == [] and outcome.passed, outcome.problems


@pytest.mark.parametrize("case", [c for c in CASES.values() if c.rung is None], ids=lambda c: c.id)
async def test_every_case_can_be_set_up_and_has_its_tools(
    case: Case, request: pytest.FixtureRequest, family: SeededFamily, fake_telegram: FakeTelegram
) -> None:
    """A case whose household can't be built, or that names a tool it hasn't got, fails here
    and not in an opt-in run weeks later."""
    scenario = await build(case, request, family, fake_telegram)
    try:
        built = {s.name for s in scenario.app.services.tools.specs()}
        expected = {*case.expect, *case.expect_any} - (set() if not case.requires else built)
        assert expected <= built, sorted(expected - built)
        named = {*case.allow, *case.forbid, *case.args}
        assert named <= set(json.loads(GOLDEN_TOOLS.read_text())), "no such tool"
    finally:
        await scenario.stop()
