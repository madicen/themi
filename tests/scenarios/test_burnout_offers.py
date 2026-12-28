"""BO10: "Up for something?": one thing at a time, only when asked, the lightest first. Passing
one by, or Not now, leaves no trace. Wednesday 21 October 2026."""

from __future__ import annotations

from datetime import timedelta

from tests.scenarios.harness import Scenario
from tests.scenarios.test_burnout import turn_on
from tests.scenarios.test_focus import WED, board, task
from themi.channels.outbox import Priority
from themi.core import keys
from themi.standard import burnout_offers as up
from themi.standard.burnout import Burnout
from themi.standard.burnout_offers import ASKING, DONE, SHOWING, Offers
from themi.standard.repeat import parse


def offers(scenario: Scenario) -> Offers:
    burnout: Burnout = scenario.app.services.get(keys.burnout)
    return burnout.offers


def titles(scenario: Scenario) -> list[str]:
    return [t.title for t in offers(scenario).pool(scenario.member("Erin"))]


async def three(scenario: Scenario) -> None:
    await task(scenario, "Erin", "Sort the garage", None, effort=4)
    await task(scenario, "Erin", "Water the basil", None, effort=1)
    await task(scenario, "Erin", "Reply to Grandma", None, effort=2)


async def test_the_lightest_first_and_round_again(scenario: Scenario) -> None:
    await three(scenario)
    await turn_on(scenario)
    erin, up = scenario.member("Erin"), offers(scenario)
    card = up.card(erin)
    assert card is not None and card.task is None and card.sub == ASKING
    said = []
    for _ in range(4):
        shown = up.show(erin)
        assert shown is not None
        said.append(shown.title)
        card = up.card(erin)
        assert card is not None and card.task == shown and card.sub == SHOWING
    assert said == ["Water the basil", "Reply to Grandma", "Sort the garage", "Water the basil"]


async def test_what_is_never_offered(scenario: Scenario) -> None:
    db = scenario.app.db
    plain = await task(scenario, "Erin", "Process the mail", None, effort=3)
    pill = await task(scenario, "Erin", "Take my vitamins", None, effort=1)
    db.execute("UPDATE tasks SET medicine = 1 WHERE id = ?", (pill.id,))
    await task(scenario, "Husband", "Vacuum upstairs", None, effort=1)
    either = await task(scenario, "Erin", "Water the plants", None, effort=1)
    db.execute("UPDATE tasks SET either = 1, shared = 1 WHERE id = ?", (either.id,))
    later = await task(scenario, "Erin", "Clean the bathroom", WED + timedelta(days=3), effort=1)
    db.execute("UPDATE tasks SET times_per_week = 2 WHERE id = ?", (later.id,))
    hidden = await task(scenario, "Erin", "Check the email audit", None, effort=1)
    db.execute("UPDATE tasks SET off_displays = 1 WHERE id = ?", (hidden.id,))
    assert titles(scenario) == []  # not resting: nothing
    await turn_on(scenario)
    assert titles(scenario) == [plain.title]


async def test_not_now_leaves_no_trace(scenario: Scenario) -> None:
    await three(scenario)
    await turn_on(scenario)
    erin, up = scenario.member("Erin"), offers(scenario)
    up.show(erin)
    up.show(erin)
    up.not_now(erin)
    assert scenario.app.db.query("SELECT * FROM burnout_offers") == []
    card = up.card(erin)
    assert card is not None and card.task is None
    shown = up.show(erin)
    assert shown is not None and shown.title == "Water the basil"  # from the first again


async def test_done_shows_for_an_hour_then_it_asks_again(scenario: Scenario) -> None:
    await three(scenario)
    await turn_on(scenario)
    erin, up = scenario.member("Erin"), offers(scenario)
    shown = up.show(erin)
    assert shown is not None
    await board(scenario).complete(shown.id, erin)
    card = up.card(erin)
    assert card is not None and card.done and card.task is not None and card.sub == DONE
    again = up.show(erin)  # "Another, if you'd like"
    assert again is not None and again.title == "Reply to Grandma"
    up.not_now(erin)
    await board(scenario).complete(again.id, erin)
    await scenario.advance(minutes=61)
    card = up.card(erin)
    assert card is not None and card.task is None


