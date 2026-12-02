"""EM8a: Erin reads email cards in the afternoon, not the morning; a new one waits for the
afternoon. What each message was like is kept as it goes. The clock starts on Wednesday 21
October 2026 at 09:00, Pacific time."""

from __future__ import annotations

from datetime import datetime, timedelta

from tests.scenarios.harness import Scenario
from tests.unit.test_receptivity import PACIFIC, TZ
from themi.channels.outbox import Priority
from themi.energy.receptivity import PART_FROM, part_of


def history(scenario: Scenario, part: str, result: str) -> None:
    for n in range(PART_FROM):
        stamp = (datetime(2026, 10, 1, 9, tzinfo=PACIFIC) + timedelta(hours=n)).isoformat()
        scenario.app.db.execute(
            "INSERT INTO prompt_outcomes (member_id, kind, sent_at, hour_of_week, respond_by, "
            "outcome, resolved_at, part) VALUES (1, 'email', ?, 1, ?, ?, ?, ?)",
            (stamp, stamp, result, stamp, part),
        )


async def test_an_email_card_waits_for_the_afternoon(scenario: Scenario) -> None:
    history(scenario, "morning", "ignored")
    history(scenario, "afternoon", "acted")
    erin = scenario.member("Erin")
    result = await scenario.app.outbox.send(
        erin, "3 new emails. Archive the newsletters?", priority=Priority.NORMAL, kind="email"
    )
    assert result.status == "queued" and result.send_after is not None
    assert part_of(result.send_after, TZ) == "afternoon"


async def test_what_a_message_was_like_is_kept(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    await scenario.app.outbox.send(erin, "Due today: Bins.", priority=Priority.NORMAL, kind="task")
    row = scenario.app.db.one(
        "SELECT part, length, phrasing, labelled, buttons, burst FROM prompt_outcomes"
    )
    assert row == {"part": "morning", "length": "short", "phrasing": "plain", "labelled": 1,
                   "buttons": "none", "burst": 0}  # fmt: skip
