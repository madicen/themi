"""KB17: a message when it's been a long time since a dirty diaper: once for each gap, by day,
to both guardians, and only what's logged."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from tests.scenarios.harness import Scenario
from tests.scenarios.test_baby import allie_as_a_baby, at_pacific, baby_logs
from themi import clock
from themi.accounts import Child
from themi.localtime import to_utc_iso
from themi_home import keys
from themi_home.baby import BabySettings
from themi_home.baby_gap import WHEN_TEXT, DirtyGaps

SATURDAY = at_pacific(12, 10)  # 10 am
SAID = "No dirty diaper logged for Allie since Saturday at 10:00 am."


def gaps(s: Scenario) -> DirtyGaps:
    return s.app.services.get(DirtyGaps)


def last_one(s: Scenario, at: datetime = SATURDAY) -> Child:
    clock.freeze(at)
    allie = allie_as_a_baby(s)
    baby_logs(s).log(allie.id, "diaper", {"diaper": "both"}, at=at)
    return allie


async def look(s: Scenario, child: Child, now: datetime, *, logging: bool = True) -> None:
    """The job at `now`, with a feed just before it, and what's waiting sent."""
    clock.freeze(now)
    if logging:
        baby_logs(s).log(child.id, "feed", {"amount": "4oz"}, at=now - timedelta(minutes=20))
    await gaps(s).tell_due()
    await s.app.outbox.flush()


def told(s: Scenario, name: str) -> list[str]:
    return [m for m in s.inbox(name) if m.startswith("No dirty diaper logged")]


async def test_once_after_two_days_to_both(scenario: Scenario) -> None:
    allie = last_one(scenario)
    await look(scenario, allie, SATURDAY + timedelta(hours=47))
    assert told(scenario, "Erin") == []
    await look(scenario, allie, SATURDAY + timedelta(hours=49))
    assert told(scenario, "Erin") == told(scenario, "Husband") == [SAID]
    await look(scenario, allie, SATURDAY + timedelta(hours=51))
    again = DirtyGaps(baby_logs(scenario))  # after a restart
    await again.tell_due()
    await scenario.app.outbox.flush()
    assert len(told(scenario, "Erin")) == 1
    logs = baby_logs(scenario)  # a new one starts the count again
    logs.log(allie.id, "diaper", {"diaper": "dirty"}, at=SATURDAY + timedelta(hours=52))
    await look(scenario, allie, SATURDAY + timedelta(hours=99))
    assert len(told(scenario, "Erin")) == 1
    await look(scenario, allie, SATURDAY + timedelta(hours=101))
    assert told(scenario, "Erin")[1:] == [
        "No dirty diaper logged for Allie since Monday at 2:00 pm."
    ]


@pytest.mark.parametrize(("hours", "after", "sent"), [(0, 200, 0), (24, 25, 1), (72, 51, 0)])
async def test_the_setting(scenario: Scenario, hours: int, after: int, sent: int) -> None:
    allie = last_one(scenario)
    scenario.app.store.save_household(scenario.member("Erin"), BabySettings, dirty_gap_hours=hours)
    await look(scenario, allie, SATURDAY + timedelta(hours=after))
    assert len(told(scenario, "Erin")) == sent


async def test_time_away_isnt_counted(scenario: Scenario) -> None:
    allie, logs = last_one(scenario), baby_logs(scenario)
    logs.log(allie.id, "away", at=at_pacific(13, 9))
    await look(scenario, allie, SATURDAY + timedelta(hours=49))
    assert told(scenario, "Erin") == []  # she isn't here
    logs.log(allie.id, "home", {"fed": "2"}, at=at_pacific(14, 12))  # 27 hours
    await look(scenario, allie, SATURDAY + timedelta(hours=52))
    assert told(scenario, "Erin") == []
    await look(scenario, allie, SATURDAY + timedelta(hours=76))
    assert told(scenario, "Erin") == [f"{SAID[:-1]}, not counting her time away."]


