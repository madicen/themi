"""P3: the offline router eval, over the eval cases with every tool the app has. Today's
word lists set the floor; a change that loses recall fails here."""

from __future__ import annotations

from dataclasses import replace

from tests.evals.routing import (
    KINDS,
    Routable,
    format_routing,
    load_routing_cases,
    route_case,
    route_cases,
    totals,
)
from tests.evals.scoring import Case, load_cases
from tests.fakes.cozyla import FakeCozyla
from tests.fakes.flights import FakeFlights
from tests.fakes.gcal_api import FakeGcal
from tests.fakes.gmail_api import FakeGmail
from tests.fakes.groups import GROUP_EXAMPLES, GROUPS, TOOL_GROUPS, choose_groups
from tests.fakes.ourgroceries import FakeOurGroceries
from tests.fakes.spotify import FakeSpotify
from tests.fakes.thinq import FakeThinq
from tests.fakes.travel import FakeTravel
from tests.scenarios.harness import Scenario

# choose_groups: 11/12 on 2026-10-29 (P3's Notes); 21/25 once P6 added the twins cases;
# 95/109 once P7a added the routing cases (74/84 of those; paraphrases miss most).
# F81c: 193/193 once the eval saw what the agent sees (Themi's reply before, the tools it
# ran, a session) and the settings, spending, calendar, lists, email and schedules words
# grew (161/182 before; 11 fresh cases for the new words).
BASELINE_RECALL = 193 / 193


def case(id: str, message: str, *expect: str, any_of: tuple[str, ...] = ()) -> Case:
    return Case(id=id, category="test", message=message, expect=expect, expect_any=any_of)


CASES = [
    case("core", "Remind me to call mum", "create_task"),
    case("pantry", "What can I make for dinner?", "suggest_meals"),
    case("lists", "Add sunscreen to the packing list", "add_to_list"),
    case("either", "Out of milk", any_of=("update_pantry", "add_to_list")),
]


async def test_a_router_that_sends_everything_offers_every_case(
    scenario: Scenario,
) -> None:
    routed = route_cases(scenario.app.services.tools, lambda _: set(GROUPS), CASES)
    t = totals(routed)
    assert (t.needing, t.offered) == (3, 3)
    # F33b: every group is in, so more_tools has nothing to offer and isn't sent
    assert t.tools_sent == len(scenario.app.services.tools.specs()) - 1


async def test_a_router_that_misses_a_group_is_scored_down(scenario: Scenario) -> None:
    routed = route_cases(scenario.app.services.tools, lambda _: {"lists"}, CASES)
    t = totals(routed)
    assert (t.needing, t.offered) == (3, 2)  # "either" passes on the list
    missed = {r.case.id: r.missing for r in routed if not r.offered}
    assert missed == {"pantry": ("suggest_meals",)}
    assert "missed pantry: suggest_meals" in format_routing(routed)
    core_only = route_cases(scenario.app.services.tools, lambda _: set(), CASES)
    # P6: add_to_list and update_pantry are twins of the core grocery tool, so they go too.
    assert {r.case.id for r in core_only if r.offered} == {"core", "lists", "either"}
    assert all(r.tools_sent < t.tools_sent for r in core_only)


async def test_cases_for_tools_not_built_are_left_out(scenario: Scenario) -> None:
    routed = route_cases(
        scenario.app.services.tools, lambda _: set(), [case("x", "hi", "not_a_tool")]
    )
    assert routed == []


async def test_the_word_lists_keep_their_recall(
    scenario: Scenario,
    fake_gmail: FakeGmail,
    fake_gcal: FakeGcal,
    fake_cozyla: FakeCozyla,
    fake_ourgroceries: FakeOurGroceries,
    fake_travel: FakeTravel,
) -> None:
    routed = route_cases(scenario.app.services.tools)
    print("\n" + format_routing(routed))  # make router-eval shows it
    t = totals(routed)
    assert t.needing > 0 and all(name in TOOL_GROUPS for r in routed for name in r.missing)
    assert t.recall >= BASELINE_RECALL


# ----- P7a: routing cases and group examples ------------------------------------------


def _key(text: str) -> str:
    return " ".join(text.lower().split()).strip(" ?.!")


