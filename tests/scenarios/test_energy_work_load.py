"""EM5: work load, under the "work" switch the Slack module declares: a meeting-heavy day
leaves the evening lower for the person whose Slack status Themi keeps, and a pile of
emails waiting on a reply is load while it waits. The clock starts on Wednesday 21 October
2026 at 09:00, Pacific time."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from tests.scenarios.harness import Scenario
from themi import clock
from themi.localtime import to_utc_iso
from themi.standard.slack import WORK_INPUT
from themi.standard.slack_status import SlackStatus
from themi_google.triage import EmailTriage

PACIFIC = ZoneInfo("America/Los_Angeles")


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 21, hour, minute, tzinfo=PACIFIC)


def account(scenario: Scenario, name: str) -> int:
    return scenario.app.db.execute(
        "INSERT INTO linked_accounts (member_id, provider, address, refresh_token, created_at) "
        "VALUES (?, 'google', ?, x'00', ?)",
        (scenario.member(name).id, f"{name.lower()}@example.com", to_utc_iso(clock.now())),
    )


def meeting(scenario: Scenario, name: str, acct: int, start: datetime, end: datetime) -> None:
    scenario.app.db.execute(
        "INSERT INTO calendar_entries (member_id, account_id, calendar_id, event_id, title, "
        "starts_at, ends_at, guests, fetched_at) VALUES (?, ?, 'primary', ?, 'Sync', ?, ?, 3, ?)",
        (scenario.member(name).id, acct, f"m{start.hour}", to_utc_iso(start), to_utc_iso(end),
         to_utc_iso(clock.now())),
    )  # fmt: skip


async def test_a_meeting_heavy_day_leaves_the_evening_lower(scenario: Scenario) -> None:
    husband = scenario.member("Husband")
    acct = account(scenario, "Husband")
    for hour in (9, 11, 13, 15):  # four hour-long meetings, one past three
        meeting(scenario, "Husband", acct, at(hour), at(hour + 1))
    scenario.app.store.set_identity(husband.id, "slack", "U1")
    status = SlackStatus(scenario.app.services, None)  # type: ignore[arg-type]
    assert status.meeting_loads(husband, at(0), at(23)) == []  # whose token: not known yet
    status._user = "U1"
    [load] = status.meeting_loads(husband, at(0), at(23))
    assert load.points == 4 and load.start == at(17)
    assert status.meeting_loads(scenario.member("Erin"), at(0), at(23)) == []  # his only


async def test_a_reply_backlog_is_load(scenario: Scenario) -> None:
    erin = scenario.member("Erin")
    acct = account(scenario, "Erin")
    for n in range(8):
        scenario.app.db.execute(
            "INSERT INTO emails (account_id, gmail_id, thread_id, from_address, labels, "
            "received_at, created_at, category) VALUES (?, ?, ?, 'a@b.c', ?, ?, ?, 'needs_reply')",
            (acct, f"g{n}", f"t{n}", json.dumps(["INBOX"]), to_utc_iso(clock.now()),
             to_utc_iso(clock.now())),
        )  # fmt: skip
    triage = EmailTriage(scenario.app.services, None)  # type: ignore[arg-type]
    [load] = triage.reply_loads(erin, at(9), at(10))
    assert load.points == 3


def test_the_work_switch_words() -> None:
    name, words, short = WORK_INPUT
    assert name == "work" and short == "work" and "never what's in them" in words