async def test_one_they_told_about_counts(scenario: Scenario) -> None:
    allie, logs = last_one(scenario), baby_logs(scenario)
    logs.log(allie.id, "away", at=at_pacific(13, 9))
    logs.log(allie.id, "home", {"dirty": "1"}, at=at_pacific(13, 15))
    await look(scenario, allie, SATURDAY + timedelta(hours=60))
    assert told(scenario, "Erin") == []
    await look(scenario, allie, at_pacific(15, 16))
    assert told(scenario, "Erin") == [
        "No dirty diaper logged for Allie since she came home Sunday at 3:00 pm."
    ]


async def test_nothing_when_they_stopped_logging_or_never_did(scenario: Scenario) -> None:
    allie = last_one(scenario)
    await look(scenario, allie, SATURDAY + timedelta(hours=49), logging=False)
    baby_logs(scenario).db.execute("DELETE FROM child_logs")
    await look(scenario, allie, SATURDAY + timedelta(hours=51))  # feeds alone: never a diaper
    assert told(scenario, "Erin") == []


async def test_never_at_night(scenario: Scenario) -> None:
    allie = last_one(scenario, at_pacific(12, 1))
    await look(scenario, allie, at_pacific(14, 2))
    assert not scenario.app.store.db.query("SELECT * FROM child_dirty_gaps")
    await look(scenario, allie, at_pacific(14, 10))
    assert told(scenario, "Erin") == ["No dirty diaper logged for Allie since Saturday at 1:00 am."]


async def test_one_that_waited_goes_only_if_its_still_so(scenario: Scenario) -> None:
    allie = last_one(scenario, at_pacific(12, 6))
    erin = scenario.member("Erin")
    scenario.app.store.update_settings(erin, erin.id, quiet_end="09:00")
    await look(scenario, allie, at_pacific(14, 7, 30))
    assert told(scenario, "Erin") == []  # still asleep
    baby_logs(scenario).log(allie.id, "diaper", {"diaper": "dirty"}, at=at_pacific(14, 8))
    clock.freeze(at_pacific(14, 9, 30))
    await scenario.app.outbox.flush()
    assert told(scenario, "Erin") == []


async def test_there_was_one_asks_when_and_settles_it(scenario: Scenario) -> None:
    allie = last_one(scenario)
    now = SATURDAY + timedelta(hours=49)
    await look(scenario, allie, now)
    await scenario.tap("Husband", "There was one")
    assert scenario.telegram.calls("editMessageText")[-1]["text"] == WHEN_TEXT
    said = await scenario.tap("Husband", "3 hours ago")
    assert said[-1] == "Logged: dirty diaper at 8:00."
    last = baby_logs(scenario).last_dirty(allie.id)
    assert last is not None and last.at == now - timedelta(hours=3) and last.by_name == "Husband"
    theirs = [p for p in scenario.telegram.calls("editMessageText")
              if int(p["chat_id"]) == scenario.member("Erin").telegram_user_id]  # fmt: skip
    assert theirs[-1]["text"] == f"{SAID} Husband logged one." and not theirs[-1].get(
        "reply_markup"
    )


async def test_got_it_settles_it_for_both(scenario: Scenario) -> None:
    allie = last_one(scenario)
    await look(scenario, allie, SATURDAY + timedelta(hours=49))
    await scenario.tap("Husband", "Got it")
    row = scenario.app.store.db.one("SELECT * FROM child_dirty_gaps")
    assert row is not None and row["settled_at"] == to_utc_iso(clock.now())
    texts = [p["text"] for p in scenario.telegram.calls("editMessageText")]
    assert sorted(texts[-2:]) == [f"{SAID} Got it.", f"{SAID} Husband has seen this."]
    await look(scenario, allie, SATURDAY + timedelta(hours=70))
    assert len(told(scenario, "Erin")) == 1


async def test_only_a_guardians_button(scenario: Scenario, monkeypatch: pytest.MonkeyPatch) -> None:
    allie = last_one(scenario)
    await look(scenario, allie, SATURDAY + timedelta(hours=49))
    children = scenario.app.services.get(keys.children)
    monkeypatch.setattr(children, "can_act_for", lambda member, child: False)
    assert (await scenario.tap("Husband", "Got it"))[-1] == "That button isn't yours to use."