async def test_undone_it_is_shown_again(scenario: Scenario) -> None:
    await three(scenario)
    await turn_on(scenario)
    erin, up = scenario.member("Erin"), offers(scenario)
    shown = up.show(erin)
    assert shown is not None
    await board(scenario).complete(shown.id, erin)
    await board(scenario).reopen(shown.id)
    card = up.card(erin)
    assert card is not None and card.task is not None and not card.done
    assert card.task.id == shown.id


async def test_no_card_with_nothing_or_once_it_is_off(scenario: Scenario) -> None:
    await turn_on(scenario)
    erin, up = scenario.member("Erin"), offers(scenario)
    assert up.card(erin) is None and up.show(erin) is None
    await three(scenario)
    assert up.card(erin) is not None
    up.show(erin)
    await scenario.app.services.get(keys.burnout).end(erin)  # easing back: no card
    assert up.card(erin) is None and up.show(erin) is None


async def test_the_next_day_starts_fresh(scenario: Scenario) -> None:
    await three(scenario)
    await turn_on(scenario)
    erin, up = scenario.member("Erin"), offers(scenario)
    up.show(erin)
    up.show(erin)
    await scenario.advance(hours=24)
    card = up.card(erin)
    assert card is not None and card.task is None
    shown = up.show(erin)
    assert shown is not None and shown.title == "Water the basil"


async def test_the_shield_leaves_its_words_alone(scenario: Scenario) -> None:
    for text in (up.TITLE, up.ASKING, up.SHOWING, up.DONE, up.SHOW, up.OTHER, up.NOT_NOW,
                 up.ANOTHER):  # fmt: skip
        await scenario.app.services.outbox.send(
            scenario.member("Erin"), text, priority=Priority.REPLY
        )
        assert scenario.inbox("Erin")[-1] == text


async def run_due(scenario: Scenario, phrase: str = "every Mon, Wed and Fri") -> int:
    """Erin's run, a check-in due today (Wednesday)."""
    erin = scenario.member("Erin")
    run = await board(scenario).create(
        erin, "Go for a run", "physical", 1, assignee=erin, check_in=True
    )
    await board(scenario).set_schedule(run.id, erin, repeat=parse(phrase, WED))
    assert board(scenario).get(run.id).due_on == WED
    return run.id


async def test_bug_372_a_ticked_run_isnt_shown_again(scenario: Scenario) -> None:
    """F114a: an hour after the tick the card showed the run again, since a repeating task is
    always open, and a second tick closed the next round."""
    run = await run_due(scenario)
    await turn_on(scenario)
    erin, up = scenario.member("Erin"), offers(scenario)
    shown = up.show(erin)
    assert shown is not None and shown.id == run
    await board(scenario).complete(run, erin)
    card = up.card(erin)
    assert card is not None and card.done
    due = board(scenario).get(run).due_on
    await scenario.advance(minutes=61)
    assert up.card(erin) is None  # nothing else to offer
    await task(scenario, "Erin", "Water the basil", None, effort=1)
    card = up.card(erin)
    assert card is not None and card.task is None and card.sub == ASKING
    assert due is not None and due > WED and board(scenario).get(run).due_on == due
    runs = scenario.app.db.query("SELECT due_on FROM task_runs WHERE task_id = ?", (run,))
    assert [r["due_on"] for r in runs] == [WED.isoformat()]


async def test_what_was_offered_goes_once_it_couldnt_be(scenario: Scenario) -> None:
    await three(scenario)
    await turn_on(scenario)
    erin, up = scenario.member("Erin"), offers(scenario)
    shown = up.show(erin)
    assert shown is not None
    await board(scenario).reassign(shown.id, scenario.member("Husband"))
    card = up.card(erin)
    assert card is not None and card.task is None
