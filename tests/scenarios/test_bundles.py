"""EM8b: Erin lets most email cards wait. Themi offers once to send them together once a day;
yes holds them for 5 pm; the offer never comes again. The clock starts on Wednesday 21
October 2026 at 09:00, Pacific time."""

from __future__ import annotations

from tests.scenarios.harness import Scenario
from tests.scenarios.test_receptivity import PACIFIC
from tests.unit.test_receptivity import TZ
from themi.channels.outbox import Priority
from themi.energy.bundles import OFFER_TEXT
from themi.energy.receptivity import BUNDLE_FROM
from themi.localtime import to_local


def ignored_emails(scenario: Scenario) -> None:
    from datetime import datetime, timedelta

    for n in range(BUNDLE_FROM):
        stamp = (datetime(2026, 10, 1, 9, tzinfo=PACIFIC) + timedelta(hours=n)).isoformat()
        scenario.app.db.execute(
            "INSERT INTO prompt_outcomes (member_id, kind, sent_at, hour_of_week, respond_by, "
            "outcome, resolved_at) VALUES (1, 'email', ?, 1, ?, 'ignored', ?)",
            (stamp, stamp, stamp),
        )


async def test_the_offer_once_and_yes_holds_them_for_five(scenario: Scenario) -> None:
    ignored_emails(scenario)
    await scenario.run_periodic("energy.expire_outcomes")
    for _ in range(24):  # a low-priority offer waits for a strong window
        await scenario.advance(minutes=30)
    wanted = OFFER_TEXT.format(kinds="email cards")  # "Up next: ..." in the morning
    offers = [t for t in scenario.inbox("Erin") if wanted in t]
    assert len(offers) == 1
    assert scenario.last_buttons("Erin") == ["Yes, once a day", "No thanks"]
    await scenario.tap("Erin", "Yes, once a day")
    result = await scenario.app.outbox.send(
        scenario.member("Erin"), "New email: invoice", priority=Priority.NORMAL, kind="email"
    )
    assert result.send_after is not None
    assert to_local(result.send_after, TZ).hour == 17
    await scenario.run_periodic("energy.expire_outcomes")
    assert scenario.app.db.scalar("SELECT COUNT(*) FROM energy_bundles") == 1  # never again
