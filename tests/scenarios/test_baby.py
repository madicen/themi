"""KB1-KB9: the Baby stage, for two tired parents."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from html import unescape
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.fakes.gcal_api import FakeGcal
from tests.fakes.telegram_api import markup
from tests.fixtures.family import adults
from tests.fixtures.web import web_client
from tests.integration.test_wall_screen import words
from tests.scenarios.harness import Scenario
from tests.scenarios.test_day_summary import linked
from tests.scenarios.test_triage import ERIN
from themi import clock
from themi.accounts import Child
from themi.channels.outbox import Priority
from themi.standard.day_summary import DaySummaryPreferences
from themi.standard.morning import MorningMessage
from themi_home import keys
from themi_home.baby import BabyLogs, BabySettings
from themi_home.baby_doses import ChildMedicines
from themi_home.baby_handoff import Handoff
from themi_home.baby_nights import BabyShifts
from themi_home.baby_visits import BabyVisits

__all__ = ["linked"]

PACIFIC = ZoneInfo("America/Los_Angeles")
BORN = date(2026, 8, 14)


def at_pacific(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PACIFIC)


def baby_logs(scenario: Scenario) -> BabyLogs:
    found = scenario.app.services.maybe(keys.baby_logs)
    assert found is not None
    return found


def allie_as_a_baby(scenario: Scenario) -> Child:
    erin = scenario.member("Erin")
    allie = scenario.app.store.create_child(
        erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(scenario.app.store)
    )
    scenario.app.services.get(keys.children).turn_on(erin, allie.id, "baby")
    return allie


def result(scenario: Scenario) -> str:
    message = scenario.primary.requests[-1].messages[-1]
    return "\n".join(str(getattr(part, "content", part)) for part in message.content)


def log_args(**args: Any) -> dict[str, Any]:
    fields = ("child", "when", "amount", "side", "diaper", "medicine", "dose", "weight",
              "length", "note")  # fmt: skip
    return {"kind": args.pop("kind"), **{f: "" for f in fields}, "again": False, **args}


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
    bea = scenario.app.store.create_child(
        erin, "Beatrice", BORN, nickname="Bea", pronouns="she", guardians=adults(scenario.app.store)
    )
    scenario.app.services.get(keys.children).turn_on(erin, bea.id, "baby")
    scenario.primary.queue_tool_call("log_child", log_args(kind="diaper", diaper="wet"))
    scenario.primary.queue_text("")
    replies = await scenario.say("Erin", "wet diaper")
    assert replies[-1] == "Which one: Allie or Bea?"
    assert baby_logs(scenario).last(bea.id) is None


async def test_nothing_without_the_baby_stage(scenario: Scenario, afternoon: None) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.create_child(
        erin, "Alex", BORN, nickname="Allie", pronouns="she", guardians=adults(scenario.app.store)
    )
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


async def test_f93_the_same_three_buttons_every_time(scenario: Scenario, afternoon: None) -> None:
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
    # always the same three in the same places (F93), and a dose is never one tap
    assert buttons_to(scenario, "Erin") == ["🍼 Feed", "🧷 Diaper", "🌙 Nap", "↩️ Undo"]


async def test_a_tap_logs_now_as_the_tapper(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    scenario.primary.queue_tool_call(
        "log_child", log_args(kind="feed", amount="4oz", side="right", when="3:00")
    )
    await scenario.say("Erin", "fed 4oz on the right at 3")
    clock.freeze(datetime(2026, 12, 13, 18, 5, tzinfo=PACIFIC))
    assert (await scenario.tap("Erin", "🍼 Feed"))[-1] == "How much did she have?"
    replies = await scenario.tap("Erin", "4oz")
    assert replies[-1] == "Logged: 4oz at 6:05."
    last = baby_logs(scenario).last(allie.id, "feed")
    assert last is not None and last.details == {"amount": "4oz"}
    assert last.logged_by == scenario.member("Erin").id and last.at == clock.now()


async def test_f89_one_sleep_button_that_follows_her_state(
    scenario: Scenario, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    logs = baby_logs(scenario)
    labels = lambda: [b.label for b in logs.buttons(allie.id)][-1]  # noqa: E731
    says = lambda: logs.label(store.get_child(allie.id), logs.sleep_kind(allie.id))  # noqa: E731
    store = scenario.app.store
    logs.log(allie.id, "sleep", at=clock.now() - timedelta(minutes=35))
    assert (labels(), says()) == ("☀️ Up", "She's up")  # though no waking was ever logged
    logs.log(allie.id, "wake")
    assert (labels(), says()) == ("🌙 Nap", "Down for a nap")
    clock.freeze(datetime(2026, 12, 14, 3, 0, tzinfo=PACIFIC))
    assert (labels(), says()) == ("🌙 Down", "Down to sleep")  # no nap at 3 am
    logs.log(allie.id, "sleep")
    store.set_child_pronouns(scenario.member("Erin"), allie.id, "he")
    assert says() == "He's up"


async def test_f89_a_second_down_keeps_the_naps_start(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    logs = baby_logs(scenario)
    logs.log(allie.id, "wake", at=clock.now() - timedelta(hours=2))
    for name in ("Erin", "Husband"):  # each has a message with the buttons
        scenario.primary.queue_tool_call("log_child", log_args(kind="feed", amount="4oz"))
        await scenario.say(name, "fed 4oz")
    started = clock.now()
    assert (await scenario.tap("Erin", "🌙 Nap"))[-1] == "Logged: down at 3:30."
    clock.freeze(datetime(2026, 12, 13, 16, 5, tzinfo=PACIFIC))
    replies = await scenario.tap("Husband", "🌙 Nap")  # from before Erin's tap
    assert replies[-1] == "Allie's already down, since 3:30."
    assert "☀️ Up" in buttons_to(scenario, "Husband")
    assert logs.asleep(allie.id) == (True, started)
    assert (await scenario.tap("Husband", "☀️ Up"))[-1] == "Logged: up at 4:05."
    clock.freeze(datetime(2026, 12, 13, 16, 20, tzinfo=PACIFIC))
    assert (await scenario.tap("Erin", "☀️ Up"))[-1] == "Allie's already up, since 4:05."


# ----- F91: the amount picker and Undo -----------------------------------------------------


async def test_f91_the_amounts_are_the_usual_ones_and_a_step_either_side(
    scenario: Scenario, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    logs = baby_logs(scenario)

    def feeds(*amounts: str) -> list[str]:
        for amount in amounts:
            clock.advance(timedelta(minutes=1))
            logs.log(allie.id, "feed", {"amount": amount})
        return logs.amounts(allie.id)

    assert feeds("") == []  # nothing to pick from
    assert feeds("4oz") == ["3oz", "4oz", "5oz"]
    assert feeds("4 ounces") == ["3oz", "4oz", "5oz"]  # the same amount, said another way
    assert feeds("2.5oz", "6oz", "3oz") == ["2oz", "2.5oz", "3oz", "4oz", "6oz"]
    assert feeds("1oz") == ["0.5oz", "1oz", "1.5oz", "3oz", "6oz"]  # small steps when small
    assert feeds("60ml", "half a bottle") == ["1oz", "60ml", "half a bottle"]


async def test_f95_the_slider_starts_at_the_last_feed(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    logs = baby_logs(scenario)

    def starts(amount: str) -> float | None:
        clock.advance(timedelta(minutes=1))
        logs.log(allie.id, "feed", {"amount": amount})
        found = logs.slider(allie.id)
        return found.at if found else None

    assert starts("") is None  # nursing: one tap, as before
    assert starts("half a bottle") == 4  # an amount, but not one to start from
    assert starts("4.5oz") == 4.5
    assert starts("") == 4.5  # the last that had one
    assert [starts(a) for a in ("3.8oz", "10oz", "0.5oz", "92ml")] == [4, 8, 1, 90]  # KB14: in ml


async def test_f91_another_amount_in_chat_and_back(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    logs = baby_logs(scenario)
    logs.log(allie.id, "feed", {"amount": "4oz"}, at=clock.now() - timedelta(hours=3))
    scenario.primary.queue_tool_call("log_child", log_args(kind="diaper", diaper="wet"))
    await scenario.say("Erin", "wet diaper")
    await scenario.tap("Erin", "🍼 Feed")
    assert buttons_to(scenario, "Erin") == ["3oz", "4oz", "5oz", "No amount", "Back"]
    assert len(logs.between(allie.id, at_pacific(13, 0), at_pacific(14, 0))) == 2  # not yet
    assert (await scenario.tap("Erin", "5oz"))[-1] == "Logged: 5oz at 3:30."
    await scenario.tap("Erin", "🍼 Feed")
    await scenario.tap("Erin", "Back")  # nothing logged, and the buttons are back
    assert len(logs.between(allie.id, at_pacific(13, 0), at_pacific(14, 0))) == 3
    await scenario.tap("Erin", "🍼 Feed")
    assert (await scenario.tap("Erin", "No amount"))[-1] == "Logged: a feed at 3:30."


async def test_f92_a_diaper_asks_which(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    scenario.primary.queue_tool_call("log_child", log_args(kind="diaper", diaper="wet"))
    await scenario.say("Erin", "wet diaper")
    assert (await scenario.tap("Erin", "🧷 Diaper"))[-1] == "Wet, dirty or both?"
    assert buttons_to(scenario, "Erin") == ["Wet", "Dirty", "Both", "Back"]
    assert (await scenario.tap("Erin", "Dirty"))[-1] == "Logged: dirty diaper at 3:30."
    await scenario.tap("Erin", "🧷 Diaper")
    assert (await scenario.tap("Erin", "Both"))[-1] == "Logged: wet and dirty diaper at 3:30."
    last = baby_logs(scenario).last(allie.id, "diaper")
    assert last is not None and last.details == {"diaper": "both"}


async def test_f91_undo_removes_that_log_and_only_once(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    logs = baby_logs(scenario)
    down = clock.now() - timedelta(minutes=35)
    logs.log(allie.id, "sleep", at=down)
    scenario.primary.queue_tool_call("log_child", log_args(kind="wake"))
    await scenario.say("Erin", "she's up")
    assert logs.asleep(allie.id) == (False, clock.now())
    assert (await scenario.tap("Erin", "↩️ Undo"))[-1] == "Removed: up at 3:30."
    assert logs.asleep(allie.id) == (True, down)
    assert buttons_to(scenario, "Erin") == ["🍼 Feed", "🧷 Diaper", "☀️ Up"]  # no Undo of an Undo


async def test_f91_an_old_undo_never_takes_a_newer_log(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    logs = baby_logs(scenario)
    scenario.primary.queue_tool_call("log_child", log_args(kind="feed", amount="4oz"))
    await scenario.say("Erin", "fed 4oz")
    first = logs.last(allie.id, "feed")
    assert first is not None and logs.undo(allie.id, first.key) is not None  # on the wall
    clock.advance(timedelta(minutes=2))
    newer = logs.log(allie.id, "diaper", {"diaper": "wet"})
    assert newer.id == first.id  # SQLite gives the number out again
    assert (await scenario.tap("Erin", "↩️ Undo"))[-1] == "That one's already gone."
    assert logs.last(allie.id, "diaper") is not None


async def test_f91_a_dose_has_no_undo(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    scenario.primary.queue_tool_call(
        "log_child", log_args(kind="dose", medicine="Tylenol", dose="2.5ml")
    )
    await scenario.say("Erin", "gave her Tylenol 2.5ml")
    assert "↩️ Undo" not in buttons_to(scenario, "Erin")
    logs = baby_logs(scenario)
    dose = logs.last(allie.id, "dose")
    assert dose is not None and logs.undo(allie.id, dose.key) is None
    assert logs.last(allie.id, "dose") is not None


# ----- KB3: night shifts ------------------------------------------------------------------


def shifts(scenario: Scenario) -> BabyShifts:
    found = scenario.app.services.maybe(keys.baby_shifts)
    assert found is not None
    return found


async def shift(scenario: Scenario, who_says: str, said: str, **args: str) -> str:
    call = {"action": args.get("action", "on"), "who": args.get("who", ""),
            "night": args.get("night", "tonight")}  # fmt: skip
    scenario.primary.queue_tool_call("baby_shift", call)
    scenario.primary.queue_text("Noted.")
    await scenario.say(who_says, said)
    return result(scenario)


async def test_a_shift_is_set_and_read(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    assert await shift(scenario, "Erin", "I'm on tonight") == "You're on tonight."
    assert await shift(scenario, "Husband", "who's on tonight?", action="ask") == (
        "Erin is on tonight."
    )
    said = await shift(scenario, "Husband", "let's alternate nights, me first", action="alternate")
    assert said == "Alternating nights: you tonight, Erin tomorrow, and so on."
    today = date(2026, 12, 13)
    on = [shifts(scenario).on_shift(today + timedelta(days=n)) for n in range(3)]
    assert [m.name if m else None for m in on] == ["Husband", "Erin", "Husband"]
    assert await shift(scenario, "Erin", "I'll take tomorrow", night="tomorrow") == (
        "You're on tomorrow night."
    )


async def test_at_night_whats_about_her_waits_for_the_parent_off_shift(
    scenario: Scenario, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    shifts(scenario).set(erin, erin, date(2026, 12, 13))
    clock.freeze(datetime(2026, 12, 14, 2, 0, tzinfo=PACIFIC))
    results = await shifts(scenario).tell_guardians(
        allie.id, "Allie's medicine is due.", priority=Priority.NORMAL, kind="baby_dose"
    )
    by_name = dict(
        zip([g.name for g in scenario.app.store.guardians(allie.id)], results, strict=True)
    )
    morning = datetime(2026, 12, 14, 7, 0, tzinfo=PACIFIC)
    held = by_name["Husband"].send_after
    assert held is not None and held >= morning  # then his quiet hours, as usual
    assert shifts(scenario).held_until(erin) is None
    assert shifts(scenario).held_until(husband) == morning
    clock.freeze(datetime(2026, 12, 14, 10, 0, tzinfo=PACIFIC))  # daytime: nobody waits
    assert shifts(scenario).held_until(husband) is None


def signals(scenario: Scenario, name: str) -> list[tuple[str, float]]:
    rows = scenario.app.store.db.query(
        "SELECT source, value FROM energy_signals WHERE member_id = ? AND source LIKE 'child.%' "
        "ORDER BY id",
        (scenario.member(name).id,),
    )
    return [(r["source"], round(r["value"], 2)) for r in rows]


async def a_broken_night(scenario: Scenario) -> None:
    allie = allie_as_a_baby(scenario)
    erin = scenario.member("Erin")
    logs = baby_logs(scenario)
    shifts(scenario).set(erin, erin, date(2026, 12, 13))
    for hour, minute, kind in [(20, 30, "sleep"), (26, 0, "wake"), (26, 40, "sleep")]:
        at = datetime(2026, 12, 13, tzinfo=PACIFIC) + timedelta(hours=hour, minutes=minute)
        logs.log(allie.id, kind, at=at, by=erin)
    clock.freeze(datetime(2026, 12, 14, 7, 30, tzinfo=PACIFIC))
    await shifts(scenario).push_ended_night()
    await shifts(scenario).push_ended_night()  # once a night


async def test_the_night_is_pushed_for_the_parent_on_shift(
    scenario: Scenario, afternoon: None
) -> None:
    await a_broken_night(scenario)
    assert shifts(scenario).broken(date(2026, 12, 13)) == (1, 40)
    assert signals(scenario, "Erin") == [("child.shift", -1.0), ("child.night", -1.17)]
    assert signals(scenario, "Husband") == []


async def test_nothing_is_pushed_with_the_switches_off(scenario: Scenario, afternoon: None) -> None:
    erin = scenario.member("Erin")
    scenario.app.store.update_settings(
        erin, erin.id, tracking={"child_night": False, "child_shift": False}
    )
    await a_broken_night(scenario)
    assert signals(scenario, "Erin") == []


async def test_no_shift_text_says_anything_about_tiredness(
    scenario: Scenario, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    said = [
        await shift(scenario, "Erin", "I'm on tonight"),
        await shift(scenario, "Husband", "who's on?", action="ask"),
        await shift(scenario, "Husband", "alternate nights", action="alternate"),
    ]
    for text in said:
        assert not re.search(r"tired|energy|capacity|score|\d", text), text


# ----- KB4: the morning handoff -----------------------------------------------------------


async def a_night_with_erin_on(scenario: Scenario) -> None:
    """Erin is on; Husband (up at 7) takes over at 7 while Erin (up at 8) sleeps in."""
    allie = allie_as_a_baby(scenario)
    erin, husband = scenario.member("Erin"), scenario.member("Husband")
    shifts(scenario).set(erin, erin, date(2026, 12, 13))
    logs = baby_logs(scenario)
    evening = datetime(2026, 12, 13, tzinfo=PACIFIC)
    for hour, minute, kind, details, by in [
        (20, 30, "sleep", {}, erin),
        (23, 50, "wake", {}, erin),
        (23, 55, "feed", {"amount": "4oz", "side": "left"}, erin),
        (24, 20, "sleep", {}, erin),
        (26, 10, "dose", {"medicine": "Tylenol", "dose": "2.5ml"}, erin),
        (27, 0, "wake", {}, erin),
        (27, 30, "sleep", {}, erin),
        (29, 40, "wake", {}, erin),
        (29, 45, "feed", {"amount": "3oz", "side": "right"}, erin),
        (30, 10, "sleep", {}, erin),
        (31, 20, "wake", {}, husband),
        (31, 25, "note", {"text": "a bit congested"}, husband),
        (31, 40, "feed", {"amount": "4oz"}, husband),
    ]:
        at = evening + timedelta(hours=hour, minutes=minute)
        logs.log(allie.id, kind, details, at=at, by=by)


OFF_SHIFT_HANDOFF = """Allie overnight:
- Last feed: 4oz at 7:40 (Husband).
- 3 wakings, up 1 hour 30 minutes in all.
- Given: Tylenol 2.5ml at 2:10 (Erin).
- To watch: a bit congested (7:25, Husband)."""

ON_SHIFT_HANDOFF = """Allie since 7:00:
- Last feed: 4oz at 7:40 (Husband).
- To watch: a bit congested (7:25, Husband)."""


async def test_the_handoff_for_each_parent(scenario: Scenario, afternoon: None) -> None:
    await a_night_with_erin_on(scenario)
    clock.freeze(datetime(2026, 12, 14, 8, 0, tzinfo=PACIFIC))
    handoff = scenario.app.services.get(Handoff)
    day = date(2026, 12, 14)
    assert handoff.block(scenario.member("Husband"), day) == OFF_SHIFT_HANDOFF
    assert handoff.block(scenario.member("Erin"), day) == ON_SHIFT_HANDOFF


async def test_the_handoff_inside_the_morning_message_and_on_its_own(
    scenario: Scenario, afternoon: None
) -> None:
    await a_night_with_erin_on(scenario)
    erin = scenario.member("Erin")
    scenario.app.store.save_preferences(
        erin, erin.id, DaySummaryPreferences, morning_summary="08:00"
    )
    clock.freeze(datetime(2026, 12, 14, 8, 5, tzinfo=PACIFIC))
    handoff = scenario.app.services.get(Handoff)
    await handoff.send_due()
    await handoff.send_due()  # once a day
    assert scenario.inbox("Husband")[-1:] == [OFF_SHIFT_HANDOFF]  # no morning message: its own
    assert not any("Allie" in text for text in scenario.inbox("Erin"))
    morning = scenario.app.services.get(MorningMessage)
    assert morning.text(scenario.member("Erin"), date(2026, 12, 14)).endswith(
        "\n\n" + ON_SHIFT_HANDOFF
    )


# ----- KB5: her medicines -----------------------------------------------------------------


async def save_amoxicillin(scenario: Scenario) -> str:
    scenario.primary.queue_tool_call(
        "child_medicine",
        {"child": "", "action": "save", "medicine": "Amoxicillin", "dose": "5ml",
         "every_hours": 0, "times": ["08:00", "20:00"], "days": 10},
    )  # fmt: skip
    scenario.primary.queue_text("Saved.")
    await scenario.say("Erin", "the doctor said amoxicillin 5ml at 8 and 8 for 10 days")
    return result(scenario)


DOSE_AMOUNT = re.compile(r"\d+(?:\.\d+)?\s*(?:ml|mg|oz|drops?)\b", re.IGNORECASE)


def no_dose_of_its_own(texts: list[str], saved: set[str]) -> None:
    """Every amount Themi said is one the parents saved or logged."""
    for text in texts:
        for amount in DOSE_AMOUNT.findall(text):
            assert amount.replace(" ", "") in saved, text


async def test_reminders_reach_both_guardians(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    said = await save_amoxicillin(scenario)
    assert said == (
        "Saved for Allie: Amoxicillin, 5ml, at 8am and 8pm, until Tue Dec 22, as the doctor "
        "said. Reminders go to both of you."
    )
    medicines = scenario.app.services.get(ChildMedicines)
    clock.freeze(datetime(2026, 12, 14, 8, 2, tzinfo=PACIFIC))
    await medicines.remind_due()
    await medicines.remind_due()  # once
    reminder = "Allie: Amoxicillin, 5ml, as saved from the doctor. Given already, or later?"
    assert scenario.inbox("Erin")[-1] == reminder
    assert scenario.inbox("Husband")[-1] == reminder
    assert scenario.inbox("Husband").count(reminder) == 1
    assert scenario.last_buttons("Husband") == ["Given", "Not sure", "Later"]
    assert (await scenario.tap("Husband", "Given"))[-1] == "Logged: Amoxicillin 5ml at 8:02."
    # Erin taps hers a minute later: given already, so it isn't logged twice
    clock.freeze(datetime(2026, 12, 14, 8, 3, tzinfo=PACIFIC))
    (answer,) = await scenario.tap("Erin", "Given")
    assert answer.startswith("Allie had Amoxicillin at 8:02, given by Husband")
    assert answer.endswith("Not logged again.")
    assert len([d for d in baby_logs(scenario).between(
        scenario.app.store.list_children()[0].id, clock.now() - timedelta(hours=1), clock.now()
    ) if d.kind == "dose"]) == 1  # fmt: skip
    no_dose_of_its_own(scenario.inbox("Erin") + scenario.inbox("Husband"), {"5ml"})


async def test_at_night_the_reminder_goes_to_the_parent_on_shift(
    scenario: Scenario, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    erin = scenario.member("Erin")
    await save_amoxicillin(scenario)
    shifts(scenario).set(erin, erin, date(2026, 12, 13))
    clock.freeze(datetime(2026, 12, 13, 20, 1, tzinfo=PACIFIC))  # in Erin's quiet hours too
    await scenario.app.services.get(ChildMedicines).remind_due()
    assert scenario.inbox("Erin")[-1].startswith("Allie: Amoxicillin")
    assert not any("Amoxicillin, 5ml" in t for t in scenario.inbox("Husband"))
    (answer,) = await scenario.tap("Erin", "Not sure")
    assert answer.startswith("Not sure is okay.") and "Nothing is logged." in answer
    assert baby_logs(scenario).last(scenario.app.store.list_children()[0].id, "dose") is None


async def test_a_second_dose_inside_the_interval_asks_first(
    scenario: Scenario, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    scenario.primary.queue_tool_call(
        "child_medicine",
        {"child": "", "action": "save", "medicine": "Tylenol", "dose": "2.5ml",
         "every_hours": 6, "times": [], "days": 0},
    )  # fmt: skip
    scenario.primary.queue_text("Saved.")
    await scenario.say("Erin", "Tylenol 2.5ml every 6 hours as needed, the doctor said")
    scenario.primary.queue_tool_call(
        "log_child", log_args(kind="dose", medicine="Tylenol", dose="2.5ml", when="2:10")
    )
    assert (await scenario.say("Erin", "gave her tylenol at 2:10"))[-1] == (
        "Logged: Tylenol 2.5ml at 2:10."
    )
    scenario.primary.queue_tool_call(
        "log_child", log_args(kind="dose", medicine="infant Tylenol", dose="2.5ml")
    )
    scenario.primary.queue_text("")
    (asked,) = await scenario.say("Husband", "gave her infant tylenol")
    assert asked == (
        "Allie had Tylenol at 2:10, given by Erin (1 hour 20 minutes before this one). Her "
        "saved instructions say every 6 hours. Log another dose anyway?"
    )
    assert len([d for d in baby_logs(scenario).between(
        allie.id, clock.now() - timedelta(hours=3), clock.now() + timedelta(seconds=1)
    ) if d.kind == "dose"]) == 1  # fmt: skip
    scenario.primary.queue_tool_call(
        "log_child",
        log_args(kind="dose", medicine="infant Tylenol", dose="2.5ml", again=True),
    )
    assert (await scenario.say("Husband", "yes, log it"))[-1].startswith("Logged: infant Tylenol")
    handoff = scenario.app.services.get(Handoff)
    assert handoff.next_due[0](allie, clock.now()) == "Next: Tylenol not before 9:30."
    no_dose_of_its_own(scenario.inbox("Erin") + scenario.inbox("Husband"), {"2.5ml"})


# ----- KB6: checkups, vaccines and growth -------------------------------------------------


def local(day: int, hour: int, minute: int = 0) -> str:
    return datetime(2026, 12, day, hour, minute, tzinfo=PACIFIC).isoformat()


async def checkup_on_the_calendar(scenario: Scenario, gcal: FakeGcal) -> None:
    gcal.add_event(ERIN, local(15, 10), local(15, 11), summary="Allie 4-month well-baby visit",
                   location="Bayside Pediatrics")  # fmt: skip
    gcal.add_event(ERIN, local(15, 14), local(15, 15), summary="Erin doctor appointment")
    gcal.add_event(ERIN, local(16, 9), local(16, 10), summary="Dentist")
    gcal.add_event(ERIN, local(22, 9), local(22, 9, 30), summary="Flu shot - Allie")
    await scenario.run_periodic("calendar.busy")


async def checkup(scenario: Scenario, who: str, said: str, action: str, question: str = "") -> str:
    scenario.primary.queue_tool_call(
        "child_checkup", {"child": "", "action": action, "question": question}
    )
    if action == "ask":  # F101b: the tool's own line is the whole answer
        return "\n".join(await scenario.say(who, said))
    scenario.primary.queue_text("Noted.")
    await scenario.say(who, said)
    return result(scenario)


async def test_a_visit_is_found_from_an_event(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    await checkup_on_the_calendar(scenario, linked)
    visits = scenario.app.services.get(BabyVisits)
    assert [v.title for v in visits.visits(allie)] == [
        "Allie 4-month well-baby visit",
        "Flu shot - Allie",
    ]


@pytest.mark.parametrize(
    ("title", "hers"),
    [
        ("Britney vaccines / eye cyst", False),  # the cat's, on the Pi (18 Dec)
        ("Merlin's shots", False),
        ("Flu shot", False),  # anyone's
        ("Allie vaccines", True),
        ("Vaccines", True),
        ("2-month shots, 2 pm", True),
        ("Pediatrician", True),
        ("4-month well-baby", True),
    ],
)
async def test_a_pets_vaccines_arent_the_babys_visit(
    scenario: Scenario, afternoon: None, title: str, hers: bool
) -> None:
    allie = allie_as_a_baby(scenario)
    visits = scenario.app.services.get(BabyVisits)
    assert visits.is_hers(allie, title, visits.logs.babies()) is hers


async def test_nothing_is_said_of_a_pets_visit(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    linked.add_event(ERIN, local(15, 14), local(15, 15), summary="Britney vaccines / eye cyst")
    await scenario.run_periodic("calendar.busy")
    assert await checkup(scenario, "Erin", "when's her next checkup?", "next") == (
        "No visit for Allie is on the calendar. No questions yet."
    )
    await checkup(scenario, "Erin", "ask about her rash", "ask", "her rash")
    block = scenario.app.services.get(BabyVisits).morning_block(
        scenario.member("Erin"), date(2026, 12, 15)
    )
    assert block is None


async def test_bug_343_a_thing_to_ask_at_their_own_event_isnt_for_the_babys_visit(
    scenario: Scenario, linked: FakeGcal, afternoon: None
) -> None:
    allie_as_a_baby(scenario)
    await checkup_on_the_calendar(scenario, linked)
    for day in (14, 15, 16):
        linked.add_event(ERIN, local(day, 9, 30), local(day, 15, 30), summary="Pottery PHP")
    await scenario.run_periodic("calendar.busy")
    scenario.primary.queue_tool_call(
        "child_checkup", {"child": "Allie", "action": "ask", "question": "a glaze list"}
    )
    scenario.primary.queue_tool_call(
        "add_reminder",
        {"text": "Ask about kiln times and a glaze list", "date": "2026-12-14", "time": "",
         "at_event": "php"},
    )  # fmt: skip
    scenario.primary.queue_text("Set.")
    await scenario.say(
        "Erin", "Tomorrow at php, remind me to ask about kiln times and getting a glaze list"
    )
    assert "Mon 14 Dec, 9:30 am" in result(scenario)
    assert not scenario.app.db.query("SELECT 1 FROM child_visit_questions")
    rows = scenario.app.db.query(
        "SELECT member_id, text, send_after FROM outbox WHERE kind = 'reminder'"
    )
    assert [(r["member_id"], r["text"]) for r in rows] == [
        (scenario.member("Erin").id, "Reminder: Ask about kiln times and a glaze list")
    ]
    assert datetime.fromisoformat(rows[0]["send_after"]) == datetime.fromisoformat(local(14, 9, 30))
    assert not any("glaze" in text for text in scenario.inbox("Husband"))


async def test_the_questions_list(scenario: Scenario, linked: FakeGcal, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    await checkup_on_the_calendar(scenario, linked)
    assert await checkup(scenario, "Erin", "ask about her rash", "ask", "her rash") == (
        "Added to Allie's questions for Allie 4-month well-baby visit at 10am (Tue Dec 15)."
    )
    await checkup(scenario, "Husband", "and whether she can have water", "ask", "water yet?")
    assert await checkup(scenario, "Erin", "what did we want to ask?", "next") == (
        "Allie's next visit: Allie 4-month well-baby visit at 10am (Tue Dec 15). Questions to "
        "ask: her rash; water yet?."
    )
    clock.freeze(datetime(2026, 12, 15, 8, 0, tzinfo=PACIFIC))
    block = scenario.app.services.get(BabyVisits).morning_block(
        scenario.member("Erin"), date(2026, 12, 15)
    )
    assert block == (
        "Allie today: Allie 4-month well-baby visit at 10am.\n"
        "Questions to ask:\n- her rash\n- water yet?"
    )
    clock.freeze(datetime(2026, 12, 15, 12, 0, tzinfo=PACIFIC))
    assert await checkup(scenario, "Erin", "done with the checkup", "clear") == (
        "Cleared 2 question(s) for Allie."
    )


async def test_growth_is_read_back_plainly(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    logs, erin = baby_logs(scenario), scenario.member("Erin")
    logs.log(allie.id, "growth", {"weight": "10 lb 2 oz", "length": "21.5 in"},
             at=datetime(2026, 10, 14, 10, tzinfo=PACIFIC), by=erin)  # fmt: skip
    scenario.primary.queue_tool_call(
        "log_child", log_args(kind="growth", weight="12 lb 4 oz", length="23 in")
    )
    assert (await scenario.say("Erin", "she's 12 lb 4 oz and 23 inches"))[-1] == (
        "Logged: 12 lb 4 oz, 23 in at 3:30."
    )
    scenario.primary.queue_tool_call("child_last", {"child": "", "what": "growth"})
    scenario.primary.queue_text("12 lb 4 oz and 23 in.")
    await scenario.say("Husband", "how big is she now?")
    assert result(scenario).endswith(
        "Allie's growth: Dec 13: 12 lb 4 oz, 23 in; Oct 14: 10 lb 2 oz, 21.5 in."
    )
    assert "percentile" not in result(scenario)


# ----- KB8: supplies ----------------------------------------------------------------------


def an_order(scenario: Scenario, when: datetime, *names: str, current: bool = False) -> None:
    pantry = scenario.app.services.get(keys.pantry)
    pantry.order_purchases(
        [(n, "1", 999) for n in names], when, vendor="Safeway", email_ids=[], current=current
    )


async def test_supplies_are_learned_from_orders(scenario: Scenario, afternoon: None) -> None:
    an_order(scenario, clock.now() - timedelta(days=30), "diapers")  # before she's a baby
    pantry = scenario.app.services.get(keys.pantry)
    assert "diapers" not in pantry.staple_names()
    allie_as_a_baby(scenario)
    an_order(scenario, clock.now(), "diapers", "baby wipes", "disinfecting wipes", "bananas",
             "Formula 409", "Similac infant formula", current=True)  # fmt: skip
    staples = pantry.staple_names()
    assert {"diapers", "baby wipes"} <= staples
    assert any("similac" in s for s in staples)
    assert not {"disinfecting wipes", "bananas"} & staples
    assert not any("409" in s for s in staples)
    assert not any("allie" in s.lower() for s in staples)  # only the items


async def test_added_before_they_run_out(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    for weeks_ago in (3, 2, 1):
        an_order(scenario, clock.now() - timedelta(weeks=weeks_ago), "diapers", current=True)
    pantry = scenario.app.services.get(keys.pantry)
    assert "diapers" in pantry.staple_names()
    clock.advance(timedelta(days=1))  # a week since the last: the usual gap
    assert await pantry.predict() >= 1
    item = pantry.item("diapers")
    assert item is not None and item.status == "low"
    groceries = pantry.groceries
    assert "diapers" in groceries.awaiting_approval() or groceries.is_needed("diapers")


# ----- KB9: the sitter card ---------------------------------------------------------------


async def a_sitter_card(scenario: Scenario, *, allow_logs: bool = False) -> str:
    scenario.primary.queue_tool_call(
        "sitter_card",
        {"child": "", "action": "make", "sitter": "Mom", "until": "11pm",
         "allow_logs": allow_logs},
    )  # fmt: skip
    scenario.primary.queue_text("Here it is.")
    await scenario.say("Erin", "make a sitter card for Mom until 11")
    said = result(scenario)
    found = re.search(r"/sitter/([A-Za-z0-9_-]+)", said)
    assert found is not None, said
    assert "until 11:00 pm" in said and said.endswith("It stops working then." + (
        " They can log feeds, diapers and sleep on it." if allow_logs else ""
    ))  # fmt: skip
    return found.group(1)


def baby_settings(scenario: Scenario) -> None:
    scenario.app.store.save_household(
        scenario.member("Erin"),
        BabySettings,
        sitter_routine=("7:00 Bottle, 4 to 5oz, warmed", "7:30 Bed, white noise on"),
        allergies="No known allergies",
        contacts=("Erin (555) 010-2231",),
    )


async def test_the_sitter_card_shows_today_only(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    baby_settings(scenario)
    logs, erin = baby_logs(scenario), scenario.member("Erin")
    logs.log(allie.id, "feed", {"amount": "3oz"}, at=at_pacific(12, 20, 0), by=erin)  # yesterday
    logs.log(allie.id, "growth", {"weight": "12 lb"}, at=at_pacific(13, 9, 0), by=erin)
    logs.log(allie.id, "sleep", at=at_pacific(13, 13, 0), by=erin)
    logs.log(allie.id, "wake", at=at_pacific(13, 14, 10), by=erin)
    logs.log(allie.id, "feed", {"amount": "4oz"}, at=at_pacific(13, 14, 30), by=erin)
    token = await a_sitter_card(scenario)
    async with web_client(scenario) as client:  # not signed in: the link is the key
        page = await client.get(f"/sitter/{token}")
    assert page.status_code == 200
    text = words(page.text)
    assert "Looking after Allie" in text and "For Mom, until 11:00 pm" in text
    assert "Fed 2:30 pm, 4oz" in text and "Napped 1:00 to 2:10 pm" in text
    assert "Allergies: No known allergies" in text and "7:00 Bottle, 4 to 5oz, warmed" in text
    assert "Erin (555) 010-2231" in text and 'href="tel:5550102231"' in page.text
    assert "3oz" not in text and "12 lb" not in text  # no history before today, no growth
    assert "<form" not in page.text  # read-only without logs allowed


async def test_the_link_expires(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    token = await a_sitter_card(scenario)
    clock.freeze(datetime(2026, 12, 13, 23, 1, tzinfo=PACIFIC))
    async with web_client(scenario) as client:
        page = await client.get(f"/sitter/{token}")
        nothing = await client.get("/sitter/not-a-real-token-at-all-123")
    assert page.status_code == 410 and "This card has ended" in page.text
    assert nothing.status_code == 410


async def test_a_sitter_log_is_marked_as_the_sitters(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    token = await a_sitter_card(scenario, allow_logs=True)
    async with web_client(scenario) as client:
        await client.post(f"/sitter/{token}/log", data={"kind": "feed"})
        await client.post(f"/sitter/{token}/log", data={"kind": "dose"})  # not a sitter's
        page = await client.get(f"/sitter/{token}")
    fed = baby_logs(scenario).last(allie.id, "feed")
    assert fed is not None and fed.by_name == "Mom (sitter)" and fed.logged_by is None
    assert baby_logs(scenario).last(allie.id, "dose") is None
    assert "Fed 3:30 pm" in words(page.text)


async def test_f90_the_sitters_sleep_button_follows_her_state(
    scenario: Scenario, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    logs, erin = baby_logs(scenario), scenario.member("Erin")
    token = await a_sitter_card(scenario, allow_logs=True)
    async with web_client(scenario) as client:

        async def buttons() -> list[str]:
            page = (await client.get(f"/sitter/{token}")).text
            found = re.findall(r'class="wall-baby-b[^"]*">(.*?)</(?:button|a)>', page, re.S)
            return [unescape(words(b)) for b in found]

        async def tap(kind: str) -> None:
            await client.post(f"/sitter/{token}/log", data={"kind": kind})

        assert await buttons() == ["Feed", "Diaper", "Nap"]
        page = (await client.get(f"/sitter/{token}")).text
        assert page.count('class="wall-baby-b"') == 3  # none stands out
        await tap("sleep")
        assert await buttons() == ["Feed", "Diaper", "She's up"]
        clock.freeze(at_pacific(13, 16, 5))
        await tap("sleep")  # from a page opened before
        assert logs.asleep(allie.id) == (True, at_pacific(13, 15, 30))
        await tap("wake")
        clock.freeze(at_pacific(13, 16, 20))
        await tap("wake")
        assert logs.asleep(allie.id) == (False, at_pacific(13, 16, 5))
        clock.freeze(at_pacific(13, 20, 30))
        assert (await buttons())[-1] == "Down"
        await tap("sleep")
        scenario.app.store.set_child_pronouns(erin, allie.id, "he")
        assert (await buttons())[-1] == "He's up"


async def test_f91_the_sitter_picks_an_amount_and_undoes_only_their_own(
    scenario: Scenario, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    logs, erin = baby_logs(scenario), scenario.member("Erin")
    logs.log(allie.id, "feed", {"amount": "4oz"}, by=erin)
    token = await a_sitter_card(scenario, allow_logs=True)
    async with web_client(scenario) as client:
        page = (await client.get(f"/sitter/{token}")).text
        assert "Undo" not in page  # Erin's feed isn't theirs to remove
        asking = (await client.get(f"/sitter/{token}?ask=feed")).text
        assert re.search(r'name="ounces" min="1" max="8" step="0.5" value="4"', asking)  # F95
        assert "Log 4oz" in words(asking) and "baby-slider.js" in asking
        assert "No amount" in asking and "Nap" not in words(asking) and "Back" in asking
        clock.advance(timedelta(minutes=1))
        await client.post(f"/sitter/{token}/log", data={"kind": "feed", "ounces": "5"})
        fed = logs.last(allie.id, "feed")
        assert fed is not None and fed.details == {"amount": "5oz"}
        page = (await client.get(f"/sitter/{token}")).text
        assert "Undo 5oz feed" in page
        await client.post(f"/sitter/{token}/log", data={"undo": fed.key})
        fed = logs.last(allie.id, "feed")
        assert fed is not None and fed.details == {"amount": "4oz"}
        await client.post(f"/sitter/{token}/log", data={"undo": fed.key})  # not theirs
        assert logs.last(allie.id, "feed") is not None
        for never in ({"amount": "<b>lots</b>"}, {"ounces": "80"}, {"ounces": "lots"}):
            await client.post(f"/sitter/{token}/log", data={"kind": "feed", **never})
            fed = logs.last(allie.id, "feed")
            assert fed is not None and fed.details == {}  # only an amount that was offered


async def test_f92_the_sitter_says_which_diaper(scenario: Scenario, afternoon: None) -> None:
    allie = allie_as_a_baby(scenario)
    token = await a_sitter_card(scenario, allow_logs=True)
    async with web_client(scenario) as client:
        asking = (await client.get(f"/sitter/{token}?ask=diaper")).text
        assert "What kind?" in asking
        assert re.findall(r'name="diaper" value="(.*?)"', asking) == ["wet", "dirty", "both"]
        await client.post(f"/sitter/{token}/log", data={"kind": "diaper", "diaper": "dirty"})
        last = baby_logs(scenario).last(allie.id, "diaper")
        assert last is not None and last.details == {"diaper": "dirty"}
        assert "Undo dirty diaper" in (await client.get(f"/sitter/{token}")).text
        nothing = (await client.get(f"/sitter/{token}?ask=sleep")).text
        assert "Nap" in words(nothing)  # nothing to ask: the card as usual


async def test_kb12_a_dose_filled_in_before_a_logged_one_asks_too(
    scenario: Scenario, afternoon: None
) -> None:
    allie = allie_as_a_baby(scenario)
    medicines, erin = scenario.app.services.get(ChildMedicines), scenario.member("Erin")
    medicines.save(erin, allie.id, "Tylenol", "2.5ml", every_hours=6)
    now = clock.now()  # 3:30
    baby_logs(scenario).log(
        allie.id, "dose", {"medicine": "Tylenol"}, at=now - timedelta(minutes=30), by=erin
    )
    scenario.primary.queue_tool_call(
        "log_child", log_args(kind="dose", medicine="Tylenol", dose="2.5ml", when="1:00")
    )
    scenario.primary.queue_text("")
    (asked,) = await scenario.say("Husband", "I gave her tylenol at 1")
    assert asked == (
        "Allie had Tylenol at 3:00, given by Erin (2 hours after this one). Her saved "
        "instructions say every 6 hours. Log another dose anyway?"
    )
    # nearest first, on either side; past the interval it's fine
    assert medicines.too_soon(allie, "Tylenol", now - timedelta(hours=7)) is None
    # yesterday's reads right
    clock.freeze(now + timedelta(hours=10))
    baby_logs(scenario).log(allie.id, "dose", {"medicine": "Tylenol"}, at=now + timedelta(hours=7))
    said = medicines.too_soon(allie, "Tylenol", clock.now())
    assert said is not None and said.startswith("Allie had Tylenol yesterday at 10:30, logged on")


# ----- KB13: baths, and time away ----------------------------------------------------------


def away_args(action: str, **args: Any) -> dict[str, Any]:
    return {
        **{"child": "", "action": action, "place": "", "left": "", "back": "", "day": "today"},
        **{"slept_minutes": 0, "fed": 0, "wet": 0, "dirty": 0, "asleep": False},
        **args,
    }


async def away_said(s: Scenario, words: str, action: str, **args: Any) -> str:
    s.primary.queue_tool_call("child_away", away_args(action, **args))
    return (await s.say("Erin", words))[-1]


async def test_kb13_time_away_in_chat(scenario: Scenario, afternoon: None) -> None:
    allie, logs = allie_as_a_baby(scenario), baby_logs(scenario)
    said = await away_said(
        scenario, "she's been at my parents' since 1", "leave", place="my parents'", left="1pm"
    )
    assert said == "Logged: Allie away at my parents' since 1:00."
    assert scenario.last_buttons("Erin") == ["🍼 Feed", "🧷 Diaper", "🏠 Home", "↩️ Undo"]
    scenario.primary.queue_tool_call("child_last", {"child": "", "what": "sleep"})
    scenario.primary.queue_text("At your parents'.")
    await scenario.say("Husband", "how long has she been asleep?")
    assert result(scenario) == (
        "Allie has been away (my parents') since 1:00: nothing about her sleep is known since."
    )
    assert (await scenario.tap("Erin", "🏠 Home"))[-1] == "Logged: home at 3:30."
    assert logs.away(allie.id) is None
    clock.advance(timedelta(minutes=1))
    # told about afterwards, both times and what they said; Undo takes all of it back
    said = await away_said(
        scenario, "she was at daycare yesterday from 9 to 3:30, slept an hour", "was",
        place="daycare", left="9", back="3:30", day="yesterday", slept_minutes=60, dirty=1,
    )  # fmt: skip
    assert said == (
        "Logged: Allie away at daycare, yesterday at 9:00 to 3:30: slept about "
        "1 hour, 1 dirty diaper."
    )
    await scenario.tap("Erin", "↩️ Undo")
    assert logs.away(allie.id, clock.now() - timedelta(days=1)) is None
    assert logs.away(allie.id, clock.now() - timedelta(hours=1)) is not None  # today's is kept
    # a time away that's logged already isn't logged over
    scenario.primary.queue_tool_call(
        "child_away", away_args("was", left="2pm", back="3pm", place="daycare")
    )
    scenario.primary.queue_text("It's logged.")
    await scenario.say("Erin", "she was at daycare from 2 to 3")
    assert "is logged for Allie then already" in result(scenario)


async def test_kb13_a_bath_is_logged_and_asked_about(scenario: Scenario, afternoon: None) -> None:
    allie_as_a_baby(scenario)
    scenario.primary.queue_tool_call("log_child", log_args(kind="bath", when="at 3"))
    assert (await scenario.say("Erin", "she had a bath at 3"))[-1] == "Logged: a bath at 3:00."
    scenario.primary.queue_tool_call("child_last", {"child": "", "what": "bath"})
    scenario.primary.queue_text("At 3.")
    await scenario.say("Husband", "when was her last bath?")
    assert result(scenario).startswith("Last bath for Allie: a bath at 3:00")


@pytest.mark.parametrize(
    ("left", "back", "erins"),
    [
        (19.0, 33.0, []),  # the whole night: nobody was on
        (20.5, 32.0, []),  # as good as all of it
        # home at 1 am, up at 2: that waking's hers, and the one while she was away isn't
        (18.0, 25.0, [("child.shift", -1.0), ("child.night", -1.17)]),
    ],
)
async def test_kb13_a_night_away_isnt_a_parents_night(
    scenario: Scenario, afternoon: None, left: float, back: float, erins: list[tuple[str, float]]
) -> None:
    allie, logs = allie_as_a_baby(scenario), baby_logs(scenario)
    erin = scenario.member("Erin")
    shifts(scenario).set(erin, erin, date(2026, 12, 13))
    evening = datetime(2026, 12, 13, tzinfo=PACIFIC)
    logs.log(allie.id, "away", at=evening + timedelta(hours=left))
    logs.log(allie.id, "home", at=evening + timedelta(hours=back))
    # someone else was up with her
    for hours, kind in ((21, "sleep"), (22, "wake"), (22.5, "sleep")):
        logs.log(allie.id, kind, at=evening + timedelta(hours=hours), by_name="Grandma (sitter)")
    if back < 26:
        for hours, kind in ((25.2, "sleep"), (26, "wake"), (26 + 2 / 3, "sleep")):
            logs.log(allie.id, kind, at=evening + timedelta(hours=hours), by=erin)
    clock.freeze(datetime(2026, 12, 14, 9, 30, tzinfo=PACIFIC))
    await shifts(scenario).push_ended_night()
    assert signals(scenario, "Erin") == erins


# ----- KB14: however a baby is fed ---------------------------------------------------------


async def test_kb14_the_feed_button_in_chat_asks_what_fits(
    scenario: Scenario, afternoon: None
) -> None:
    allie, logs = allie_as_a_baby(scenario), baby_logs(scenario)
    logs.log(allie.id, "feed", {"side": "right"}, at=clock.now() - timedelta(hours=3))
    await logs.say_logged(scenario.member("Erin"), logs.log(allie.id, "diaper", {"diaper": "wet"}))
    assert (await scenario.tap("Erin", "🍼 Feed"))[-1] == "Which side?"
    assert scenario.last_buttons("Erin") == ["Left", "Right", "Both", "Back"]
    assert (await scenario.tap("Erin", "Left"))[-1] == "Logged: left side at 3:30."
    logs.log(allie.id, "feed", {"amount": "120ml"})
    assert (await scenario.tap("Erin", "🍼 Feed"))[-1] == "Bottle or side?"
    assert scenario.last_buttons("Erin") == [
        *("90ml", "120ml", "150ml", "Left", "Right", "Both sides", "Back")
    ]


async def test_kb14_the_sitter_is_asked_the_same(scenario: Scenario, afternoon: None) -> None:
    allie, logs = allie_as_a_baby(scenario), baby_logs(scenario)
    logs.log(allie.id, "feed", {"side": "left"})
    logs.log(allie.id, "feed", {"amount": "90ml"})
    token = await a_sitter_card(scenario, allow_logs=True)
    async with web_client(scenario) as client:
        asking = (await client.get(f"/sitter/{token}?ask=feed")).text
        assert "Bottle or side?" in asking and "Log 90ml" in words(asking)
        for sent, kept in (
            ({"ml": "110"}, {"amount": "110ml"}),
            ({"side": "right"}, {"side": "right"}),
            ({"ounces": "4"}, {}),  # not what it offered
            ({"ml": "111"}, {}),
        ):
            clock.advance(timedelta(minutes=1))
            await client.post(f"/sitter/{token}/log", data={"kind": "feed", **sent})
            fed = logs.last(allie.id, "feed")
            assert fed is not None and fed.details == kept


def a_day_of(scenario: Scenario) -> Child:
    allie, logs = allie_as_a_baby(scenario), baby_logs(scenario)
    logs.log(allie.id, "feed", {"amount": "4oz"}, at=at_pacific(13, 9))
    logs.log(allie.id, "sleep", at=at_pacific(13, 10))
    logs.log(allie.id, "wake", at=at_pacific(13, 11, 30))
    logs.log(allie.id, "feed", {"amount": "5oz"}, at=at_pacific(13, 13))
    return allie


async def test_kb16_her_day_and_week_come_as_pictures(scenario: Scenario, afternoon: None) -> None:
    a_day_of(scenario)
    scenario.primary.queue_tool_call("baby_picture", {"child": "", "which": "day", "day": "today"})
    replies = await scenario.say("Erin", "How's Allie's day been?")
    assert replies == ["Allie's Sunday so far: Slept 1 hr 30 min. Fed 2 times, 9oz in all."]
    assert len(scenario.pictures("Erin")) == 1 and not scenario.pictures("Husband")
    scenario.primary.queue_tool_call("baby_picture", {"child": "", "which": "week", "day": "today"})
    (said,) = await scenario.say("Erin", "Make me one for the pediatrician")
    assert said.startswith("Allie's week, December 7 to 13, 2026.")
    assert len(scenario.pictures("Erin")) == 2


async def test_kb16_words_alone_where_a_picture_cant_go(
    scenario: Scenario, afternoon: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_day_of(scenario)

    async def nothing(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(scenario.app.outbox, "send_photo", nothing)
    scenario.primary.queue_tool_call(
        "baby_picture", {"child": "", "which": "day", "day": "yesterday"}
    )
    replies = await scenario.say("Erin", "How was her day yesterday?")
    assert replies == ["Allie's Saturday: Nothing is logged for this day."]
    assert not scenario.pictures("Erin")


async def test_kb16_a_question_is_answered_from_the_same_numbers(
    scenario: Scenario, afternoon: None
) -> None:
    a_day_of(scenario)
    scenario.primary.queue_tool_call("child_days", {"child": "", "days": 1})
    scenario.primary.queue_text("An hour and a half, this morning.")
    await scenario.say("Erin", "What's the longest she's slept today?")
    said = result(scenario)
    assert "Longest sleep 1 hr 30 min." in said and "Longest between feeds 4 hr." in said
    assert "10:00" not in said  # what's worked out, never the rows


async def test_kb16_only_her_guardians_get_it(
    scenario: Scenario, afternoon: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_day_of(scenario)
    children = scenario.app.services.get(keys.children)
    monkeypatch.setattr(children, "can_act_for", lambda member, child: False)
    scenario.primary.queue_tool_call("baby_picture", {"child": "", "which": "day", "day": "today"})
    scenario.primary.queue_text("I can't.")
    await scenario.say("Husband", "How's Allie's day been?")
    assert "No child of theirs is in the Baby stage." in result(scenario)
    assert not scenario.pictures("Husband")