async def test_the_routing_cases_load_and_name_built_tools(
    scenario: Scenario,
    fake_gmail: FakeGmail,
    fake_gcal: FakeGcal,
    fake_cozyla: FakeCozyla,
    fake_ourgroceries: FakeOurGroceries,
    fake_travel: FakeTravel,
    fake_spotify: FakeSpotify,
    fake_thinq: FakeThinq,  # FX5: fridge_control is built with the LG fridge
    fake_flights: FakeFlights,  # FL1: follow_flight and flight_time are built with AirLabs
    fake_santa: bool,  # SN1: where_is_santa is built with the module on
    fake_new_year: bool,  # NY1: when_ball_drops too
    fake_two_homes: bool,  # HH18: whose_days is built with the module on
) -> None:
    cases = load_routing_cases()
    # F80h: 24 multi messages and turns; FR1: 15 fridge cases; KB1, KG1: 4; F101: its reports' own
    assert 80 <= len(cases) <= 215
    assert len({c.id for c in cases}) == len(cases)
    assert {c.category for c in cases} == set(KINDS)
    built = {s.name for s in scenario.app.services.tools.specs()}
    for c in cases:
        assert c.needs or c.needs_any, c.id
        assert set((*c.needs, *c.needs_any)) <= built, c.id
    assert all(len(c.texts) == 2 for c in cases if c.category == "follow-up")


def test_every_group_has_examples_and_cases() -> None:
    assert set(GROUP_EXAMPLES) == set(GROUPS)
    for group, examples in GROUP_EXAMPLES.items():
        assert 10 <= len(examples) <= 20, group
        assert len({_key(e) for e in examples}) == len(examples), group
    needed = {
        TOOL_GROUPS[name]
        for c in load_routing_cases()
        for name in (*c.needs, *c.needs_any)
        if name in TOOL_GROUPS
    }
    assert needed == set(GROUPS)


def test_no_example_is_also_a_case() -> None:
    cases = {_key(t) for c in load_routing_cases() for t in c.texts}
    cases |= {_key(c.message) for c in load_cases()}
    examples = {_key(e) for examples in GROUP_EXAMPLES.values() for e in examples}
    assert not examples & cases


# ----- F81c: what the agent sees besides their words ---------------------------------------


async def test_a_session_the_tools_last_run_and_themis_reply_are_routed_with_the_words(
    scenario: Scenario, fake_gcal: FakeGcal
) -> None:
    registry = scenario.app.services.tools
    done = Routable("bd", "t", ("I'm done!",), ("end_body_double",))
    moved = Routable(
        "mimi",
        "t",
        ("Move it to a task and make it Mimi, not Meow Meow", "We need more Meow Meow food."),
        ("change_list_item",),
    )
    all_day = Routable(
        "allie", "t", ("Not all day, right before we pick up Allie",), ("change_calendar_event",)
    )
    assert not any(route_case(c, choose_groups, registry).offered for c in (done, moved, all_day))
    with_them = [
        replace(done, session=("body_double",)),
        replace(moved, after=("add_to_things_to_buy",)),
        replace(all_day, reply="On your calendar: Pick up ativan, Wed 21 Oct, all day."),
    ]
    assert all(route_case(c, choose_groups, registry).offered for c in with_them)


def test_a_word_starting_with_a_symbol_matches_after_a_space() -> None:
    """Every group's words follow a \\b, and "it came to $35" has none before the "$"."""
    assert "spending" in choose_groups(["Ordered sushi, it came to $35"])
    assert "spending" in choose_groups(["$35 for sushi"])
    assert "spending" not in choose_groups(["Is it worth it?"])
    assert "lists" not in choose_groups(["Unlisted"])  # a word still starts at a boundary


def test_a_case_is_routed_with_the_reply_before_it() -> None:
    """EV12: the threshold eval looks each case's scores up by what it's routed with."""
    followup = Routable("a", "multi", ("and at 5", "Piano at 4"), (), reply="On your calendar.")
    assert followup.routed == ("and at 5", "Piano at 4", "On your calendar.")
    assert Routable("b", "plain", ("Out of milk",), ()).routed == ("Out of milk",)
