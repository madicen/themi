"""KB1-KB9: the Baby stage, for two tired parents."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.telegram_api import markup
from tests.scenarios.harness import Scenario
from themi import clock
from themi.accounts import Child
from themi.core import keys
from themi_home.baby import BabyLogs

PACIFIC = ZoneInfo("America/Los_Angeles")
BORN = date(2026, 8, 14)


def baby_logs(scenario: Scenario) -> BabyLogs:
    found = scenario.app.services.maybe(keys.baby_logs)
    assert found is not None
    return found


def allie_as_a_baby(scenario: Scenario) -> Child:
    erin = scenario.member("Erin")
    allie = scenario.app.store.create_child(erin, "Alex", BORN, nickname="Allie")
    scenario.app.services.get(keys.children).turn_on(erin, allie.id, "baby")
    return allie


def result(scenario: Scenario) -> str:
    message = scenario.primary.requests[-1].messages[-1]
    return "\n".join(str(getattr(part, "content", part)) for part in message.content)


def log_args(**args: Any) -> dict[str, Any]:
    fields = ("child", "when", "amount", "side", "diaper", "medicine", "dose", "weight",
              "length", "note")  # fmt: skip
    return {"kind": args.pop("kind"), **{f: "" for f in fields}, **args}


@pytest.fixture
def afternoon() -> None:
    clock.freeze(datetime(2026, 12, 13, 15, 30, tzinfo=PACIFIC))


async def test_fed_then_when_did_she_last_eat(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    scenario.primary.queue_tool_call(
        "log_child", log_args(kind="feed", amount="4oz", when="20 minutes ago")
    )
    replies = await scenario.say("Erin", "fed 4oz 20 min ago")
    assert replies[-1] == "Logged: 4oz at 3:10."
    clock.freeze(datetime(2026, 12, 13, 16, 30, tzinfo=PACIFIC))
    scenario.primary.queue_tool_call("child_last", {"child": "", "what": "feed"})
    scenario.primary.queue_text("She last ate at 3:10, 4oz.")
    await scenario.say("Husband", "when did she last eat?")
    assert result(scenario).endswith(
        "Last feed for Allie: 4oz at 3:10 (1 hour 20 minutes ago, logged by Erin)."
    )


async def test_how_long_has_she_been_down(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    scenario.primary.queue_tool_call("log_child", log_args(kind="sleep", when="2:05"))
    assert (await scenario.say("Erin", "down for a nap at 2:05"))[-1] == "Logged: down at 2:05."
    scenario.primary.queue_tool_call("child_last", {"child": "Allie", "what": "sleep"})
    scenario.primary.queue_text("Asleep since 2:05.")
    await scenario.say("Husband", "how long has she been down?")
    assert "Allie has been asleep since 2:05 (1 hour 25 minutes)." in result(scenario)


async def test_two_babies_and_no_name_asks_which(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    erin = scenario.member("Erin")
    bea = scenario.app.store.create_child(erin, "Beatrice", BORN, nickname="Bea")
    scenario.app.services.get(keys.children).turn_on(erin, bea.id, "baby")
    scenario.primary.queue_tool_call("log_child", log_args(kind="diaper", diaper="wet"))
    scenario.primary.queue_text("")
    replies = await scenario.say("Erin", "wet diaper")
    assert replies[-1] == "Which one: Allie or Bea?"
    assert baby_logs(scenario).last(bea.id) is None


async def test_nothing_without_the_baby_stage(scenario: Scenario, afternoon: None) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.create_child(erin, "Alex", BORN, nickname="Allie")
    scenario.primary.queue_tool_call("log_child", log_args(kind="feed", amount="4oz"))
    scenario.primary.queue_text("The Baby stage isn't on for her.")
    await scenario.say("Erin", "fed 4oz")
    assert "Children page" in result(scenario)


def buttons_to(scenario: Scenario, name: str) -> list[str]:
    """The labels under the last message to `name`."""
    chat = scenario.member(name).telegram_user_id
    for params in reversed([p for _, p in scenario.telegram.calls_in_order("sendMessage")]):
        if int(params["chat_id"]) == chat:
            found = markup(params)
            return [b["text"] for row in found["inline_keyboard"] for b in row] if found else []
    return []


async def test_log_buttons_follow_the_last_four_kinds(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    logs, erin = baby_logs(scenario), scenario.member("Erin")
    for minutes, kind, details in [
        (90, "feed", {"amount": "4oz", "side": "left"}),
        (80, "diaper", {"diaper": "wet"}),
        (70, "sleep", {}),
        (40, "wake", {}),
        (30, "dose", {"medicine": "Tylenol", "dose": "2.5ml"}),
    ]:
        logs.log(allie.id, kind, details, at=clock.now() - timedelta(minutes=minutes), by=erin)
    scenario.primary.queue_tool_call("log_child", log_args(kind="diaper", diaper="dirty"))
    assert (await scenario.say("Erin", "dirty diaper"))[-1] == "Logged: dirty diaper at 3:30."
    # the latest of each kind, newest first; a dose is never one tap
    assert buttons_to(scenario, "Erin") == ["Dirty diaper", "Up", "Down", "Fed 4oz"]


async def test_a_tap_logs_now_as_the_tapper(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    scenario.primary.queue_tool_call(
        "log_child", log_args(kind="feed", amount="4oz", side="right", when="3:00")
    )
    await scenario.say("Erin", "fed 4oz on the right at 3")
    clock.freeze(datetime(2026, 12, 13, 18, 5, tzinfo=PACIFIC))
    replies = await scenario.tap("Erin", "Fed 4oz")
    assert replies[-1] == "Logged: 4oz at 6:05."
    last = baby_logs(scenario).last(allie.id, "feed")
    assert last is not None and last.details == {"amount": "4oz"}
    assert last.logged_by == scenario.member("Erin").id and last.at == clock.now()
